from copy import deepcopy

import pytest

from ai_sales_agent.policy import QualificationPolicy
from ai_sales_agent.ports import InvalidExtraction

from .fakes import change, facts


def q(n):
    return change("quantity", n)


def ambiguous(span):
    return change("quantity", None, "ambiguous", span)


UNKNOWN = dict.fromkeys(["exact_count", "estimate", "minimum_answer", "threshold"])


@pytest.mark.parametrize("span", ["15 ou 25", "até 20", "pelo menos 50"])
@pytest.mark.parametrize("earlier", ["none", "exact", "estimate", "answer"])
def test_ambiguous_quantity_is_unknown(chat, span, earlier):
    chat.send(*facts)
    if earlier == "exact":
        assert chat.send(q(20)).status == "awaiting_confirmation"
    elif earlier == "estimate":
        chat.send(change("quantity", 30, "estimate"), answer="yes")
    elif earlier == "answer":
        chat.send(answer="no")
    r = chat.send(ambiguous(span))
    assert r.status == "collecting" and r.missing_fields == ["quantity"]
    assert r.lead.quantity.model_dump() == UNKNOWN
    assert r.reply == chat.policy.templates.minimum.format(minimum=20)
    s = chat.state
    assert not s.lead.quantity.evidence and not s.unresolved_fields
    assert s.lead.pending_review is None and not chat.records.requests

    r = chat.send(answer="yes")
    assert r.status == "awaiting_confirmation" and r.lead.quantity.exact_count is None
    assert "pelo menos 20 peças" in r.reply


@pytest.mark.parametrize(
    "answer, status", [("yes", "awaiting_confirmation"), ("no", "sales_offer")]
)
def test_answer_beside_ambiguous_quantity(chat, answer, status):
    chat.send(*facts, change("quantity", 40, "estimate"))
    assert chat.state.pending_question.kind == "minimum"
    r = chat.send(ambiguous("até 30"), answer=answer, mid="both")
    assert r.status == status
    assert r.lead.quantity.model_dump() == UNKNOWN | {
        "minimum_answer": answer == "yes",
        "threshold": 20,
    }
    assert chat.state.lead.quantity.evidence == {"minimum_answer": ["both"]}
    assert "30" not in r.reply and "40" not in r.reply


def test_ambiguous_quantity_keeps_other_facts(chat):
    r = chat.send(
        facts[0], ambiguous("entre 30 e 40"), text="André, entre 30 e 40 peças"
    )
    assert r.lead.name == "André" and "cidade" not in r.missing_fields
    assert r.missing_fields == ["phone", "city", "product", "quantity"]
    assert "telefone" in r.reply and not chat.state.failed_attempts


@pytest.mark.parametrize("paused", [True, False])
def test_ambiguous_quantity_withdraws_offer(chat, paused):
    chat.send(*facts, q(19))
    if paused:
        assert chat.send(answer="no").status == "below_minimum_paused"
    r = chat.send(ambiguous("15 ou 25"), answer="none" if paused else "yes")
    assert r.status == "collecting" and not chat.records.requests
    assert chat.state.pending_question.kind == "minimum"


@pytest.mark.parametrize("count, answer", [(15, "yes"), (25, "no")])
def test_count_contradicting_answer_is_atomic(chat, count, answer):
    chat.send(*facts)
    before = deepcopy(chat.records)
    with pytest.raises(InvalidExtraction):
        chat.send(q(count), answer=answer)
    assert chat.records == before


def test_estimate_replaces_yes(chat):
    chat.send(*facts)
    assert chat.send(answer="yes").status == "awaiting_confirmation"
    r = chat.send(change("quantity", 10, "estimate"), answer="yes")
    assert r.status == "collecting" and r.lead.quantity.minimum_answer is None
    assert chat.state.lead.pending_review is None
    assert chat.state.pending_question.kind == "minimum"
    assert chat.send(intent="approve_summary").status == "collecting"


@pytest.mark.parametrize("acknowledged", [True, False])
def test_estimate_resumes_declined_offer(chat, acknowledged):
    chat.send(*facts, *([] if acknowledged else [q(19)]))
    if acknowledged:
        assert chat.send(answer="no").status == "sales_offer"
    assert chat.send(answer="no").status == "below_minimum_paused"
    r = chat.send(change("quantity", 100, "estimate"))
    assert r.status == "collecting" and r.lead.quantity.minimum_answer is None
    assert r.reply == chat.policy.templates.minimum.format(minimum=20)
    assert not chat.records.requests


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
    a = chat.send(*facts)
    assert chat.send(answer="yes").status == "awaiting_confirmation"
    chat.policy = QualificationPolicy(minimum_quantity=30)
    assert "30" in chat.send(answer="yes").reply
    assert chat.send(mid="1") == a
    chat.policy = QualificationPolicy(required_fields=["email"])
    assert chat.send(q(30), answer="yes").missing_fields == ["email"]
    chat.send(change("email", "a@example.org"))
    assert chat.send(answer="yes").status == "confirmed"
    chat.policy = QualificationPolicy(minimum_quantity=50)
    assert not chat.send().missing_fields


def test_correction_replaces_count(chat):
    chat.send(*facts, q(50))
    r = chat.send(q(15), text="Não são 50, são 15")
    assert r.status == "sales_offer" and r.lead.quantity.exact_count == 15
    assert chat.state.lead.quantity.evidence == {"exact_count": ["2"]}


def test_estimate_replaces_minimum(chat):
    chat.send(*facts)
    chat.send(answer="yes")
    for exact in (False, True):
        chat.policy = QualificationPolicy(require_exact_quantity=exact)
        r = chat.send(change("quantity", 30, "estimate"), mid=f"estimate-{exact}")
        assert r.lead.quantity.threshold is None and r.status == "collecting"
        assert chat.state.pending_question.kind == "minimum"
        assert chat.state.lead.quantity.evidence == {"estimate": [f"estimate-{exact}"]}
        r = chat.send(answer="yes", mid=f"yes-{exact}")
        assert r.lead.quantity.estimate == 30 and r.lead.quantity.minimum_answer
        assert chat.state.lead.quantity.evidence == {
            "estimate": [f"estimate-{exact}"],
            "minimum_answer": [f"yes-{exact}"],
        }
        assert r.status == ("collecting" if exact else "awaiting_confirmation")
    assert chat.send(q(19)).lead.quantity.threshold is None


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
    with pytest.raises(InvalidExtraction):
        chat.send(q(35), text="pelo menos 30", mid="retry")
    assert chat.records == before

    ctx = chat.script.calls[-1]
    assert ctx.threshold == 30
    assert ctx.facts == {f["field"]: f["value"] for f in facts} | known
    assert ctx.prompt == before.state.pending_question
    assert "20" in ctx.prompt.text
    assert [e.assistant for e in ctx.recent] == [
        m.text for m in before.messages if m.position == 1
    ]

    result = chat.send(answer="yes", mid="retry")
    assert chat.script.calls[-1] == ctx.model_copy(update={"text": "sim"})
    # The visible question named the old minimum, so its answer cannot count.
    assert result.lead.quantity.minimum_answer is None
    assert result.status == (
        "awaiting_confirmation" if "exact_count" in known else "collecting"
    )
    calls = len(chat.script.calls)
    assert chat.send(mid="retry") == result and chat.send(mid="ack") == original
    assert len(chat.script.calls) == calls
