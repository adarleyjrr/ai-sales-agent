import hashlib
from string import Formatter
from typing import TYPE_CHECKING, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, PositiveInt, model_validator

if TYPE_CHECKING:
    from .models import Conversation, Extraction, Prompt

TextField = Literal[
    "name",
    "phone",
    "city",
    "product",
    "email",
    "business_type",
    "intended_use",
    "deadline",
    "delivery_destination",
]
FieldName = TextField | Literal["quantity"]
FIELDS = get_args(TextField)
OFFERS = {"offer_sales": "offer_sales"}


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, validate_assignment=True)


class Templates(Model):
    model_config = ConfigDict(frozen=True)
    label_name: str = "nome"
    label_phone: str = "telefone"
    label_city: str = "cidade"
    label_product: str = "produto"
    label_business_type: str = "tipo de negócio"
    label_deadline: str = "prazo"
    label_email: str = "e-mail"
    label_delivery_destination: str = "destino da entrega"
    label_intended_use: str = "uso pretendido"
    name: str = "Qual é o seu nome?"
    collect: str = "Pode informar {field}?"
    clarify: str = "Pode esclarecer o seguinte dado: {field}?"
    exact: str = "Qual é a quantidade exata de peças?"
    minimum: str = "Nosso pedido mínimo é de {minimum} peças. Você sabe se vai precisar de pelo menos essa quantidade?"
    use: str = "Os uniformes são para a equipe da cozinha, do salão ou para ambas?"
    product_choice: str = "Ainda não tenho essa informação. Quer terminar o cadastro e levar essa dúvida para a equipe de vendas ou prefere falar com alguém agora?"
    offer_sales: str = (
        "Nosso pedido mínimo é de {minimum} peças. Quer falar com a equipe de vendas?"
    )
    correction: str = "O que você gostaria de corrigir?"
    review: str = "{summary} Está tudo correto?"
    confirmed: str = "Resumo confirmado. Obrigado!"
    summary: str = "Resumo do pedido: {details}."
    fact: str = "{field}: {value}"
    uncertain: str = "{field} a confirmar"
    count: str = "{count} peças"
    estimate: str = "estimativa de {count} peças"
    at_least: str = "pelo menos {minimum} peças"
    below: str = "menos de {minimum} peças"

    def label(self, field: str) -> str:
        return getattr(self, f"label_{field}")

    @model_validator(mode="after")
    def validate_templates(self):
        def slots(template: str):
            return sorted(
                (name, spec, conversion or "")
                for _, name, spec, conversion in Formatter().parse(template)
                if name is not None
            )

        for key, field in type(self).model_fields.items():
            value = getattr(self, key)
            default = field.default
            if (
                not value.strip()
                or value.count("?") != default.count("?")
                or slots(value) != slots(default)
            ):
                raise ValueError("Invalid template: " + key)
        return self


class QualificationPolicy(Model):
    templates: Templates = Templates()
    required_fields: list[TextField] = Field(
        default_factory=lambda: ["name", "phone", "city", "product"]
    )
    minimum_quantity: PositiveInt = 20
    require_exact_quantity: bool = False
    below_minimum_action: str = "offer_sales"
    max_clarification_attempts: PositiveInt = 2

    @model_validator(mode="after")
    def check_settings(self):
        if (
            len(set(self.required_fields)) != len(self.required_fields)
            or self.below_minimum_action not in OFFERS
        ):
            raise ValueError("unsupported policy")
        return self

    @property
    def optional_fields(self):
        return [f for f in FIELDS if f not in self.required_fields]

    @property
    def version(self):
        return hashlib.sha256(self.model_dump_json().encode()).hexdigest()


def changed_fields(before: "Conversation", after: "Conversation") -> set[FieldName]:
    """Compare lead values and disputes, so restating a detail is not a change."""

    def value(s: "Conversation", field: TextField):
        fact = getattr(s.lead, field)
        return fact and fact.value, field in s.unresolved_fields

    def quantity(s: "Conversation"):
        return s.lead.quantity.model_dump(exclude={"evidence"})

    changed: set[FieldName] = {f for f in FIELDS if value(before, f) != value(after, f)}
    if quantity(before) != quantity(after):
        changed.add("quantity")
    return changed


