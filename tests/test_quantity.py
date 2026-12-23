from ai_sales_agent.policy import QualificationPolicy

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
