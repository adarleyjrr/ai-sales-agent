"""Saved conversations through the sole adapter, its SDK stack and the HTTP API."""

import json
import logging
from copy import deepcopy
from pathlib import Path
from uuid import UUID, uuid4

import httpx2
import pytest
from fastapi.testclient import TestClient
from hypothesis import settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from ai_sales_agent.adapters import gemini, postgres
from ai_sales_agent.api import create_app
from ai_sales_agent.intake import operator, process_message
from ai_sales_agent.models import (
    Conversation,
    Lead,
    Message,
    Operator,
    OperatorEvent,
    SalesRequest,
    Turn,
)
from ai_sales_agent.policy import QualificationPolicy
from ai_sales_agent.ports import Caller, Forbidden, InvalidExtraction, Unavailable

from .fakes import Memory, Records, Script, Wire, change, envelope, output

ID = UUID("6e4cde2c-8c0b-4d0e-9c0e-3a1f6f1e4c11")
TIME = "2026-12-20T12:00:00Z"
POLICY = QualificationPolicy()
SUMMARY = "Resumo do pedido: nome: André, telefone: 00123, cidade: Campinas, produto: uniformes, {count} peças."


def fact(value, classification=None, message_id="saved"):
    return {
        "schema_version": 1,
        "value": value,
        "classification": classification,
        "message_ids": [message_id],
    }


def quantity(count, message_id="saved"):
    return {
        "exact_count": count,
        "estimate": None,
        "minimum_answer": None,
        "threshold": None,
        "evidence": {"exact_count": [message_id]},
    }


def pending(count, revision=1, turn=1):
    return {
        "schema_version": 1,
        "summary_text": SUMMARY.format(count=count),
        "lead_revision": revision,
        "policy_version": POLICY.version,
        "presenting_turn": turn,
    }


def prompt(kind, text, field=None, threshold=None):
    return {"kind": kind, "text": text, "field": field, "threshold": threshold}


def review_prompt(count):
    return prompt("review", SUMMARY.format(count=count) + " Está tudo correto?")


def saved_conversation(**lead):
    """A stored version 1 record, written out so a changed type cannot hide."""
    absent = dict.fromkeys(
        ["email", "business_type", "intended_use", "deadline", "delivery_destination"]
    )
    return {
        "schema_version": 1,
        "id": str(ID),
        "owner_key": "owner",
        "last_turn_no": 1,
        "lead": {
            "schema_version": 1,
            "pending_review": pending(40),
            "confirmed_review": None,
            "name": fact("André"),
            "phone": fact("00123"),
            "city": fact("Campinas"),
            "product": fact("uniformes", "uniform"),
            "quantity": quantity(40),
            **absent,
            **lead,
        },
        "status": "awaiting_confirmation",
        "pending_question": review_prompt(40),
        "interrupted_question": None,
        "unresolved_fields": [],
        "failed_attempts": {},
        "saved_questions": [],
        "automation_mode": "auto",
        "policy_snapshot": POLICY.model_dump(mode="json"),
        "revision": 1,
        "asked_use": False,
    }


def public(lead):
    count = lead["quantity"]
    return {
        k: v["value"] if v else None
        for k, v in lead.items()
        if k not in ("schema_version", "pending_review", "confirmed_review", "quantity")
    } | {"quantity": {k: v for k, v in count.items() if k != "evidence"}}


def load(record):
    """Rebuild stored rows from JSON, as after a restart."""
    state = Conversation.model_validate_json(json.dumps(record))
    reply = record["pending_question"]["text"]
    response = {
        "conversation_id": record["id"],
        "lead": public(record["lead"]),
        "reply": reply,
        "missing_fields": [] if record["lead"]["phone"] else ["phone"],
        "status": record["status"],
    }
    turn = {
        "schema_version": 1,
        "conversation_id": record["id"],
        "time": TIME,
        "message_id": "saved",
        "turn_no": 1,
        "response": response,
        "policy_version": POLICY.version,
        "effective_action": record["pending_question"]["kind"],
    }
    messages = [
        {
            "schema_version": 1,
            "conversation_id": record["id"],
            "time": TIME,
            "turn_no": 1,
            "position": position,
            "text": text,
        }
        for position, text in enumerate(["Sou o André de Campinas", reply])
    ]
    return Records(
        state=state,
        turns={"saved": Turn.model_validate_json(json.dumps(turn))},
        messages=[Message.model_validate_json(json.dumps(m)) for m in messages],
    )


