import pytest

from ai_sales_agent.policy import QualificationPolicy

from .fakes import change, facts


@pytest.mark.parametrize("paused", [True, False])
def test_direct(chat, paused):
    chat.send(*facts[:3], change("quantity", 19 if paused else 20))
    if paused:
        chat.send(answer="no")
    a = chat.send(
        facts[3], intent="request_person", mid="help", questions=["Tem azul?"]
    )
    assert (
        a.status == "sales_requested" and a.reply is None and chat.send(mid="help") == a
    )
    (req,) = chat.records.requests
    assert (
        req.reason == "direct_request"
        and "00123" in req.partial_summary
        and req.saved_questions
    )
    assert not chat.state.lead.pending_review


@pytest.mark.parametrize("limit", [1, 2, 3])
def test_limit(chat, limit):
    chat.policy = QualificationPolicy(max_clarification_attempts=limit)
    for _ in range(3):
        chat.send()
    assert not chat.state.failed_attempts
    a = chat.send(change("city", None, "ambiguous", "A ou B"))
    for _ in range(limit):
        assert "cidade" in a.reply
        a = chat.send()
    assert not a.reply and chat.records.requests[0].reason == "clarification_limit"
    assert chat.state.failed_attempts == {"city": limit}


def test_counters(chat):
    chat.send(change("city", None, "ambiguous", "A ou B"))
    chat.send()
    chat.send(
        change("city", None, "clear", "retire cidade"),
        change("name", None, "ambiguous", "A ou B"),
    )
    chat.send()
    assert chat.state.failed_attempts == {"name": 1}
    chat.send(facts[0], change("email", None, "ambiguous", "email?"))
    for _ in range(3):
        chat.send()
    assert not chat.records.requests and not chat.state.failed_attempts


@pytest.mark.parametrize("initial_limit,active_limit", [(2, 2), (2, 3), (3, 2)])
def test_quantity_clarification_uses_current_limit(chat, initial_limit, active_limit):
    chat.policy.max_clarification_attempts = initial_limit
    chat.send(*facts, change("quantity", 20))
    dispute = chat.send(change("quantity", None, "ambiguous", "15 ou 25"))
    assert dispute.reply == chat.policy.templates.clarify_quantity
    assert not chat.state.failed_attempts

    for attempt in range(1, active_limit):
        result = chat.send(text="Ainda não sei")
        assert chat.state.failed_attempts == {"quantity": attempt}
        assert result.reply == chat.policy.templates.clarify_quantity
        assert not chat.records.requests
        if attempt == 1:
            chat.policy.max_clarification_attempts = active_limit

    result = chat.send(text="Ainda não sei", mid="limit")
    assert chat.state.failed_attempts == {"quantity": active_limit}
    assert result.lead.quantity.exact_count is None
    assert result.status == "sales_requested" and result.reply is None
    assert chat.state.pending_question is None
    assert chat.send(mid="limit") == result
    (request,) = chat.records.requests
    assert request.reason == "clarification_limit"
    assert request.flagged_fields == ["quantity"]
    assert request.message_id == "limit"
