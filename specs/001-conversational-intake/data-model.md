# Phase 1 data model

## Stored records

Use a private PostgreSQL schema with access limited to the application role. Validate JSONB on read and before write with versioned Pydantic models. Store UTC timestamps for audit and use sequence numbers for ordering.

| Record | Key and relationships | Contents and constraints |
| --- | --- | --- |
| Conversation | UUID primary key, immutable opaque owner key | Last turn number, lead, status, pending question, interrupted question, unresolved fields, failed attempts by field, saved question references, automation mode, policy snapshot and revision. Created only with a successful first turn. |
| Turn | Primary key (conversation_id, message_id), unique (conversation_id, turn_no) | Immutable original response including nullable reply, applied policy version and effective action. References conversation. |
| Message | (conversation_id, turn_no, position) references the parent turn by its first two columns | Position 0 is the customer text, 1 the assistant text when present. Both commit with the turn. Customer message ID comes from the turn. |
| Sales request | (conversation_id, originating message_id) references turn | Reason, flagged fields, immutable partial summary, saved question references and resolution state. At most one open request per conversation. |
| Operator event | Conversation and event ID | Authorized operator reference, takeover or resume, time and effective turn boundary. Replays cannot apply the action twice. |

Every read, including history and replay, checks the bound owner. Resolve all evidence within the same conversation. Never copy message bodies into logs, analytics or evaluation reports. Keep snapshots under the same access controls as the lead.

## Lead and policy

- Facts are name, email, phone, city, business_type, product, intended_use and deadline. Keep phone as text. Preserve the customer's deadline wording and distinguish delivery_destination as contextual information outside the required set. Each value carries the supporting customer message IDs. A saved question points to the source message and question span.
- Quantity holds exact_count or estimate (mutually exclusive nonnegative integers), plus independent minimum_answer (yes, no or unknown) and the threshold it addressed. Each item has its own evidence. A new exact count, estimate or ambiguous statement replaces all earlier counts and minimum answers, even compatible ones. A count and answer from the same message are kept together. An ambiguous statement stores no count and leaves quantity unknown. Clearing quantity clears its dependent evidence. A fresh minimum answer can coexist with an estimate. Never convert an estimate or acknowledgment into an exact count.
- QualificationPolicy defaults to ordered required_fields [name, phone, city, product], minimum_quantity 20, require_exact_quantity false, below_minimum_action offer_sales and max_clarification_attempts 2. Validate unique known fields excluding quantity, positive threshold and attempt limit, strict boolean and supported action. Bind action to a Portuguese template and reject unimplemented actions at configuration load. Derive optional fields by subtraction.
- Recompute on each active turn with one policy snapshot. Use exact count first, otherwise an answer for the current threshold. Below threshold or a negative answer means below minimum. A positive answer suffices unless exactness is required. Otherwise quantity is missing. List missing or ambiguous required fields in policy order, then quantity if unsatisfied. A policy change invalidates pending review and stale threshold answers. Replays and confirmed snapshots retain their original policy.
- Store pending review as summary text, lead revision, policy version and presenting turn. Include supplied facts, explicit uncertainty and the actual minimum acknowledged. Confirmation freezes this snapshot with approving message ID. Derive normal sales readiness only from confirmed status. Early requests never confer readiness.

## Canonical fields

These names identify the fields governed by the record, policy and transition rules above and below. They describe logical values. A field can be derived from a stored snapshot without a second copy.

| Fields | Definition |
| --- | --- |
| Conversation.id, Conversation.owner_key | UUID and immutable opaque owner key bound on first success. |
| Conversation.last_turn_no, Conversation.revision | Latest committed turn number and state revision used to detect stale review. |
| Conversation.lead, Conversation.status, Conversation.automation_mode | Current lead, [public status](contracts/messages.md) and independent automation control. |
| Conversation.pending_question, Conversation.interrupted_question | Current visible prompt and suspended prompt, each absent when unused. |
| Conversation.unresolved_fields, Conversation.failed_attempts | Disputed fields other than quantity and nonnegative failed clarification counts by field, including quantity. |
| Conversation.saved_questions, Conversation.policy_snapshot | Saved question references and versioned policy applied to the conversation. |
| Turn.conversation_id, Turn.message_id, Turn.turn_no | Conversation UUID, caller ID and ordered number with the two uniqueness rules above. |
| Turn.response, Turn.reply, Turn.policy_version, Turn.effective_action | Immutable result, its nullable reply, policy version and action for this turn. |
| Message.conversation_id, Message.turn_no, Message.position, Message.text | Parent turn, position 0 or 1 and original text. Omit the assistant row for silence. |
| Lead.name, Lead.email, Lead.phone, Lead.city, Lead.business_type, Lead.product, Lead.intended_use, Lead.deadline, Lead.delivery_destination | Text facts with provenance when known. Preserve phone and deadline as text. Destination is separate from city. |
| Fact.message_ids | Supporting customer message IDs for a supplied value in this conversation. |
| Lead.quantity, Quantity.exact_count, Quantity.estimate | Quantity evidence with at most one nonnegative numeric count, exact or estimated. |
| Quantity.minimum_answer, Quantity.threshold, Quantity.evidence | Yes, no or unknown, the threshold addressed when answered and separate supporting references per item. |
| SavedQuestion.message_id, SavedQuestion.span | Source customer message ID and verbatim question span in that message. |
| QualificationPolicy.required_fields, QualificationPolicy.minimum_quantity, QualificationPolicy.require_exact_quantity, QualificationPolicy.below_minimum_action, QualificationPolicy.max_clarification_attempts | Ordered fields, threshold, exactness, supported action and attempt limit with defaults and validation under Lead and policy. |
| Lead.pending_review, Lead.confirmed_review | Optional review awaiting approval and frozen review after approval. They cannot both be active. |
| PendingReview.summary_text, PendingReview.lead_revision, PendingReview.policy_version, PendingReview.presenting_turn | Exact summary, revision, policy version and turn on which it was shown. |
| ConfirmedReview.snapshot, ConfirmedReview.approving_message_id | Frozen pending review and the customer message that approved it. |
| SalesRequest.conversation_id, SalesRequest.message_id | Composite reference to the originating turn. |
| SalesRequest.reason, SalesRequest.flagged_fields, SalesRequest.partial_summary, SalesRequest.saved_questions, SalesRequest.resolution_state | Escalation reason, unresolved fields, immutable summary, saved references and open or resolved state. |
| OperatorEvent.conversation_id, OperatorEvent.event_id, OperatorEvent.operator_reference | Conversation-scoped event identity and authorized operator reference. |
| OperatorEvent.action, OperatorEvent.time, OperatorEvent.effective_turn_boundary | Takeover or resume, UTC timestamp and last committed turn at the command boundary. |

