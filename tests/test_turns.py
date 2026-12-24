from copy import deepcopy
from unittest.mock import Mock

import pytest

from ai_sales_agent import ports
from ai_sales_agent.adapters.gemini import Gemini
from ai_sales_agent.intake import process_message
from ai_sales_agent.models import PublicLead, PublicQuantity
from ai_sales_agent.ports import Caller, Forbidden, InvalidExtraction, Unavailable

from .fakes import Chat, Records, change, facts


def restarted(chat):
    restart = Chat()
    restart.store = chat.store
    restart.id = chat.id
    restart.caller = chat.caller
    return restart


def test_restart(chat):
    other = Chat()
    other.store = chat.store
    other.caller = Caller(owner_key="other")
    a1 = chat.send(change("name", "Ana"))
    b1 = other.send(change("name", "Bia"))
    a2 = chat.send(change("name", "Cris"))
    b2 = other.send(change("phone", "00456"))
    assert len(chat.script.calls) == len(other.script.calls) == 2
    assert chat.state.pending_question.field == "phone"
    pending = other.state.pending_question
    assert pending is not None and pending.field == "city"
    before = deepcopy(chat.store.data)
    a, b = restarted(chat), restarted(other)
    assert a.send(text="changed", mid="1") == a1
    assert b.send(text="changed", mid="1") == b1
    assert not a.script.calls and not b.script.calls
    assert chat.store.data == before

    a3 = a.send(text="Cris", mid="3")
    b3 = b.send(change("city", "Santos"), mid="3")
    assert a3.lead == PublicLead(name="Cris", quantity=PublicQuantity())
    assert b3.lead == PublicLead(
        name="Bia", phone="00456", city="Santos", quantity=PublicQuantity()
    )
    for session, field, exchanges in [
        (a, "phone", [("Ana", a1), ("Cris", a2), ("Cris", a3)]),
        (b, "product", [("Bia", b1), ("00456", b2), ("Santos", b3)]),
    ]:
        (ctx,) = session.script.calls
        assert ctx.prompt == before[session.id].state.pending_question
        assert ctx.facts == exchanges[1][1].lead.model_dump(
            exclude_none=True, exclude={"quantity"}
        )
        assert [(e.customer, e.assistant) for e in ctx.recent] == [
            (text, result.reply) for text, result in exchanges[:2]
        ]
        assert session.state.pending_question.field == field
        assert session.state.pending_question.text == exchanges[-1][1].reply
        assert [
            (m.conversation_id, m.turn_no, m.position, m.text)
            for m in session.records.messages
        ] == [
            (session.id, turn, position, message)
            for turn, (text, result) in enumerate(exchanges, 1)
            for position, message in enumerate((text, result.reply))
        ]
    a.caller = b.caller
    with pytest.raises(Forbidden):
        a.send(mid="1")
    assert len(a.script.calls) == 1


@pytest.mark.parametrize("value", ["strasse@example.org", "Straße@example.org"])
def test_nonverbatim_fact_rolls_back_review(chat, value):
    chat.send(*facts, change("quantity", 20))
    assert chat.state.lead.pending_review is not None
    before = deepcopy(chat.records)
    email = "straße@example.org"
    span = f"meu e-mail é {email}"
    with pytest.raises(InvalidExtraction):
        chat.send(change("email", value, span=span), mid="retry")
    assert chat.records == before
    fresh = chat.send(change("email", email, span=span), mid="retry")
    assert fresh.status == "awaiting_confirmation" and fresh.lead.email == email
    assert chat.state.lead.pending_review.presenting_turn == 2
    assert email in chat.state.lead.pending_review.summary_text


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
