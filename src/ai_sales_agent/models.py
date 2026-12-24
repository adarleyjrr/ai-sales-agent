from datetime import UTC, datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import ConfigDict, Field, NonNegativeInt, PositiveInt, model_validator

from .policy import FieldName, Model, QualificationPolicy

Text = Annotated[str, Field(pattern=r"\S")]
Status = Literal[
    "collecting",
    "product_choice",
    "sales_offer",
    "below_minimum_paused",
    "awaiting_confirmation",
    "confirmed",
    "sales_requested",
]


class Record(Model):
    schema_version: Literal[1] = 1


Classification = Literal["restaurant", "uniform", "other"]


class Fact(Record):
    classification: Classification | None = None
    value: Text
    message_ids: list[Text] = Field(min_length=1)


class PublicQuantity(Model):
    exact_count: NonNegativeInt | None = None
    estimate: NonNegativeInt | None = None
    minimum_answer: bool | None = None
    threshold: PositiveInt | None = None

    @model_validator(mode="after")
    def consistent(self) -> Self:
        if (self.exact_count is not None and self.estimate is not None) or (
            (self.threshold is None) != (self.minimum_answer is None)
        ):
            raise ValueError("quantity")
        return self


class Quantity(PublicQuantity):
    evidence: dict[Literal["exact_count", "estimate", "minimum_answer"], list[Text]] = (
        Field(default_factory=dict)
    )

    @model_validator(mode="after")
    def supported(self) -> Self:
        for key in ("estimate", "exact_count", "minimum_answer"):
            if (getattr(self, key) is not None) != bool(self.evidence.get(key)):
                raise ValueError("quantity provenance")
        return self


class PendingReview(Record):
    model_config = ConfigDict(frozen=True)
    summary_text: Text
    lead_revision: NonNegativeInt
    policy_version: Text
    presenting_turn: PositiveInt


class ConfirmedReview(Record):
    model_config = ConfigDict(frozen=True)
    snapshot: PendingReview
    approving_message_id: Text


class Lead(Record):
    pending_review: PendingReview | None = None
    confirmed_review: ConfirmedReview | None = None
    name: Fact | None = None
    email: Fact | None = None
    phone: Fact | None = None
    city: Fact | None = None
    business_type: Fact | None = None
    product: Fact | None = None
    intended_use: Fact | None = None
    deadline: Fact | None = None
    delivery_destination: Fact | None = None
    quantity: Quantity = Quantity()

    @model_validator(mode="after")
    def reviews(self) -> Self:
        if self.pending_review and self.confirmed_review:
            raise ValueError("review conflict")
        return self


class PublicLead(Model):
    name: Text | None = None
    email: Text | None = None
    phone: Text | None = None
    city: Text | None = None
    business_type: Text | None = None
    product: Text | None = None
    intended_use: Text | None = None
    deadline: Text | None = None
    delivery_destination: Text | None = None
    quantity: PublicQuantity


class Response(Model):
    conversation_id: UUID
    lead: PublicLead
    reply: Text | None
    missing_fields: list[FieldName]
    status: Status


class SavedQuestion(Model):
    message_id: Text
    span: Text


class Prompt(Model):
    kind: Literal[
        "collect",
        "clarify",
        "minimum",
        "exact",
        "sales_offer",
        "product_choice",
        "correction",
        "review",
    ]
    text: Text
    field: FieldName | None = None
    threshold: PositiveInt | None = None


class Exchange(Model):
    alias: Text
    customer: Text
    assistant: Text | None


class Context(Model):
    text: Text
    facts: dict[str, str | int | bool | None] = Field(default_factory=dict)
    unresolved: list[FieldName] = Field(default_factory=list)
    prompt: Prompt | None = None
    recent: list[Exchange] = Field(default_factory=list, max_length=4)
    threshold: PositiveInt = 20


class Change(Model):
    classification: Classification | None = None
    field: FieldName
    op: Literal["set", "clear", "ambiguous", "estimate", "exact"]
    value: Text | NonNegativeInt | None
    evidence: Text


class Minimum(Model):
    threshold: PositiveInt
    answer: bool
    evidence: Text

    def settles(self, required: int) -> bool | None:
        """Return the minimum answer this bound implies, if it implies one."""
        if self.answer:
            return True if self.threshold >= required else None
        return False if self.threshold <= required else None


