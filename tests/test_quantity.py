from copy import deepcopy

import pytest

from ai_sales_agent.policy import QualificationPolicy
from ai_sales_agent.ports import InvalidExtraction

from .fakes import change, facts


def q(n):
    return change("quantity", n)


def test_estimate(chat):
    assert chat.send(answer="yes").lead.quantity.minimum_answer is None
    a = chat.send(*facts, change("quantity", 30, "estimate", "Uns 30"))
    assert a.missing_fields == ["quantity"] and a.lead.quantity.estimate == 30
    b = chat.send(answer="yes")
    assert b.status == "awaiting_confirmation" and b.lead.quantity.exact_count is None
    assert "20" in b.reply and "estimativa" in b.reply
    c = chat.send(change("quantity", None, "clear", "retire a quantidade"))
    assert c.lead.quantity.estimate is None and c.lead.quantity.threshold is None
    assert "20" in c.reply


def test_threshold(chat):
    a = chat.send(
        *facts,
        text="André Campinas uniformes 00123 pelo menos 20",
        minimum={"answer": True, "threshold": 20, "evidence": "pelo menos 20"},
    )
    assert a.status == "awaiting_confirmation"
    chat.policy = QualificationPolicy(minimum_quantity=30)
    assert "30" in chat.send(answer="yes").reply
    assert chat.send(mid="1") == a
    chat.policy = QualificationPolicy(required_fields=["email"])
    assert chat.send(q(30), answer="yes").missing_fields == ["email"]
    chat.send(change("email", "a@example.org"))
    assert chat.send(answer="yes").status == "confirmed"
    chat.policy = QualificationPolicy(minimum_quantity=50)
    assert not chat.send().missing_fields


def test_dispute(chat):
    chat.send(*facts, q(20))
    a = chat.send(change("quantity", None, "ambiguous", "15 ou 25"))
    assert a.status == "collecting" and not any(a.lead.quantity.model_dump().values())
    assert chat.send(answer="yes").status == "collecting"
    assert chat.send(q(25)).status == "awaiting_confirmation"


def test_explicit_threshold_resolves_dispute(chat):
    chat.send(*facts, q(20))
    chat.send(change("quantity", None, "ambiguous", "15 ou 25"))
    r = chat.send(
        text="pelo menos 20",
        minimum={"answer": True, "threshold": 20, "evidence": "pelo menos 20"},
    )
    assert r.status == "awaiting_confirmation" and r.lead.quantity.exact_count is None
    assert chat.state.lead.quantity.evidence == {"minimum_answer": ["3"]}


def test_correction_replaces_count(chat):
    chat.send(*facts, q(50))
    r = chat.send(q(15), text="Não são 50, são 15")
    assert r.status == "sales_offer" and r.lead.quantity.exact_count == 15
    assert chat.state.lead.quantity.evidence == {"exact_count": ["2"]}


def test_correct_with_minimum(chat):
    chat.send(*facts, q(20))
    for answer, text, status in [
        (False, "menos de 20", "sales_offer"),
        (True, "pelo menos 20", "awaiting_confirmation"),
    ]:
        r = chat.send(
            text=text, minimum={"answer": answer, "threshold": 20, "evidence": text}
        )
        assert r.status == status and r.lead.quantity.exact_count is None
        assert chat.state.lead.quantity.evidence == {"minimum_answer": [str(chat.n)]}
        if not answer:
            assert not chat.state.lead.pending_review
            chat.send(q(19))
            chat.send(answer="no")


def test_estimate_preserves_minimum(chat):
    chat.send(*facts)
    chat.send(answer="yes")
    for exact in (False, True):
        chat.policy = QualificationPolicy(require_exact_quantity=exact)
        r = chat.send(change("quantity", 30, "estimate"))
        assert r.lead.quantity.threshold == 20 and r.lead.quantity.minimum_answer
        assert chat.state.lead.quantity.evidence == {
            "estimate": [str(chat.n)],
            "minimum_answer": ["2"],
        }
        assert r.status == ("collecting" if exact else "awaiting_confirmation")
    assert chat.send(q(19)).lead.quantity.threshold is None