## Transition rules

Process under the [turn contract](contracts/messages.md). Pending prompts distinguish field collection, clarification, minimum check, exact count, sales offer, product choice, correction and summary review. Bind short answers only to the last visible prompt.

1. **Suppression.** Confirmed or human-controlled conversations append customer-only turns without extraction or lead edits. A request sets status sales_requested and blocks replies. Takeover also blocks replies independently of status. Only an authenticated, authorized operator command can resume an unfinished conversation, resolving the open request and clearing stale prompts. Preserve facts and history, reset the escalated field's attempt cycle and reassess on the next new message. Never reopen a confirmed lead.
2. **Apply evidence.** Validate the entire extraction before mutation. Apply only explicit changes. Mark ambiguous fields other than quantity unresolved even if a prior value exists. Exclude disputed values from assertions. Clear ambiguity and its counter on resolution or explicit withdrawal. Invalidate review on any change. An ambiguous quantity becomes unknown, so ask the minimum question instead of presenting a review or below-minimum offer. A yes or no to that question counts even when the same message has an ambiguous quantity. A yes with a correction cannot approve the changed summary.
3. **Escalation.** Direct human intent takes priority even when this turn completes the lead. Save new facts and questions before taking the partial summary. Escalation ends the turn without review or a sales choice. Record direct_request, product_help, below_minimum_accepted or clarification_limit as appropriate. A yes to a current sales offer records below_minimum_accepted even when the same message also asks for a person. Count a failed clarification only after a clarification was asked and the answer fails to resolve that field. For quantity, count each reply to the minimum question that gives neither an exact count nor a yes or no, except a product question alone. An exact count, a yes or no or a withdrawal clears the quantity counter. Missing values alone do not start a counter. Suspend interrupted clarification during sales choices. At the limit flag the field and stop before another question. Optional ambiguity never escalates.
4. **Product choice.** Save all unsupported questions even alongside new facts. While below_minimum_paused without a quantity revision, save them silently and remain paused unless directly asked for a person. On revision, process the new turn normally without reopening previously saved questions. For a new unsupported question outside that pause, unless already escalating, move to product_choice and ask the exact [specified question](spec.md#functional-requirements) from FR-008. Continue clears the choice and reevaluates immediately. Immediate help escalates. An unrelated answer leaves the choice pending.
5. **Minimum.** Below minimum enters sales_offer. Explain the configured minimum and ask once whether help is wanted. Acceptance escalates. Decline enters below_minimum_paused with no request. Retain subsequent messages and detect direct help or quantity revisions, otherwise remain silent. A revision clears the pause and rechecks the offer or eligibility. Never apply acceptance of an obsolete offer to a revised eligible quantity.
6. **Review or collect.** Only explicit approval of an unchanged, currently pending review enters confirmed. A rejection without details clears the pending review and sets a correction prompt in collecting. This prompt takes precedence over immediate review. A bare yes cannot approve it. On any other eligible turn without a higher-priority action, enter awaiting_confirmation immediately and present the current summary for approval, even if unchanged since rejection. If incomplete, enter collecting. Ask one question about an unresolved requirement, using FR-004 verbatim for unknown minimum evidence and asking for an exact count when still needed. Allow the handoff's kitchen-use follow-up once for the restaurant/uniform context while required details remain missing. Never repeat an optional question or delay eligible review.

Render in Brazilian Portuguese from the selected action. A terminal confirmation may acknowledge success without a question. Requests and later suppressed turns return a null reply. Prioritize direct help even during an interrupted choice.
