from collections.abc import Sequence

from .models import Conversation, Prompt, PublicLead
from .policy import FieldName, Templates, should_ask_use


def collect(s: Conversation, field: FieldName) -> Prompt:
    t = s.policy_snapshot.templates
    lead = s.lead
    if field != "quantity" and field in s.unresolved_fields:
        return Prompt(
            kind="clarify",
            field=field,
            text=t.clarify.format(field=t.label(field)),
        )
    if field == "quantity":
        n = s.policy_snapshot.minimum_quantity
        if field in s.unresolved_fields:
            return Prompt(
                kind="clarify",
                field=field,
                text=t.clarify_quantity,
            )
        if lead.quantity.minimum_answer:
            return Prompt(kind="exact", field=field, text=t.exact)
        return Prompt(
            kind="minimum",
            field=field,
            threshold=n,
            text=t.minimum.format(minimum=n),
        )
    if should_ask_use(s):
        s.asked_use = True
        return Prompt(
            kind="collect",
            field="intended_use",
            text=t.use,
        )
    return Prompt(
        kind="collect",
        field=field,
        text=t.name if field == "name" else t.collect.format(field=t.label(field)),
    )


def summary(
    lead: PublicLead, t: Templates, unresolved: Sequence[FieldName] = ()
) -> str:
    parts = [
        t.fact.format(field=t.label(k), value=v)
        for k, v in lead.model_dump(exclude_none=True, exclude={"quantity"}).items()
    ]
    parts.extend(
        t.uncertain.format(field=t.label(k)) for k in unresolved if k != "quantity"
    )
    if lead.quantity.exact_count is not None:
        parts.append(t.count.format(count=lead.quantity.exact_count))
    q = lead.quantity
    if q.estimate is not None:
        parts.append(t.estimate.format(count=q.estimate))
    if q.threshold:
        parts.append(
            (t.at_least if q.minimum_answer else t.below).format(minimum=q.threshold)
        )
    return t.summary.format(details=", ".join(parts))