@pytest.mark.parametrize("together", [True, False])
@pytest.mark.parametrize("exact", [True, False])
def test_independent_minimum_with_count_then_estimate(chat, together, exact):
    chat.policy.require_exact_quantity = exact
    chat.send(*facts)
    if not together:
        chat.send(q(25), mid="count")
    result = chat.send(
        *([q(25)] if together else []),
        text="25, pelo menos 20" if together else "pelo menos 20",
        minimum={"threshold": 20, "answer": True, "evidence": "pelo menos 20"},
        mid="ack",
    )
    assert result.lead.quantity.exact_count == 25
    assert (
        result.lead.quantity.minimum_answer is True
        and result.lead.quantity.threshold == 20
    )
    assert chat.state.lead.quantity.evidence == {
        "exact_count": ["ack" if together else "count"],
        "minimum_answer": ["ack"],
    }
    estimate = chat.send(change("quantity", 30, "estimate"), mid="estimate")
    assert estimate.lead.quantity.exact_count is None
    assert (
        estimate.lead.quantity.estimate == 30
        and estimate.lead.quantity.minimum_answer is True
    )
    assert chat.state.lead.quantity.evidence == {
        "estimate": ["estimate"],
        "minimum_answer": ["ack"],
    }
    assert estimate.status == ("collecting" if exact else "awaiting_confirmation")


@pytest.mark.parametrize("action", ["threshold", "replacement", "withdrawal"])
def test_retire_old_acknowledgment(chat, action):
    chat.send(*facts)
    chat.send(q(25), answer="yes", mid="both")
    assert chat.state.lead.quantity.evidence == {
        "exact_count": ["both"],
        "minimum_answer": ["both"],
    }
    if action == "threshold":
        chat.policy.minimum_quantity = 30
        result = chat.send(answer="yes")
        assert result.status == "sales_offer" and result.lead.quantity.exact_count == 25
        assert chat.state.lead.quantity.evidence == {"exact_count": ["both"]}
    elif action == "replacement":
        result = chat.send(q(26), mid="new")
        assert chat.state.lead.quantity.evidence == {"exact_count": ["new"]}
    else:
        result = chat.send(change("quantity", None, "clear", "sem quantidade"))
        assert not chat.state.lead.quantity.evidence
    assert (
        result.lead.quantity.minimum_answer is None
        and result.lead.quantity.threshold is None
    )


def test_conflicting_count_and_acknowledgment_are_atomic(chat):
    chat.send(*facts, q(25))
    before = chat.records
    with pytest.raises(InvalidExtraction):
        chat.send(
            q(25),
            text="25, menos de 20",
            minimum={"threshold": 20, "answer": False, "evidence": "menos de 20"},
        )
    assert chat.records == before


@pytest.mark.parametrize(
    "count, known",
    [
        ([], {}),
        ([q(35)], {"exact_count": 35}),
        ([change("quantity", 35, "estimate")], {"estimate": 35}),
    ],
)
def test_changed_minimum_hides_old_acknowledgment(chat, count, known):
    chat.send(*facts)
    original = chat.send(*count, answer="yes", mid="ack")
    assert original.lead.quantity.threshold == 20
    before = deepcopy(chat.records)
    chat.policy = QualificationPolicy(minimum_quantity=30)
    threshold = {"answer": True, "threshold": 20, "evidence": "pelo menos 20"}
    with pytest.raises(InvalidExtraction):
        chat.send(text="pelo menos 20", minimum=threshold, mid="retry")
    assert chat.records == before

    ctx = chat.script.calls[-1]
    assert ctx.threshold == 30
    assert ctx.facts == {f["field"]: f["value"] for f in facts} | known
    assert ctx.prompt == before.state.pending_question
    assert "20" in ctx.prompt.text
    assert [e.assistant for e in ctx.recent] == [
        m.text for m in before.messages if m.position == 1
    ]

    result = chat.send(
        text="pelo menos 30",
        minimum={"answer": True, "threshold": 30, "evidence": "pelo menos 30"},
        mid="retry",
    )
    assert chat.script.calls[-1] == ctx.model_copy(update={"text": "pelo menos 30"})
    assert result.status == "awaiting_confirmation"
    assert result.lead.quantity.threshold == 30
    calls = len(chat.script.calls)
    assert chat.send(mid="retry") == result and chat.send(mid="ack") == original
    assert len(chat.script.calls) == calls