class Intake:
    """The service started from its own configuration, with simulated edges."""

    def __init__(self, client, store, wire):
        self.client = client
        self.store = store
        self.wire = wire

    @property
    def records(self) -> Records:
        return self.store.data[ID]

    @property
    def snapshot(self):
        assert self.records.state
        return self.records.state.model_dump(mode="json")

    def send(self, text, raw=None, mid="message", status=200, **headers):
        if raw is not None:
            self.wire.replies = [envelope(raw)]
        response = self.client.post(
            f"/conversations/{ID}/messages",
            json={"message_id": mid, "text": text},
            headers=headers,
        )
        assert response.status_code == status, response.text
        return response.json()

    def context(self):
        (part,) = json.loads(self.wire.requests[-1].content)["contents"][0]["parts"]
        return json.loads(part["text"])


@pytest.fixture
def start(monkeypatch):
    clients = []

    def run(record=None):
        store, wire = Memory(), Wire()
        store.data[ID] = load(record or saved_conversation())
        for key, value in {
            "DATABASE_URL": "synthetic",
            "INTAKE_SERVICE_TOKEN": "secret-token",
            "GEMINI_API_KEY": "secret-key",
            "GEMINI_MODEL": "gemini-test",
        }.items():
            monkeypatch.setenv(key, value)
        monkeypatch.setattr(postgres, "Postgres", lambda *_: store)
        monkeypatch.setattr(
            httpx2.AsyncHTTPTransport,
            "handle_async_request",
            lambda _, request: wire.handle_async_request(request),
        )
        client = TestClient(
            create_app(),
            headers={"Authorization": "Bearer secret-token", "X-Customer-ID": "owner"},
        )
        client.__enter__()
        clients.append(client)
        return Intake(client, store, wire)

    yield run
    for client in clients:
        client.__exit__(None, None, None)


CORRECTION = "Na verdade são 60, pode confirmar"
CORRECTED = output(
    change("quantity", 60) | {"classification": None}, intent="approve_summary"
)
APPROVED = output(answer="yes", intent="approve_summary")


def test_canonical_fields_are_covered_by_the_snapshot():
    record = saved_conversation()
    assert set(record) == set(Conversation.model_fields)
    assert set(record["lead"]) == set(Lead.model_fields)
    state = Conversation.model_validate_json(json.dumps(record))
    assert state.model_dump(mode="json") == record


def test_corrected_review_needs_separate_approval_and_replays(start):
    intake = start()
    before = intake.snapshot
    revised = intake.send(CORRECTION, CORRECTED, mid="correct")
    assert set(revised) == {
        "conversation_id",
        "lead",
        "reply",
        "missing_fields",
        "status",
    }
    assert revised["status"] == "awaiting_confirmation"
    assert revised["reply"] == SUMMARY.format(count=60) + " Está tudo correto?"
    assert revised["lead"] == public(before["lead"]) | {
        "quantity": public({"quantity": quantity(60)})["quantity"]
    }
    # Everything except the corrected quantity and its new review is unchanged,
    # including values, classifications and the messages that support them.
    corrected = before | {
        "last_turn_no": 2,
        "revision": 2,
        "pending_question": review_prompt(60),
        "lead": before["lead"]
        | {
            "quantity": quantity(60, "correct"),
            "pending_review": pending(60, revision=2, turn=2),
        },
    }
    assert intake.snapshot == corrected and not intake.records.requests
    context = intake.context()
    assert context["facts"]["exact_count"] == 40 and context["text"] == CORRECTION
    assert context["prompt"] == review_prompt(40)
    assert "owner" not in json.dumps(context) and str(ID) not in json.dumps(context)

    approved = intake.send("Sim, pode confirmar", APPROVED, mid="approve")
    assert approved["status"] == "confirmed"
    assert approved["reply"] == POLICY.templates.confirmed
    confirmed = corrected | {
        "last_turn_no": 3,
        "status": "confirmed",
        "pending_question": None,
        "lead": corrected["lead"]
        | {
            "pending_review": None,
            "confirmed_review": {
                "schema_version": 1,
                "snapshot": pending(60, revision=2, turn=2),
                "approving_message_id": "approve",
            },
        },
    }
    assert intake.snapshot == confirmed and not intake.records.requests

    # Confirmation freezes the lead. Later messages are kept without a reply.
    silent = intake.send("Agora quero 90", mid="later")
    assert silent["reply"] is None and silent["lead"] == approved["lead"]
    assert intake.snapshot == confirmed | {"last_turn_no": 4}

    records = deepcopy(intake.records)
    for mid, original in [("correct", revised), ("approve", approved)]:
        assert intake.send("texto diferente", mid=mid) == original
    assert intake.records == records and len(intake.wire.requests) == 2
    check_history(
        records,
        [
            ("correct", CORRECTION, revised, "review"),
            ("approve", "Sim, pode confirmar", approved, "confirmed"),
            ("later", "Agora quero 90", silent, "confirmed"),
        ],
    )


