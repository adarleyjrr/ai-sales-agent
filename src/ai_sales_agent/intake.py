from typing import Literal
from uuid import UUID

from . import replies
from .models import (
    ConfirmedReview,
    Context,
    Conversation,
    Exchange,
    Extraction,
    Message,
    Operator,
    OperatorEvent,
    PendingReview,
    Prompt,
    PublicLead,
    PublicQuantity,
    Quantity,
    Reason,
    Response,
    SalesRequest,
    SavedQuestion,
    Turn,
    validate_result,
)
from .policy import (
    FIELDS,
    OFFERS,
    FieldName,
    QualificationPolicy,
    apply_changes,
    changed_fields,
    clarification_failed,
    disputes,
    eligibility,
    missing,
    should_ask_use,
)
from .ports import Caller, Extractor, Forbidden, InvalidExtraction, Store, operation


def public(s: Conversation) -> PublicLead:
    values = {
        k: f.value
        for k in FIELDS
        if (f := getattr(s.lead, k)) and k not in s.unresolved_fields
    }
    quantity = PublicQuantity(**s.lead.quantity.model_dump(exclude={"evidence"}))
    return PublicLead(quantity=quantity, **values)


def context(
    s: Conversation, history: list[Message], text: str, p: QualificationPolicy
) -> Context:
    recent = []
    for m in history:
        if m.position == 0:
            recent.append(
                Exchange(alias=f"t{len(recent) + 1}", customer=m.text, assistant=None)
            )
        elif recent:
            recent[-1].assistant = m.text
    values = public(s).model_dump(exclude_none=True)
    values.update(values.pop("quantity"))
    if values.get("threshold") != p.minimum_quantity:
        # An answer to a superseded minimum is not a current fact.
        values.pop("minimum_answer", None)
        values.pop("threshold", None)
    return Context(
        text=text,
        facts=values,
        unresolved=s.unresolved_fields,
        prompt=s.pending_question,
        recent=recent[-4:],
        threshold=p.minimum_quantity,
    )


def ask_correction(s: Conversation) -> str:
    s.lead.pending_review = None
    s.status = "collecting"
    s.pending_question = Prompt(
        kind="correction", text=s.policy_snapshot.templates.correction
    )
    return s.pending_question.text


def decide(s: Conversation, x: Extraction, mid: str) -> str | None:
    p = s.policy_snapshot
    previous = s.pending_question
    s.pending_question = None
    review = s.lead.pending_review
    s.lead.pending_review = None
    needed = missing(s)
    if (
        review
        and previous
        and previous.kind == "review"
        and review.lead_revision == s.revision
        and review.policy_version == p.version
        and not needed
        and (x.intent == "approve_summary" or x.answer == "yes")
    ):
        s.lead.confirmed_review = ConfirmedReview(
            snapshot=review, approving_message_id=mid
        )
        s.status = "confirmed"
        return p.templates.confirmed
    if needed:
        s.status = "collecting"
        field = (disputes(s) or needed)[0]
        # Keep a withdrawn requirement in focus when returning from review.
        if field != "quantity" and not review and should_ask_use(s, x):
            s.asked_use = True
            s.pending_question = Prompt(
                kind="collect", field="intended_use", text=p.templates.use
            )
        else:
            s.pending_question = replies.collect(s, field)
    else:
        s.status = "awaiting_confirmation"
        summary = replies.summary(public(s), p.templates, s.unresolved_fields)
        s.lead.pending_review = PendingReview(
            summary_text=summary,
            lead_revision=s.revision,
            policy_version=p.version,
            presenting_turn=s.last_turn_no,
        )
        s.pending_question = Prompt(
            kind="review", text=p.templates.review.format(summary=summary)
        )
    return s.pending_question.text


def escalate(s: Conversation, mid: str, reason: Reason) -> SalesRequest:
    s.status = "sales_requested"
    s.automation_mode = "human"
    s.pending_question = None
    s.lead.pending_review = None
    return SalesRequest(
        conversation_id=s.id,
        message_id=mid,
        reason=reason,
        flagged_fields=list(dict.fromkeys([*missing(s), *s.unresolved_fields])),
        partial_summary=replies.summary(public(s), s.policy_snapshot.templates),
        saved_questions=s.saved_questions,
    )


