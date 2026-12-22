import hashlib
from contextlib import contextmanager
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from ..models import Conversation, Message, OperatorEvent, Record, SalesRequest, Turn
from ..ports import Caller, Forbidden, Unavailable


def encode(record: Record):
    data = record.model_dump_json()
    return Jsonb(type(record).model_validate_json(data).model_dump(mode="json"))


class Unit:
    def __init__(self, connection: psycopg.Connection, id: UUID, caller: Caller):
        self.connection = connection
        self.id = id
        self.owner = caller.owner_key
        self.state: Conversation | None = None
        row = connection.execute(
            "select owner_key, data::text from intake.conversations where id=%s", (id,)
        ).fetchone()
        if row:
            if row[0] != self.owner:
                raise Forbidden
            self.state = Conversation.model_validate_json(row[1])
            if self.state.id != id or self.state.owner_key != self.owner:
                raise Forbidden

    def replay(self, message_id: str):
        row = self.connection.execute(
            "select data::text from intake.turns where conversation_id=%s and message_id=%s",
            (self.id, message_id),
        ).fetchone()
        if not row:
            return None
        t = Turn.model_validate_json(row[0])
        if (
            t.conversation_id != self.id
            or t.response.conversation_id != self.id
            or t.message_id != message_id
        ):
            raise Unavailable
        return t

    def history(self):
        rows = self.connection.execute(
            "select data::text from intake.messages where conversation_id=%s and turn_no>(select coalesce(max(turn_no),0)-4 from intake.turns where conversation_id=%s) order by turn_no,position",
            (self.id, self.id),
        )
        items = [Message.model_validate_json(row[0]) for row in rows]
        if any(m.conversation_id != self.id for m in items):
            raise Unavailable
        return items

    def _state(self, s: Conversation):
        if s.id != self.id or s.owner_key != self.owner:
            raise Forbidden
        self.connection.execute(
            "insert into intake.conversations values (%s,%s,%s) on conflict(id) do update set data=excluded.data where intake.conversations.owner_key=excluded.owner_key",
            (self.id, self.owner, encode(s)),
        )

    def save(self, state: Conversation, turn: Turn, messages: list[Message]):
        self._state(state)
        self.connection.execute(
            "insert into intake.turns values (%s,%s,%s,%s)",
            (self.id, turn.message_id, turn.turn_no, encode(turn)),
        )
        for m in messages:
            self.connection.execute(
                "insert into intake.messages values (%s,%s,%s,%s)",
                (self.id, m.turn_no, m.position, encode(m)),
            )

    def request(self, record: SalesRequest):
        self.connection.execute(
            "insert into intake.requests (conversation_id,message_id,data) values (%s,%s,%s)",
            (self.id, record.message_id, encode(record)),
        )

    def resolve(self):
        self.connection.execute(
            "update intake.requests set resolved=true where conversation_id=%s and not resolved",
            (self.id,),
        )

    def has_event(self, event_id: str):
        return (
            self.connection.execute(
                "select 1 from intake.events where conversation_id=%s and event_id=%s",
                (self.id, event_id),
            ).fetchone()
            is not None
        )

    def audit(self, state: Conversation, event: OperatorEvent):
        self._state(state)
        self.connection.execute(
            "insert into intake.events values (%s,%s,%s,%s)",
            (self.id, event.event_id, event.effective_turn_boundary, encode(event)),
        )


class Postgres:
    def __init__(self, url: str, timeout: int = 2):
        self.url = url
        self.timeout = timeout

    @contextmanager
    def lock(self, id: UUID, caller: Caller):
        key = int.from_bytes(
            hashlib.blake2b(id.bytes, digest_size=8).digest(), signed=True
        )
        try:
            with psycopg.connect(self.url, connect_timeout=5) as connection:
                connection.isolation_level = psycopg.IsolationLevel.READ_COMMITTED
                connection.execute(
                    "select set_config('lock_timeout',%s,true)", (f"{self.timeout}s",)
                )
                connection.execute("select pg_advisory_xact_lock(%s)", (key,))
                yield Unit(connection, id, caller)
        except (psycopg.Error, ValidationError):
            raise Unavailable from None