def check_history(records, turns):
    """Compare stored turns and messages with what the caller sent and received."""
    assert list(records.turns) == ["saved", *(mid for mid, *_ in turns)]
    expected = []
    for number, (mid, text, response, action) in enumerate(turns, 2):
        turn = records.turns[mid]
        assert (turn.conversation_id, turn.message_id, turn.turn_no) == (
            ID,
            mid,
            number,
        )
        assert turn.response.model_dump(mode="json") == response
        assert turn.reply == response["reply"]
        assert turn.policy_version == POLICY.version
        assert turn.effective_action == action
        expected.append((ID, number, 0, text))
        if response["reply"]:
            expected.append((ID, number, 1, response["reply"]))
    assert [
        (m.conversation_id, m.turn_no, m.position, m.text) for m in records.messages[2:]
    ] == expected


@pytest.mark.parametrize(
    "text, proposed, status, stored, missing",
    [
        ("São 15, pode confirmar", change("quantity", 15), "sales_offer", 15, True),
        (
            "Uns 60, pode confirmar",
            change("quantity", 60, "estimate", "Uns 60"),
            "collecting",
            None,
            True,
        ),
        (
            "Entre 60 e 80, pode confirmar",
            change("quantity", None, "ambiguous", "Entre 60 e 80"),
            "collecting",
            None,
            True,
        ),
        ("São 20, pode confirmar", change("quantity", 20), "awaiting_confirmation", 20, False),
    ],
)  # fmt: skip
def test_corrected_quantity_is_requalified(
    start, text, proposed, status, stored, missing
):
    intake = start()
    raw = output(proposed | {"classification": None}, intent="approve_summary")
    result = intake.send(text, raw, mid="correct")
    assert result["status"] == status
    assert result["missing_fields"] == (["quantity"] if missing else [])
    assert result["lead"]["quantity"]["exact_count"] == stored
    lead = intake.records.state.lead
    assert lead.confirmed_review is None and not intake.records.requests
    assert bool(lead.pending_review) != missing
    supported = list(lead.quantity.evidence.values())
    assert supported == ([["correct"]] if proposed["value"] else [])
    policy = intake.records.state.policy_snapshot
    assert (
        policy.required_fields,
        policy.minimum_quantity,
        policy.require_exact_quantity,
        policy.below_minimum_action,
        policy.max_clarification_attempts,
    ) == (["name", "phone", "city", "product"], 20, False, "offer_sales", 2)
    if missing:
        assert "20 peças" in result["reply"]


def test_minimum_answer_with_estimate_keeps_separate_evidence(start):
    intake = start()
    vague = change("quantity", 60, "estimate", "Uns 60") | {"classification": None}
    intake.send("Uns 60", output(vague), mid="estimate")
    result = intake.send("Sim", output(answer="yes"), mid="minimum")
    assert result["status"] == "awaiting_confirmation"
    assert "estimativa de 60 peças, pelo menos 20 peças" in result["reply"]
    assert intake.records.state.lead.quantity.model_dump() == {
        "exact_count": None,
        "estimate": 60,
        "minimum_answer": True,
        "threshold": 20,
        "evidence": {"estimate": ["estimate"], "minimum_answer": ["minimum"]},
    }


def test_optional_use_question_is_asked_once(start):
    record = saved_conversation(phone=None, pending_review=None)
    record |= {
        "status": "collecting",
        "pending_question": prompt("collect", "Pode informar telefone?", "phone"),
    }
    intake = start(record)
    business = change("business_type", "restaurante") | {"classification": "restaurant"}
    result = intake.send("Tenho um restaurante", output(business), mid="use")
    assert result["reply"] == POLICY.templates.use
    assert intake.records.state.asked_use
    assert intake.records.state.lead.business_type.classification == "restaurant"
    again = intake.send("Tenho um restaurante", output(business), mid="again")
    assert again["reply"] == "Pode informar telefone?"