def apply_changes(s: "Conversation", x: "Extraction", mid: str):
    from .models import Fact, Quantity

    prompt = s.pending_question
    if prompt and prompt.kind == "minimum" and x.answer != "none":
        s.failed_attempts.pop("quantity", None)

    for c in x.changes:
        if c.field == "quantity":
            # Any quantity statement replaces all earlier quantity evidence.
            s.lead.quantity = Quantity()
            if c.op == "exact" and isinstance(c.value, int):
                s.lead.quantity = Quantity(
                    exact_count=c.value, evidence={"exact_count": [mid]}
                )
            elif c.op == "estimate" and isinstance(c.value, int):
                s.lead.quantity = Quantity(
                    estimate=c.value, evidence={"estimate": [mid]}
                )
            if c.op in ("exact", "clear"):
                s.failed_attempts.pop("quantity", None)
            continue
        if c.op == "ambiguous":
            if c.field not in s.unresolved_fields:
                s.unresolved_fields.append(c.field)
            continue
        if c.field in s.unresolved_fields:
            s.unresolved_fields.remove(c.field)
        s.failed_attempts.pop(c.field, None)
        setattr(
            s.lead,
            c.field,
            Fact(value=c.value, message_ids=[mid], classification=c.classification)
            if isinstance(c.value, str)
            else None,
        )

    answer = x.minimum_answer(prompt, s.policy_snapshot.minimum_quantity)
    if answer is not None:
        q = s.lead.quantity
        s.lead.quantity = Quantity(
            exact_count=q.exact_count,
            estimate=q.estimate,
            minimum_answer=answer,
            threshold=s.policy_snapshot.minimum_quantity,
            evidence={**q.evidence, "minimum_answer": [mid]},
        )


def eligibility(s: "Conversation"):
    q = s.lead.quantity
    p = s.policy_snapshot
    if q.exact_count is not None:
        return "eligible" if q.exact_count >= p.minimum_quantity else "below"
    if q.threshold != p.minimum_quantity:
        return "missing"
    if q.minimum_answer is False:
        return "below"
    return (
        "eligible" if q.minimum_answer and not p.require_exact_quantity else "missing"
    )


def missing(s: "Conversation") -> list[FieldName]:
    required: list[FieldName] = [
        k
        for k in s.policy_snapshot.required_fields
        if not getattr(s.lead, k) or k in s.unresolved_fields
    ]
    if eligibility(s) != "eligible":
        required.append("quantity")
    return required


def disputes(s: "Conversation") -> list[TextField]:
    return [k for k in s.policy_snapshot.required_fields if k in s.unresolved_fields]


def unanswered(prompt: "Prompt", x: "Extraction") -> bool:
    """Return whether a reply to a clarification failed to address its field."""
    ops = {c.op for c in x.changes if c.field == prompt.field}
    if prompt.kind == "minimum":
        question_alone = x.questions and not x.changes
        return (
            x.answer == "none"
            and not question_alone
            and ops.isdisjoint({"exact", "clear"})
        )
    return prompt.kind == "clarify" and (
        not x.questions or x.answer != "none" or "ambiguous" in ops
    )


def clarification_failed(s: "Conversation", x: "Extraction") -> bool:
    prompt = s.pending_question
    pending: list[FieldName] = [*disputes(s)]
    if "quantity" in missing(s):
        pending.append("quantity")
    key = prompt.field if prompt else None
    if prompt and key and key in pending and unanswered(prompt, x):
        s.failed_attempts[key] = s.failed_attempts.get(key, 0) + 1
    return any(
        s.failed_attempts.get(k, 0) >= s.policy_snapshot.max_clarification_attempts
        for k in pending
    )


def should_ask_use(s: "Conversation", x: "Extraction") -> bool:
    lead = s.lead
    return bool(
        not s.asked_use
        and not lead.intended_use
        and not s.unresolved_fields
        and any(c.field in ("business_type", "product") for c in x.changes)
        and lead.business_type
        and lead.business_type.classification == "restaurant"
        and lead.product
        and lead.product.classification == "uniform"
    )
