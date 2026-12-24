from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from threading import RLock
from uuid import uuid4

from ai_sales_agent.models import Conversation, Message, Turn
from ai_sales_agent.policy import QualificationPolicy
from ai_sales_agent.ports import Caller, Completion, Forbidden, Unavailable


@dataclass
class Records:
    state: Conversation | None = None
    turns: dict[str, Turn] = field(default_factory=dict)
    messages: list[Message] = field(default_factory=list)

    requests: list = field(default_factory=list)

    events: dict = field(default_factory=dict)

    def has_event(self, event_id):
        return event_id in self.events

    def audit(self, state, event):
        self.state = state
        self.events[event.event_id] = event

    def request(self, record):
        self.requests.append(record)

    def resolve(self):
        self.requests = [
            r.model_copy(update={"resolution_state": "resolved"}) for r in self.requests
        ]

    def replay(self, message_id):
        return self.turns.get(message_id)

    def history(self):
        return self.messages

    def save(self, state, turn, messages):
        self.state = state
        self.turns[turn.message_id] = turn
        self.messages.extend(messages)


class Memory:
    operation_timeout = 20

    def __init__(self):
        self.data = {}
        self.guard = RLock()
        self.fail = False

    @contextmanager
    def lock(self, id, caller):
        with self.guard:
            tx = deepcopy(self.data.get(id, Records()))
            if tx.state and tx.state.owner_key != caller.owner_key:
                raise Forbidden
            yield tx
            if self.fail:
                raise Unavailable
            if tx.state:
                self.data[id] = deepcopy(tx)


class Script:
    def __init__(self):
        self.calls = []
        self.raw: object = {}

    def extract(self, context):
        self.calls.append(context)
        if isinstance(self.raw, Exception):
            raise self.raw
        return Completion(raw=self.raw)


def change(field, value, op=None, span=None):
    return {
        "field": field,
        "value": value,
        "op": op or ("exact" if field == "quantity" else "set"),
        "evidence": span or str(value),
    }


def output(*changes, answer="none", intent="none", questions=None, **kwargs):
    return dict(
        changes=list(changes),
        answer=answer,
        intent=intent,
        questions=questions or [],
        **kwargs,
    )


facts = [
    change(k, v)
    for k, v in zip(
        ["name", "city", "product", "phone"],
        ["André", "Campinas", "uniformes", "00123"],
    )
]


class Chat:
    def __init__(self):
        self.id = uuid4()
        self.caller = Caller(owner_key="owner")
        self.store = Memory()
        self.script = Script()
        self.policy = QualificationPolicy()
        self.n = 0

    @property
    def records(self) -> Records:
        return self.store.data[self.id]

    @property
    def state(self) -> Conversation:
        assert self.records.state
        return self.records.state

    def send(self, *changes, text=None, mid=None, **kwargs):
        from ai_sales_agent.intake import process_message

        self.n += 1
        raw = output(*changes, **kwargs)
        self.script.raw = raw
        text = (
            text
            or " ".join([c["evidence"] for c in changes] + raw["questions"])
            or {"yes": "sim", "no": "não"}.get(kwargs.get("answer", ""), "oi")
        )
        r = process_message(
            self.store,
            self.script,
            self.policy,
            self.caller,
            self.id,
            mid or str(self.n),
            text,
        )
        literal_marks = 0
        if r.status == "awaiting_confirmation":
            facts_shown = r.lead.model_dump(exclude_none=True, exclude={"quantity"})
            literal_marks = sum(value.count("?") for value in facts_shown.values())
        assert not r.reply or r.reply.count("?") == literal_marks + (
            r.status != "confirmed"
        )
        return r