def advance(
    s: Conversation,
    x: Extraction,
    mid: str,
    edited: set[FieldName],
    threshold_changed: bool,
) -> tuple[str | None, SalesRequest | None]:
    p = s.policy_snapshot
    s.saved_questions.extend(SavedQuestion(message_id=mid, span=q) for q in x.questions)
    choosing = s.status == "product_choice"
    pending_offer = (
        s.status == "sales_offer"
        and not threshold_changed
        and eligibility(s) == "below"
    )
    if pending_offer and x.answer == "yes":
        return None, escalate(s, mid, "below_minimum_accepted")
    if x.intent == "request_person":
        return None, escalate(s, mid, "product_help" if choosing else "direct_request")
    if s.status == "below_minimum_paused" and "quantity" not in edited:
        return None, None
    if pending_offer and x.answer == "no":
        s.status = "below_minimum_paused"
        s.pending_question = None
        return None, None
    if clarification_failed(s, x):
        return None, escalate(s, mid, "clarification_limit")
    if (
        s.pending_question
        and s.pending_question.kind == "review"
        and not edited
        and (x.intent == "reject_summary" or x.answer == "no")
    ):
        correction = ask_correction(s)
        if not x.questions:
            return correction, None
    if choosing and edited:
        s.interrupted_question = None
    if x.questions or (choosing and x.intent != "continue_intake"):
        if not choosing:
            previous = s.pending_question
            if previous and previous.kind == "correction" and edited:
                previous = None
            s.interrupted_question = previous
        s.lead.pending_review = None
        s.status = "product_choice"
        s.pending_question = Prompt(
            kind="product_choice", text=p.templates.product_choice
        )
        return p.templates.product_choice, None
    if choosing:
        interrupted = s.interrupted_question
        s.interrupted_question = None
        if interrupted and interrupted.kind == "correction":
            return ask_correction(s), None
        s.pending_question = None
    if eligibility(s) == "below":
        s.lead.pending_review = None
        if pending_offer:
            return None, None
        s.status = "sales_offer"
        s.pending_question = Prompt(
            kind="sales_offer",
            text=getattr(p.templates, OFFERS[p.below_minimum_action]).format(
                minimum=p.minimum_quantity
            ),
        )
        return s.pending_question.text, None
    return decide(s, x, mid), None


def process_message(
    store: Store,
    extractor: Extractor,
    policy: QualificationPolicy,
    caller: Caller,
    id: UUID,
    message_id: str,
    text: str,
) -> Response:
    if not text.strip() or not message_id.strip():
        raise ValueError("blank message")
    with operation(store, id, caller) as tx:
        if old := tx.replay(message_id):
            return old.response
        p = policy.model_copy(deep=True)
        s = tx.state or Conversation(
            id=id, owner_key=caller.owner_key, policy_snapshot=p
        )
        s.last_turn_no += 1
        reply = None
        request = None
        if s.status != "confirmed" and s.automation_mode == "auto":
            ctx = context(s, tx.history(), text, p)
            completion = extractor.extract(ctx)
            try:
                x = validate_result(ctx, completion.raw)
            except ValueError:
                raise InvalidExtraction from None
            before = s.model_copy(deep=True)
            threshold_changed = s.policy_snapshot.minimum_quantity != p.minimum_quantity
            if threshold_changed:
                q = s.lead.quantity
                if q.threshold:
                    s.lead.quantity = Quantity(
                        exact_count=q.exact_count,
                        estimate=q.estimate,
                        evidence={
                            k: v for k, v in q.evidence.items() if k != "minimum_answer"
                        },
                    )
            s.policy_snapshot = p
            apply_changes(s, x, message_id)
            changed = changed_fields(before, s)
            if changed:
                s.revision += 1
            edited = changed & {c.field for c in x.changes}
            reply, request = advance(s, x, message_id, edited, threshold_changed)
        result = Response(
            conversation_id=id,
            lead=public(s),
            reply=reply,
            missing_fields=missing(s),
            status=s.status,
        )
        turn = Turn(
            conversation_id=id,
            turn_no=s.last_turn_no,
            message_id=message_id,
            response=result,
            policy_version=s.policy_snapshot.version,
            effective_action=s.pending_question.kind
            if reply and s.pending_question
            else s.status,
        )
        messages = [
            Message(conversation_id=id, turn_no=s.last_turn_no, position=0, text=text)
        ]
        if reply:
            messages.append(
                Message(
                    conversation_id=id, turn_no=s.last_turn_no, position=1, text=reply
                )
            )
        tx.save(s, turn, messages)
        if request:
            tx.request(request)
        return result


def operator(
    store: Store,
    identity: Operator,
    id: UUID,
    event_id: str,
    action: Literal["takeover", "resume"],
):
    if not isinstance(identity, Operator) or identity.conversation_id != id:
        raise Forbidden
    with operation(store, id, Caller(owner_key=identity.owner_key)) as tx:
        s = tx.state
        if not s:
            raise Forbidden
        if tx.has_event(event_id):
            return
        event = OperatorEvent(
            conversation_id=id,
            event_id=event_id,
            operator_reference=identity.reference,
            action=action,
            effective_turn_boundary=s.last_turn_no,
        )
        if action == "takeover":
            s.automation_mode = "human"
        elif s.automation_mode == "human":
            tx.resolve()
            s.automation_mode = "auto"
            if s.status not in ("confirmed", "below_minimum_paused"):
                s.status = "collecting"
                s.pending_question = s.interrupted_question = None
                s.lead.pending_review = None
                s.failed_attempts.pop("quantity", None)
                for key in disputes(s):
                    if (
                        s.failed_attempts.get(key, 0)
                        >= s.policy_snapshot.max_clarification_attempts
                    ):
                        s.failed_attempts.pop(key, None)
        tx.audit(s, event)
