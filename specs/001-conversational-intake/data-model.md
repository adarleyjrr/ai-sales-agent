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
- Quantity holds exact_count or estimate (mutually exclusive nonnegative integers), plus independent minimum_answer (yes, no or unknown) and the threshold it addressed. Each item has its own evidence. A replacement count supersedes stale answers and previous counts. Clearing quantity clears its dependent evidence. A fresh minimum answer can coexist with an estimate. Never convert an estimate or acknowledgment into an exact count.
- QualificationPolicy defaults to ordered required_fields [name, phone, city, product], minimum_quantity 20, require_exact_quantity false, below_minimum_action offer_sales and max_clarification_attempts 2. Validate unique known fields excluding quantity, positive threshold and attempt limit, strict boolean and supported action. Bind action to a Portuguese template and reject unimplemented actions at configuration load. Derive optional fields by subtraction.
- Recompute on each active turn with one policy snapshot. Use exact count first, otherwise an answer for the current threshold. Below threshold or a negative answer means below minimum. A positive answer suffices unless exactness is required. Otherwise quantity is missing. List missing or ambiguous required fields in policy order, then quantity if unsatisfied. A policy change invalidates pending review and stale threshold answers. Replays and confirmed snapshots retain their original policy.
- Store pending review as summary text, lead revision, policy version and presenting turn. Include supplied facts, explicit uncertainty and the actual minimum acknowledged. Confirmation freezes this snapshot with approving message ID. Derive normal sales readiness only from confirmed status. Early requests never confer readiness.

## Transition rules

Process under the [turn contract](contracts/messages.md). Pending prompts distinguish field collection, clarification, minimum check, exact count, sales offer, product choice and summary review. Bind short answers only to the last visible prompt.

1. **Suppression.** Confirmed or human-controlled conversations append customer-only turns without extraction or lead edits. A request sets status sales_requested and blocks replies. Takeover also blocks replies independently of status. Only an authenticated, authorized operator command can resume an unfinished conversation, resolving the open request and clearing stale prompts. Preserve facts and history, reset the escalated field's attempt cycle and reassess on the next new message. Never reopen a confirmed lead.
2. **Apply evidence.** Validate the entire extraction before mutation. Apply only explicit changes. Mark ambiguous fields unresolved even if a prior value exists. Exclude disputed values from assertions. Clear ambiguity and its counter on resolution or explicit withdrawal. Invalidate review on any change. A yes with a correction cannot approve the changed summary.
3. **Escalation.** Direct human intent takes priority. Record direct_request, product_help, below_minimum_accepted or clarification_limit as appropriate. Count a failed clarification only after a clarification was asked and the answer fails to resolve that field. Missing values alone do not start a counter. Suspend interrupted clarification during sales choices. At the limit flag the field and stop before another question. Optional ambiguity never escalates.
4. **Product choice.** Save all unsupported questions even alongside new facts. Unless already escalating, move to product_choice and ask the exact [specified question](spec.md#functional-requirements) from FR-008. Continue clears the choice and reevaluates immediately. Immediate help escalates. An unrelated answer leaves the choice pending.
5. **Minimum.** Below minimum enters sales_offer. Explain the configured minimum and ask once whether help is wanted. Acceptance escalates. Decline enters below_minimum_paused with no request. Retain subsequent messages and detect direct help or quantity revisions, otherwise remain silent. A revision clears the pause and rechecks the offer or eligibility. Never apply acceptance of an obsolete offer to a revised eligible quantity.
6. **Review or collect.** If eligible with no missing fields, enter awaiting_confirmation immediately. Only explicit approval of an unchanged, currently pending review enters confirmed. Otherwise show the current summary and ask for approval. A rejection without details asks what to correct. If incomplete, enter collecting. Ask one question about an unresolved requirement, using FR-004 verbatim for unknown minimum evidence and asking for an exact count when still needed. Allow the handoff's kitchen-use follow-up once for the restaurant/uniform context while required details remain missing. Never repeat an optional question or delay eligible review.

Render in Brazilian Portuguese from the selected action. A terminal confirmation may acknowledge success without a question. Requests and later suppressed turns return a null reply. Prioritize direct help even during an interrupted choice.