def test_public_errors_are_sanitized(start, caplog):
    caplog.set_level(logging.DEBUG)
    intake = start()
    before = deepcopy(intake.records)
    sent = "mensagem sigilosa"

    def rejected(status, code, **kwargs):
        body = intake.send(kwargs.pop("text", sent), status=status, **kwargs)
        assert body == {"code": code}
        assert intake.records == before

    rejected(401, "unauthorized", Authorization="Bearer other")
    rejected(403, "forbidden", **{"X-Customer-ID": " "})
    rejected(403, "forbidden", **{"X-Customer-ID": "foreign"})
    # Ownership is checked before replay, so a known ID reveals nothing.
    rejected(403, "forbidden", mid="saved", **{"X-Customer-ID": "foreign"})
    rejected(422, "invalid_request", text=" ")
    rejected(422, "invalid_request", mid=" ")
    assert not intake.wire.requests
    for reply, status, code in [
        (envelope("sigilosa"), 502, "invalid_extraction"),
        (envelope(output(questions=["inventada"])), 502, "invalid_extraction"),
        ((400, {"error": {"message": "sigilosa"}}), 503, "unavailable"),
        ((429, {"error": {"message": "sigilosa"}}), 503, "unavailable"),
        (httpx2.ReadTimeout("sigilosa"), 503, "unavailable"),
    ]:
        intake.wire.replies = [reply]
        rejected(status, code)
    assert len(intake.wire.requests) == 5
    assert intake.send(CORRECTION, CORRECTED)["status"] == "awaiting_confirmation"
    for value in ("sigilosa", "secret-token", "secret-key", CORRECTION, str(ID)):
        assert value not in caplog.text


def test_only_one_generation_path_remains():
    from google.genai.models import Models

    assert gemini.ADAPTER == "pydantic"
    assert not hasattr(gemini.Gemini("synthetic", "gemini-test"), "client")
    # The synchronous SDK method was the direct path.
    assert Models.generate_content.__name__ not in Path(gemini.__file__).read_text()


STAFF = Operator(reference="staff", owner_key="owner", conversation_id=ID)
QUESTION = "Tem azul?"


def missing_phone():
    record = saved_conversation(phone=None, pending_review=None)
    return record | {
        "status": "collecting",
        "pending_question": prompt("collect", "Pode informar telefone?", "phone"),
        "saved_questions": [{"message_id": "saved", "span": "Entregam hoje?"}],
    }


@pytest.mark.parametrize(
    "record, text, proposed, count",
    [
        (
            missing_phone(),
            f"Meu telefone é 00123, quero falar com um vendedor. {QUESTION}",
            change("phone", "00123"),
            40,
        ),
        (
            saved_conversation(),
            f"Na verdade são 60, quero falar com um vendedor. {QUESTION}",
            change("quantity", 60),
            60,
        ),
    ],
    ids=["last detail", "correction"],
)
def test_person_request_takes_priority_and_happens_once(
    start, record, text, proposed, count
):
    intake = start(record)
    raw = output(
        proposed | {"classification": None},
        intent="request_person",
        questions=[QUESTION],
    )
    # An approval in the same message changes nothing about the priority.
    if count == 60:
        raw["answer"] = "yes"
    result = intake.send(text, raw, mid="help")
    assert result["status"] == "sales_requested" and result["reply"] is None
    assert result["missing_fields"] == []
    assert result["lead"]["phone"] == "00123"
    assert result["lead"]["quantity"]["exact_count"] == count
    state = intake.records.state
    assert state.automation_mode == "human" and state.pending_question is None
    assert state.lead.pending_review is None and state.lead.confirmed_review is None
    questions = [*record["saved_questions"], {"message_id": "help", "span": QUESTION}]
    assert intake.snapshot["saved_questions"] == questions
    check_request(intake.records, "help", count, questions, "open")

    # A replay and a failed resume leave the takeover alone.
    records = deepcopy(intake.records)
    assert intake.send("outra coisa", mid="help") == result
    for bad in (
        STAFF.model_copy(update={"owner_key": "foreign"}),
        STAFF.model_copy(update={"conversation_id": uuid4()}),
    ):
        with pytest.raises(Forbidden):
            operator(intake.store, bad, ID, "resume", "resume")
    assert intake.records == records

    silent = intake.send("Pode continuar? Sim, confirmo", mid="silent")
    assert silent["reply"] is None and silent["status"] == "sales_requested"
    assert intake.records.messages[-1].text == "Pode continuar? Sim, confirmo"
    assert len(intake.wire.requests) == 1

    operator(intake.store, STAFF, ID, "resume", "resume")
    check_request(intake.records, "help", count, questions, "resolved")
    check_event(intake.records, "resume", "resume", 3)
    resumed = deepcopy(intake.records)
    operator(intake.store, STAFF, ID, "resume", "resume")
    operator(intake.store, STAFF, ID, "resume", "takeover")
    assert intake.records == resumed
    # The original response survives later state changes.
    assert intake.send("outra coisa", mid="help") == result
    assert intake.records == resumed and len(intake.wire.requests) == 1

    fresh = intake.send("Oi", output(), mid="after")
    assert fresh["status"] == "awaiting_confirmation"
    assert f"{count} peças" in fresh["reply"]
    check_request(intake.records, "help", count, questions, "resolved")


