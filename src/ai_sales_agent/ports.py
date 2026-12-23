from contextlib import AbstractContextManager, contextmanager
from contextvars import ContextVar
from time import monotonic
from typing import Protocol
from uuid import UUID

from pydantic import ConfigDict

from .models import (
    Context,
    Conversation,
    Message,
    Model,
    OperatorEvent,
    SalesRequest,
    Text,
    Turn,
)


class Forbidden(Exception):
    pass


class InvalidExtraction(Exception):
    pass


class Unavailable(Exception):
    pass


class Caller(Model):
    model_config = ConfigDict(frozen=True)
    owner_key: Text


class Completion(Model):
    raw: object
    input_tokens: int | None = None
    output_tokens: int | None = None


class Extractor(Protocol):
    def extract(self, context: Context) -> Completion: ...


class Transaction(Protocol):
    state: Conversation | None

    def has_event(self, event_id: str) -> bool: ...
    def audit(self, state: Conversation, event: OperatorEvent) -> None: ...
    def request(self, record: SalesRequest) -> None: ...
    def resolve(self) -> None: ...
    def replay(self, message_id: str) -> Turn | None: ...
    def history(self) -> list[Message]: ...
    def save(
        self, state: Conversation, turn: Turn, messages: list[Message]
    ) -> None: ...


class Store(Protocol):
    operation_timeout: int

    def lock(self, id: UUID, caller: Caller) -> AbstractContextManager[Transaction]: ...


_deadline: ContextVar[float | None] = ContextVar("operation_deadline", default=None)


def remaining(limit: float) -> float:
    end = _deadline.get()
    if end is None:
        return limit
    left = end - monotonic()
    if left <= 0:
        raise Unavailable
    return min(limit, left)


@contextmanager
def operation(store: Store, id: UUID, caller: Caller):
    token = _deadline.set(monotonic() + store.operation_timeout)
    try:
        with store.lock(id, caller) as tx:
            remaining(store.operation_timeout)
            yield tx
            remaining(store.operation_timeout)
    finally:
        _deadline.reset(token)
