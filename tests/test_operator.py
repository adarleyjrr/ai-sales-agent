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
