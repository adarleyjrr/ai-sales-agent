from .models import Conversation, Prompt, PublicLead
from .policy import FieldName

LABELS = {
    "name": "nome",
    "phone": "telefone",
    "city": "cidade",
    "product": "produto",
    "business_type": "tipo de negócio",
    "deadline": "prazo",
    "email": "e-mail",
    "delivery_destination": "destino da entrega",
    "intended_use": "uso pretendido",
    "quantity": "quantidade",
}


def collect(s: Conversation, field: FieldName) -> Prompt:
    lead = s.lead
    if field != "quantity" and field in s.unresolved_fields:
        return Prompt(
            kind="clarify",
            field=field,
            text=f"Pode esclarecer o seguinte dado: {LABELS[field]}?",
        )
    if field == "quantity":
        n = s.policy_snapshot.minimum_quantity
        if field in s.unresolved_fields:
            return Prompt(
                kind="clarify",
                field=field,
                text="Pode esclarecer a quantidade de peças?",
            )
        if lead.quantity.minimum_answer:
            return Prompt(
                kind="exact", field=field, text="Qual é a quantidade exata de peças?"
            )
        return Prompt(
            kind="minimum",
            field=field,
            threshold=n,
            text=f"Nosso pedido mínimo é de {n} peças. Você sabe se vai precisar de pelo menos essa quantidade?",
        )
    if (
        not s.asked_use
        and not lead.intended_use
        and lead.business_type
        and "restaurante" in lead.business_type.value.lower()
        and lead.product
        and "uniforme" in lead.product.value.lower()
        and not s.unresolved_fields
    ):
        s.asked_use = True
        return Prompt(
            kind="collect",
            field="intended_use",
            text="Os uniformes são para a equipe da cozinha, do salão ou para ambas?",
        )
    return Prompt(
        kind="collect",
        field=field,
        text="Qual é o seu nome?"
        if field == "name"
        else f"Pode informar {LABELS[field]}?",
    )


def summary(lead: PublicLead) -> str:
    parts = [
        f"{LABELS[k]}: {v}"
        for k, v in lead.model_dump(exclude_none=True, exclude={"quantity"}).items()
    ]
    if lead.quantity.exact_count is not None:
        parts.append(f"{lead.quantity.exact_count} peças")
    q = lead.quantity
    if q.estimate is not None:
        parts.append(f"estimativa de {q.estimate} peças")
    if q.threshold:
        parts.append(
            ("pelo menos " if q.minimum_answer else "menos de ")
            + f"{q.threshold} peças"
        )
    return "Resumo do pedido: " + ", ".join(parts).replace("?", "") + "."


CHOICE = "Ainda não tenho essa informação. Quer terminar o cadastro e levar essa dúvida para a equipe de vendas ou prefere falar com alguém agora?"
