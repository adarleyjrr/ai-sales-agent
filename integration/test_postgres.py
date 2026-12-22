from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest

from ai_sales_agent.adapters.postgres import Unit
from ai_sales_agent.intake import operator, process_message
from ai_sales_agent.models import Operator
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
