from uuid import uuid4

import pytest

from ai_sales_agent.intake import operator
from ai_sales_agent.models import Operator
from ai_sales_agent.ports import Forbidden, InvalidExtraction

from .fakes import change, facts


def test_control(chat):
    chat.send()
    op = Operator(reference="staff", owner_key="owner", conversation_id=chat.id)
    for bad in [
        chat.caller,
        op.model_copy(update={"conversation_id": uuid4()}),
        op.model_copy(update={"owner_key": "bad"}),
    ]:
        with pytest.raises(Forbidden):
            operator(chat.store, bad, chat.id, "1", "takeover")
    with pytest.raises(InvalidExtraction):
        chat.send(action="resume")
    operator(chat.store, op, chat.id, "1", "takeover")
    assert chat.send(text="resume").reply is None and len(chat.script.calls) == 2
    operator(chat.store, op, chat.id, "2", "resume")
    operator(chat.store, op, chat.id, "1", "takeover")
    assert chat.send().reply and len(chat.records.events) == 2
    chat.send(intent="request_person")
    operator(chat.store, op, chat.id, "3", "resume")
    assert chat.records.requests[0].resolution_state == "resolved"
    chat.send(*facts, change("quantity", 20))
    chat.send(answer="yes")
    operator(chat.store, op, chat.id, "4", "takeover")
    operator(chat.store, op, chat.id, "5", "resume")
    assert chat.send().status == "confirmed"


def test_resume_restarts_disputed_city_cycle(chat):
    prompt = chat.send(change("city", None, "ambiguous", "A ou B")).reply
    assert "cidade" in prompt and chat.send().reply == prompt
    assert chat.send().status == "sales_requested"
    assert chat.state.failed_attempts == {"city": 2}
    op = Operator(reference="staff", owner_key="owner", conversation_id=chat.id)
    operator(chat.store, op, chat.id, "resume-city", "resume")
    (original,) = chat.records.requests
    assert (
        original.reason == "clarification_limit"
        and original.resolution_state == "resolved"
    )
    assert chat.state.unresolved_fields == ["city"] and not chat.state.failed_attempts
    assert chat.state.pending_question is None
    assert chat.send().reply == prompt and not chat.state.failed_attempts
    assert chat.send().reply == prompt and chat.state.failed_attempts == {"city": 1}
    assert len(chat.records.requests) == 1
    result = chat.send(mid="limit")
    assert result.reply is None and result.status == "sales_requested"
    assert chat.state.failed_attempts == {"city": 2}
    assert chat.send(mid="limit") == result
    resolved, current = chat.records.requests
    assert resolved == original and current.resolution_state == "open"
    assert current.reason == "clarification_limit" and "city" in current.flagged_fields
