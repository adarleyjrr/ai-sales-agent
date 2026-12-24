from copy import deepcopy
from unittest.mock import Mock

import pytest

from ai_sales_agent import ports
from ai_sales_agent.adapters.gemini import Gemini
from ai_sales_agent.intake import process_message
from ai_sales_agent.ports import Caller, Forbidden, InvalidExtraction, Unavailable

from .fakes import Chat, Records, change, facts


def test_restart(chat):
    b = Chat()
    b.store = chat.store
    b.caller = Caller(owner_key="other")
    first = chat.send(change("name", "Ana"))
    assert b.send(change("name", "Bia")).lead.name == "Bia"
    chat.send(change("name", "Cris"))
    restart = Chat()
    restart.store = chat.store
    restart.id = chat.id
    assert restart.send(text="changed", mid="1") == first and not restart.script.calls
    assert restart.send(text="Cris", mid="3").lead.name == "Cris"
    assert [m.text for m in restart.records.messages[::2]] == ["Ana", "Cris", "Cris"]
    assert "Bia" not in restart.script.calls[0].model_dump_json()
    restart.caller = b.caller
    with pytest.raises(Forbidden):
        restart.send(mid="1")


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("failure", ["write", "timeout", "invalid", "conflict"])
def test_atomic(chat, existing, failure, monkeypatch):
    if existing:
        chat.send()
    before = deepcopy(chat.store.data)
    with monkeypatch.context() as m:
        if failure == "write":
            chat.store.fail = True
        if failure == "timeout":

            def timeout(ctx):
                chat.script.calls.append(ctx)
                raise Unavailable

            m.setattr(chat.script, "extract", timeout)
        extra = (
            {"minimum": {"answer": True, "threshold": 20, "evidence": "pelo menos 20"}}
            if failure == "conflict"
            else {}
        )
        with pytest.raises(
            InvalidExtraction if failure in ("invalid", "conflict") else Unavailable
        ):
            chat.send(
                change("quantity", 15),
                text="absent" if failure == "invalid" else "15 pelo menos 20",
                mid="retry",
                **extra,
            )
    assert chat.store.data == before and len(chat.script.calls) == int(existing) + 1
    chat.store.fail = False
    assert chat.send(mid="retry").status == "collecting"


def test_total_budget_expired_before_commit(chat, monkeypatch):
    now = [0.0]
    original = Records.save

    def slow_save(self, *args):
        original(self, *args)
        now[0] += 21

    with monkeypatch.context() as patch:
        patch.setattr(ports, "monotonic", lambda: now[0])
        patch.setattr(Records, "save", slow_save)
        with pytest.raises(Unavailable):
            chat.send(mid="retry")
    assert not chat.store.data
    assert chat.send(mid="retry").status == "collecting"


@pytest.mark.parametrize(
    "op,span", [("clear", "retire a quantidade"), ("ambiguous", "15 ou 25")]
)
@pytest.mark.parametrize("answer", ["yes", "no"])
def test_minimum_conflict_rolls_back_then_accepts_estimate(chat, op, span, answer):
    chat.send(*facts)
    assert chat.state.pending_question.kind == "minimum"
    before = deepcopy(chat.records)
    with pytest.raises(InvalidExtraction):
        chat.send(
            change("city", "Santos"),
            change("quantity", None, op, span),
            answer=answer,
            mid="retry",
        )
    assert chat.records == before

    estimate = 25 if answer == "yes" else 15
    r = chat.send(change("quantity", estimate, "estimate"), answer=answer, mid="retry")
    assert r.status == ("awaiting_confirmation" if answer == "yes" else "sales_offer")
    assert r.lead.quantity.estimate == estimate
    assert r.lead.quantity.minimum_answer is (answer == "yes")
    assert r.lead.quantity.exact_count is None
    assert r.lead.city == "Campinas"


def test_expired_operation_skips_provider_and_allows_retry(chat, monkeypatch):
    chat.send(*facts, change("quantity", 20))
    before = deepcopy(chat.records)
    clock = Mock(return_value=0)
    sdk = Mock()
    provider = Gemini(sdk, "test", timeout=10, clock=clock)
    history = Records.history

    def slow_history(self):
        clock.return_value = chat.store.operation_timeout
        return history(self)

    with monkeypatch.context() as patch:
        patch.setattr(ports, "monotonic", clock)
        patch.setattr(Records, "history", slow_history)
        with pytest.raises(Unavailable):
            process_message(
                chat.store, provider, chat.policy, chat.caller, chat.id, "retry", "sim"
            )
    sdk.models.generate_content.assert_not_called()
    assert chat.records == before
    assert chat.send(answer="yes", mid="retry").status == "confirmed"
