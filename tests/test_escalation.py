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