def check_request(records, mid, count, questions, resolution):
    (request,) = records.requests
    data = request.model_dump(mode="json")
    assert data.pop("time") and data == {
        "schema_version": 1,
        "conversation_id": str(ID),
        "message_id": mid,
        "reason": "direct_request",
        "flagged_fields": [],
        "partial_summary": SUMMARY.format(count=count),
        "saved_questions": questions,
        "resolution_state": resolution,
    }
    assert set(data) | {"time"} == set(SalesRequest.model_fields)


def check_event(records, event_id, action, boundary):
    event = records.events[event_id]
    data = event.model_dump(mode="json")
    assert data.pop("time") and data == {
        "schema_version": 1,
        "conversation_id": str(ID),
        "event_id": event_id,
        "operator_reference": "staff",
        "action": action,
        "effective_turn_boundary": boundary,
    }
    assert set(data) | {"time"} == set(OperatorEvent.model_fields)


class Expected:
    """An independent account of one complete, eligible conversation."""

    def __init__(self, owner):
        self.owner = owner
        self.count = 40
        self.status = "awaiting_confirmation"
        self.human = False
        self.reviewing = True
        self.confirmed_by = None
        self.turns = 1
        self.replies = 1
        self.responses = {}
        self.requests = []
        self.events = {}


class Conversations(RuleBasedStateMachine):
    """Two customers interleaving turns, failures, replays and operator commands."""

    def __init__(self):
        super().__init__()
        self.store = Memory()
        self.script = Script()
        self.calls = 0
        self.ids = 0
        self.expected = {}
        for owner in ("ana", "bia"):
            id = uuid4()
            record = saved_conversation() | {"id": str(id), "owner_key": owner}
            self.store.data[id] = load(record)
            self.expected[id] = Expected(owner)

    def new_id(self):
        self.ids += 1
        return f"m{self.ids}"

    def process(self, id, mid, text="oi", raw=None, owner=None):
        self.script.raw = raw if raw is not None else output()
        caller = Caller(owner_key=owner or self.expected[id].owner)
        return process_message(
            self.store, self.script, POLICY, caller, id, mid, text
        ).model_dump()

    conversations = st.integers(0, 1)
    counts = st.sampled_from([20, 40, 60])
    signals = st.sampled_from(["none", "approve", "reject", "request"])

    def pick(self, index):
        id = list(self.expected)[index]
        return id, self.expected[id]

    def message(self, count, signal):
        changes = [change("quantity", count)] if count else []
        extra = {
            "none": {},
            "approve": {"answer": "yes", "intent": "approve_summary"},
            "reject": {"answer": "no", "intent": "reject_summary"},
            "request": {"intent": "request_person"},
        }[signal]
        return f"{count} ok", output(*changes, **extra)

    @rule(index=conversations, count=st.none() | counts, signal=signals)
    def turn(self, index, count, signal):
        id, want = self.pick(index)
        mid = self.new_id()
        text, raw = self.message(count, signal)
        result = self.process(id, mid, text, raw)
        want.turns += 1
        want.responses[mid] = result
        reply = None
        if not want.human and want.status != "confirmed":
            self.calls += 1
            changed = count is not None and count != want.count
            want.count = count or want.count
            if signal == "request":
                want.status, want.human, want.reviewing = "sales_requested", True, False
                want.requests.append([mid, want.count, "open"])
            elif signal == "reject" and want.reviewing and not changed:
                want.status, want.reviewing = "collecting", False
                reply = POLICY.templates.correction
            elif signal == "approve" and want.reviewing and not changed:
                want.status, want.reviewing = "confirmed", False
                want.confirmed_by = mid
                reply = POLICY.templates.confirmed
            else:
                want.status, want.reviewing = "awaiting_confirmation", True
                reply = review_prompt(want.count)["text"]
            want.replies += reply is not None
        assert result["reply"] == reply and result["status"] == want.status
        assert result["lead"]["quantity"]["exact_count"] == want.count

    @rule(
        index=conversations,
        count=counts,
        signal=signals,
        failure=st.sampled_from(["write", "provider", "foreign evidence", "conflict"]),
    )
    def failed_turn(self, index, count, signal, failure):
        id, want = self.pick(index)
        active = not want.human and want.status != "confirmed"
        text, raw = self.message(count, signal)
        error = Unavailable
        if failure == "write":
            self.store.fail = True
        elif not active:
            return
        elif failure == "provider":
            raw = Unavailable()
        else:
            error = InvalidExtraction
            other = (
                change("phone", "00999")
                if failure == "foreign evidence"
                else change("quantity", 20)
            )
            raw = raw | {"changes": [*raw["changes"], other]}
        before = deepcopy(self.store.data)
        mid = self.new_id()
        try:
            with pytest.raises(error):
                self.process(id, mid, text, raw)
        finally:
            self.store.fail = False
        self.calls += active
        assert self.store.data == before
        # The failed ID was never reserved. Reuse it for a valid message.
        assert not self.store.data[id].replay(mid)

    @precondition(lambda self: any(e.responses for e in self.expected.values()))
    @rule(data=st.data(), foreign=st.booleans())
    def replay(self, data, foreign):
        id = data.draw(
            st.sampled_from([k for k, e in self.expected.items() if e.responses])
        )
        want = self.expected[id]
        mid = data.draw(st.sampled_from(list(want.responses)))
        before = deepcopy(self.store.data)
        if foreign:
            with pytest.raises(Forbidden):
                self.process(id, mid, owner="ana" if want.owner == "bia" else "bia")
        else:
            assert self.process(id, mid, "outro texto") == want.responses[mid]
        assert self.store.data == before

    @rule(
        index=conversations,
        action=st.sampled_from(["takeover", "resume"]),
        event=st.sampled_from(["e1", "e2", "e3", "e4"]),
        authorized=st.booleans() | st.just(True),
    )
    def control(self, index, action, event, authorized):
        id, want = self.pick(index)
        other = "ana" if want.owner == "bia" else "bia"
        identity = Operator(
            reference="staff",
            owner_key=want.owner if authorized else other,
            conversation_id=id,
        )
        if not authorized:
            with pytest.raises(Forbidden):
                operator(self.store, identity, id, event, action)
            return
        operator(self.store, identity, id, event, action)
        if event in want.events:
            return
        want.events[event] = (action, want.turns)
        if action == "takeover":
            want.human = True
        elif want.human:
            want.human = False
            for request in want.requests:
                request[2] = "resolved"
            if want.status != "confirmed":
                want.status, want.reviewing = "collecting", False

    @invariant()
    def matches(self):
        assert len(self.script.calls) == self.calls
        for id, want in self.expected.items():
            records = self.store.data[id]
            state = records.state
            lead = state.lead
            assert (state.id, state.owner_key) == (id, want.owner)
            assert (state.status, state.automation_mode) == (
                want.status,
                "human" if want.human else "auto",
            )
            assert lead.quantity.exact_count == want.count
            assert lead.phone.value == "00123" and lead.name.value == "André"
            assert bool(lead.pending_review) == want.reviewing
            if want.reviewing:
                assert f"{want.count} peças" in lead.pending_review.summary_text
            confirmed = lead.confirmed_review
            assert (
                confirmed.approving_message_id if confirmed else None
            ) == want.confirmed_by
            assert state.last_turn_no == want.turns == len(records.turns)
            positions = [m.position for m in records.messages]
            assert (positions.count(0), positions.count(1)) == (
                want.turns,
                want.replies,
            )
            assert [[r.message_id, r.resolution_state] for r in records.requests] == [
                [mid, resolution] for mid, _, resolution in want.requests
            ]
            for request, (_, count, _) in zip(
                records.requests, want.requests, strict=True
            ):
                assert request.partial_summary == SUMMARY.format(count=count)
            assert sum(r.resolution_state == "open" for r in records.requests) <= 1
            assert {
                k: (e.action, e.effective_turn_boundary)
                for k, e in records.events.items()
            } == want.events


Conversations.TestCase.settings = settings(
    max_examples=60, stateful_step_count=30, deadline=None
)
TestConversations = Conversations.TestCase