class Extraction(Model):
    changes: list[Change]
    answer: Literal["yes", "no", "none"]
    intent: Literal[
        "none", "request_person", "continue_intake", "approve_summary", "reject_summary"
    ]
    questions: list[Text]
    minimum: Minimum | None = None

    def minimum_answer(self, prompt: Prompt | None, threshold: int) -> bool | None:
        explicit = self.minimum.settles(threshold) if self.minimum else None
        if (
            prompt
            and prompt.kind == "minimum"
            and prompt.threshold == threshold
            and self.answer != "none"
        ):
            answer = self.answer == "yes"
            if explicit is not None and explicit != answer:
                raise ValueError("conflict")
            return answer
        return explicit


def numeric_format(span: str, n: int) -> bool:
    # Only compare a literal digit token. Interpretation of prose belongs to the model.
    return not span.isdecimal() or int(span) == n


def validate_result(ctx: Context, raw: object) -> Extraction:
    x = Extraction.model_validate(raw)
    seen = set()
    m = x.minimum
    if m and (
        m.evidence not in ctx.text or not numeric_format(m.evidence, m.threshold)
    ):
        raise ValueError("minimum")
    if any(q not in ctx.text for q in x.questions):
        raise ValueError("question")
    if (x.answer, x.intent) in {("yes", "reject_summary"), ("no", "approve_summary")}:
        raise ValueError("conflict")
    answer = x.minimum_answer(ctx.prompt, ctx.threshold)
    for c in x.changes:
        if c.field in seen or c.evidence not in ctx.text:
            raise ValueError("evidence")
        seen.add(c.field)
        if c.classification is not None:
            allowed = {
                "product": {"uniform", "other"},
                "business_type": {"restaurant", "other"},
            }
            if c.op != "set" or c.classification not in allowed.get(c.field, set()):
                raise ValueError("classification")
        if c.op in ("clear", "ambiguous"):
            if c.value is not None or (c.field == "quantity" and answer is not None):
                raise ValueError("conflict")
        elif c.field == "quantity":
            if (
                c.op not in ("exact", "estimate")
                or not isinstance(c.value, int)
                or not numeric_format(c.evidence, c.value)
            ):
                raise ValueError("count")
            if c.op == "exact" and (
                (answer is not None and (c.value >= ctx.threshold) != answer)
                or (m and (c.value >= m.threshold) != m.answer)
            ):
                raise ValueError("conflict")
        elif c.op != "set" or not isinstance(c.value, str) or c.value not in c.evidence:
            raise ValueError("fact")
    return x


class Conversation(Record):
    id: UUID
    owner_key: Text
    last_turn_no: NonNegativeInt = 0
    lead: Lead = Lead()
    status: Status = "collecting"
    pending_question: Prompt | None = None
    interrupted_question: Prompt | None = None
    unresolved_fields: list[FieldName] = Field(default_factory=list)
    failed_attempts: dict[FieldName, NonNegativeInt] = Field(default_factory=dict)
    saved_questions: list[SavedQuestion] = Field(default_factory=list)
    automation_mode: Literal["auto", "human"] = "auto"
    policy_snapshot: QualificationPolicy
    revision: NonNegativeInt = 0
    asked_use: bool = False


class Audit(Record):
    model_config = ConfigDict(frozen=True)
    conversation_id: UUID
    time: datetime = Field(default_factory=lambda: datetime.now(UTC))


class Turn(Audit):
    message_id: Text
    turn_no: PositiveInt
    response: Response
    policy_version: Text
    effective_action: Text

    @property
    def reply(self):
        return self.response.reply


class Message(Audit):
    turn_no: PositiveInt
    position: Literal[0, 1]
    text: Text


Reason = Literal[
    "direct_request", "product_help", "below_minimum_accepted", "clarification_limit"
]


class SalesRequest(Audit):
    message_id: Text
    reason: Reason
    flagged_fields: list[FieldName]
    partial_summary: Text
    saved_questions: list[SavedQuestion]
    resolution_state: Literal["open", "resolved"] = "open"


class Operator(Model):
    model_config = ConfigDict(frozen=True)
    reference: Text
    owner_key: Text
    conversation_id: UUID


class OperatorEvent(Audit):
    event_id: Text
    operator_reference: Text
    action: Literal["takeover", "resume"]
    effective_turn_boundary: NonNegativeInt
