from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from ai_sales_agent.adapters.postgres import Unit
from ai_sales_agent.intake import operator, process_message
from ai_sales_agent.models import Operator, SalesRequest
from ai_sales_agent.policy import QualificationPolicy
from ai_sales_agent.ports import Caller, Forbidden, Unavailable
from tests.fakes import Script, output


def test_serialized(store, monkeypatch):
    id = uuid4()
    who = Caller(owner_key="test")
    staff = Operator(reference="operator", owner_key="test", conversation_id=id)
    script = Script()
    script.raw = output()

    def send(mid, caller=who):
        return process_message(
            store, script, QualificationPolicy(), caller, id, mid, "oi"
        )

    with ThreadPoolExecutor(2) as workers:
        a, b = workers.map(send, ["first", "first"])
        assert a == b and len(script.calls) == 1
        list(workers.map(send, ["second", "third"]))
    with store.lock(id, who) as tx:
        assert [m.turn_no for m in tx.history()] == [1, 1, 2, 2, 3, 3]
        with pytest.raises(Unavailable):
            send("retry")
        with pytest.raises(Unavailable):
            operator(store, staff, id, "take", "takeover")
    assert len(script.calls) == 3
    send("retry")
    operator(store, staff, id, "take", "takeover")
    assert send("silent").reply is None
    operator(store, staff, id, "resume", "resume")
    with pytest.raises(Forbidden):
        send("first", Caller(owner_key="wrong"))
    assert len(script.calls) == 4
    script.raw = output(intent="request_person")
    save = Unit.request

    def broken(self, r):
        save(self, r)
        raise Unavailable

    with monkeypatch.context() as patch:
        patch.setattr(Unit, "request", broken)
        with pytest.raises(Unavailable):
            send("help")
    with store.lock(id, who) as tx:
        assert not tx.replay("help") and tx.state.last_turn_no == 5
    with ThreadPoolExecutor(2) as workers:
        first, duplicate = workers.map(send, ["help", "help"])
    assert first == duplicate and len(script.calls) == 6
    with store.lock(id, who) as tx:
        assert tx.connection.execute(
            "select count(*) from intake.requests where conversation_id=%s", (id,)
        ).fetchone() == (1,)
        assert tx.connection.execute(
            "select boundary from intake.events where conversation_id=%s order by boundary",
            (id,),
        ).fetchall() == [(4,), (5,)]
    # Simulate loss of acknowledgement after the server has committed.
    assert send("help") == first and len(script.calls) == 6

    operator(store, staff, id, "resolve", "resume")
    assert send("help") == first
    assert send("later").status == "sales_requested"
    operator(store, staff, id, "resolve", "resume")
    with store.lock(id, who) as tx:
        rows = tx.connection.execute(
            "select resolved,data::text from intake.requests where conversation_id=%s order by message_id",
            (id,),
        ).fetchall()
        assert [
            (flag, SalesRequest.model_validate_json(data).resolution_state)
            for flag, data in rows
        ] == [(True, "resolved"), (False, "open")]


@pytest.mark.parametrize("method", ["history", "save", "has_event", "audit"])
def test_deadline(store, monkeypatch, method):
    import time

    id = uuid4()
    caller = Caller(owner_key="test")
    staff = Operator(reference="staff", owner_key="test", conversation_id=id)
    script = Script()
    script.raw = output()

    def send(mid):
        return process_message(
            store, script, QualificationPolicy(), caller, id, mid, "oi"
        )

    send("first")

    def operation():
        if method in ("history", "save"):
            send("retry")
        else:
            operator(store, staff, id, "event", "takeover")

    original = getattr(Unit, method)

    def stall(self, *args):
        result = original(self, *args)
        self.connection.execute("select pg_sleep(3)")
        return result

    with monkeypatch.context() as patch:
        patch.setattr(Unit, method, stall)
        patch.setattr(store, "operation_timeout", 1)
        start = time.monotonic()
        with pytest.raises(Unavailable):
            operation()
        assert time.monotonic() - start < 2
    with store.lock(id, caller) as tx:
        assert (
            tx.state.last_turn_no == 1
            and not tx.has_event("event")
            and not tx.replay("retry")
        )
    operation()
    operation()
    with store.lock(id, caller) as tx:
        if method in ("history", "save"):
            assert tx.state.last_turn_no == 2
        else:
            assert tx.has_event("event") and tx.state.automation_mode == "human"
