import re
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


class Fact(Record):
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
    field: FieldName
    op: Literal["set", "clear", "ambiguous", "estimate", "exact"]
    value: Text | NonNegativeInt | None
    evidence: Text


class Minimum(Model):
    threshold: PositiveInt
    answer: bool
    evidence: Text


class Extraction(Model):
    changes: list[Change]
    answer: Literal["yes", "no", "none"]
    intent: Literal[
        "none", "request_person", "continue_intake", "approve_summary", "reject_summary"
    ]
    questions: list[Text]
    minimum: Minimum | None = None


def contains_number(span: str, n: int) -> bool:
    words = [
        "zero",
        "um",
        "dois",
        "três",
        "quatro",
        "cinco",
        "seis",
        "sete",
        "oito",
        "nove",
        "dez",
        "onze",
        "doze",
        "treze",
        "quatorze",
        "quinze",
        "dezesseis",
        "dezessete",
        "dezoito",
        "dezenove",
        "vinte",
    ]
    names = dict(enumerate(words)) | dict(
        zip(
            range(30, 101, 10),
            [
                "trinta",
                "quarenta",
                "cinquenta",
                "sessenta",
                "setenta",
                "oitenta",
                "noventa",
                "cem",
            ],
        )
    )
    if 20 < n < 100 and n % 10:
        names[n] = names[n // 10 * 10] + " e " + names[n % 10]
    return bool(
        re.search(rf"(?<!\d){n}(?!\d)", span)
        or (n in names and re.search(rf"\b{names[n]}\b", span.lower()))
    )


def validate_result(ctx: Context, raw: object) -> Extraction:
    x = Extraction.model_validate(raw)
    seen = set()
    m = x.minimum
    if m and (
        m.threshold != ctx.threshold
        or m.evidence not in ctx.text
        or not contains_number(m.evidence, m.threshold)
    ):
        raise ValueError("minimum")
    if any(q not in ctx.text for q in x.questions):
        raise ValueError("question")
    if (x.answer, x.intent) in {("yes", "reject_summary"), ("no", "approve_summary")}:
        raise ValueError("conflict")
    answer = m.answer if m else None
    if (
        ctx.prompt
        and ctx.prompt.kind == "minimum"
        and ctx.prompt.threshold == ctx.threshold
        and x.answer != "none"
    ):
        if m and m.answer != (x.answer == "yes"):
            raise ValueError("conflict")
        answer = x.answer == "yes"
    for c in x.changes:
        if c.field in seen or c.evidence not in ctx.text:
            raise ValueError("evidence")
        seen.add(c.field)
        if c.op in ("clear", "ambiguous"):
            if c.value is not None or (c.field == "quantity" and m):
                raise ValueError("conflict")
        elif c.field == "quantity":
            if (
                c.op not in ("exact", "estimate")
                or not isinstance(c.value, int)
                or not contains_number(c.evidence, c.value)
            ):
                raise ValueError("count")
            if c.op == "exact":
                numeral = rf"(?<!\d){c.value}(?!\d)"
                uncertain = rf"\b(?:uns|umas|cerca de|aproximadamente|talvez sejam|mais ou menos)\s+{numeral}"
                alternatives = rf"(?:{numeral}\s+ou\s+\d+|\d+\s+ou\s+{numeral})"
                if re.search(uncertain + "|" + alternatives, ctx.text, re.IGNORECASE):
                    raise ValueError("uncertain count")
            if (
                c.op == "exact"
                and answer is not None
                and (c.value >= ctx.threshold) != answer
            ):
                raise ValueError("conflict")
        elif (
            c.op != "set"
            or not isinstance(c.value, str)
            or c.value.casefold() not in c.evidence.casefold()
        ):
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
