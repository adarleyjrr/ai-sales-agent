from copy import deepcopy
from functools import wraps
from threading import Event
from unittest.mock import Mock

import pytest

from ai_sales_agent import ports
from ai_sales_agent.adapters.gemini import Gemini
from ai_sales_agent.intake import process_message
from ai_sales_agent.models import PublicLead, PublicQuantity
from ai_sales_agent.ports import Caller, Forbidden, InvalidExtraction, Unavailable

from .fakes import Chat, Memory, Records, Wire, change, envelope, facts, output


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
            {"answer": "yes", "intent": "reject_summary"}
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


@pytest.mark.parametrize("answer", ["yes", "no"])
def test_minimum_conflict_rolls_back_then_accepts_estimate(chat, answer):
    chat.send(*facts)
    assert chat.state.pending_question.kind == "minimum"
    before = deepcopy(chat.records)
    with pytest.raises(InvalidExtraction):
        chat.send(
            change("city", "Santos"),
            change("quantity", None, "clear", "retire a quantidade"),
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


def live(wire, **kwargs):
    return Gemini("synthetic-key", "gemini-test", transport=wire, **kwargs)


def approve(chat, extractor, mid="retry"):
    return process_message(
        chat.store, extractor, chat.policy, chat.caller, chat.id, mid, "sim"
    )


@pytest.fixture
def clock(chat, monkeypatch):
    chat.send(*facts, change("quantity", 20))
    clock = Mock(return_value=0.0)
    monkeypatch.setattr(ports, "monotonic", clock)
    return clock


def slow(clock, original, seconds):
    """Consume operation time before a storage step, once."""
    pending = [seconds]

    @wraps(original)
    def step(*args, **kwargs):
        clock.return_value += pending.pop() if pending else 0
        return original(*args, **kwargs)

    return step


@pytest.mark.parametrize("stage", ["lock", "history"])
def test_expired_operation_sends_nothing_and_allows_retry(
    chat, clock, monkeypatch, stage
):
    before = deepcopy(chat.records)
    wire = Wire(envelope(output(answer="yes")))
    owner, name = (Memory, "lock") if stage == "lock" else (Records, "history")
    monkeypatch.setattr(owner, name, slow(clock, getattr(owner, name), 20))
    with pytest.raises(Unavailable):
        approve(chat, live(wire, clock=clock))
    assert not wire.requests and chat.records == before
    assert approve(chat, live(wire, clock=clock)).status == "confirmed"
    assert len(wire.requests) == 1


def test_storage_time_shrinks_the_extraction_budget(chat, clock, monkeypatch):
    monkeypatch.setattr(Memory, "lock", slow(clock, Memory.lock, 9))
    monkeypatch.setattr(Records, "history", slow(clock, Records.history, 4))
    wire = Wire(envelope(output(answer="yes")))
    assert approve(chat, live(wire, clock=clock)).status == "confirmed"
    assert wire.timeouts == [7]


@pytest.mark.parametrize("body", [envelope("{"), envelope(output(answer="yes"))])
def test_expiry_during_extraction_precedes_invalid_output(chat, clock, body):
    before = deepcopy(chat.records)

    def late(request):
        clock.return_value += 10
        return body

    wire = Wire(late, envelope(output(answer="yes")))
    with pytest.raises(Unavailable):
        approve(chat, live(wire, clock=clock))
    assert chat.records == before
    assert approve(chat, live(wire, clock=clock)).status == "confirmed"


def test_expiry_after_extraction_rolls_back(chat, clock, monkeypatch):
    before = deepcopy(chat.records)
    wire = Wire(envelope(output(answer="yes")))
    with monkeypatch.context() as patch:
        patch.setattr(Records, "save", slow(clock, Records.save, 20))
        with pytest.raises(Unavailable):
            approve(chat, live(wire, clock=clock))
    assert chat.records == before
    assert approve(chat, live(wire, clock=clock)).status == "confirmed"
    assert len(wire.requests) == 2


def test_late_worker_cannot_change_a_released_conversation(chat):
    chat.send(*facts, change("quantity", 20))
    before = deepcopy(chat.records)
    release, finished = Event(), Event()

    def block(request):
        release.wait(5)
        finished.set()
        return envelope(output(answer="yes"))

    wire = Wire(block, envelope(output(intent="reject_summary", answer="no")))
    with pytest.raises(Unavailable):
        approve(chat, live(wire, timeout=1))
    # The caller has released the lock while the first worker is still running.
    assert chat.records == before
    result = approve(chat, live(wire, timeout=1))
    after = deepcopy(chat.records)
    release.set()
    assert finished.wait(2)
    assert result.status == "collecting" and chat.records == after
    assert chat.state.lead.confirmed_review is None


FOREIGN_PHONE = "00999"
CLASSIFIED: dict = {"classification": None}


@pytest.mark.parametrize(
    "raw",
    [
        output(
            change("quantity", 60) | CLASSIFIED,
            change("phone", FOREIGN_PHONE) | CLASSIFIED,
        ),
        output(
            change("quantity", 60) | CLASSIFIED,
            change("quantity", None, "clear", "60") | CLASSIFIED,
        ),
        output(change("quantity", 60) | CLASSIFIED, questions=["Qual o telefone?"]),
        output(
            change("quantity", 60) | CLASSIFIED,
            questions=["São 60"],
            answer="yes",
            intent="reject_summary",
        ),
    ],
    ids=["foreign evidence", "two operations", "invented question", "signals"],
)
@pytest.mark.parametrize("failure", [None, "provider", "storage"])
def test_interleaved_owners_reject_whole_result_then_retry(chat, raw, failure):
    other = Chat()
    other.store = chat.store
    other.caller = Caller(owner_key="other")
    chat.send(*facts, change("quantity", 40))
    other.send(change("phone", FOREIGN_PHONE), mid="foreign")
    before = deepcopy(chat.store.data)

    text = "São 60"
    good = output(change("quantity", 60) | CLASSIFIED)
    wire = Wire(envelope(raw))
    extractor = live(wire)

    def send(caller=chat.caller, mid="retry"):
        return process_message(
            chat.store, extractor, chat.policy, caller, chat.id, mid, text
        )

    with pytest.raises(InvalidExtraction) as rejected:
        send()
    assert not str(rejected.value) and chat.store.data == before
    # The other conversation's evidence is never offered to the model.
    assert FOREIGN_PHONE not in wire.requests[0].content.decode()

    # Neither owner can replay or continue the other's conversation.
    for mid in ("1", "foreign", "retry"):
        with pytest.raises(Forbidden):
            send(other.caller, mid)
    assert len(wire.requests) == 1 and chat.store.data == before

    if failure == "provider":
        wire.replies = [(503, {"error": {"message": FOREIGN_PHONE}})]
        with pytest.raises(Unavailable) as unavailable:
            send()
        assert FOREIGN_PHONE not in str(unavailable.value)
    wire.replies = [envelope(good)]
    if failure == "storage":
        chat.store.fail = True
        with pytest.raises(Unavailable):
            send()
        chat.store.fail = False
    assert chat.store.data == before

    result = send()
    assert result.status == "awaiting_confirmation"
    assert result.lead.quantity.exact_count == 60 and result.lead.phone == "00123"
    assert not chat.records.requests
    assert chat.store.data[other.id] == before[other.id]
    calls = len(wire.requests)
    assert send() == result and len(wire.requests) == calls
