from contextlib import AbstractContextManager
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
    def lock(self, id: UUID, caller: Caller) -> AbstractContextManager[Transaction]: ...
