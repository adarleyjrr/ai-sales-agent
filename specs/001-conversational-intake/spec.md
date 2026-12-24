# Feature Specification: Conversational intake

**Feature Branch**: `main`

**Created**: 2026-12-20

**Status**: Draft

**Input**: f01 · [Conversational intake](handoff.md) · [Source revision](source.json)

## Clarifications

The session records the decisions behind the numbered requirements. Use the functional requirements and success criteria below for implementation and verification.

### Session 2026-12-20

- Q: How should the system recognize a retried customer message and prevent duplicate processing? → A: Require a caller-supplied message ID unique within the conversation. Return the original result on retry without processing again.
- Q: What should happen when a customer sends another message after confirming their order summary? → A: Freeze the confirmed lead and retain subsequent messages for sales without restarting automated intake.
- Q: What should happen when a customer below the minimum order declines sales assistance? → A: Stop questioning, retain the lead and resume intake if the customer revises the quantity.
- Q: What should happen when a customer provides the last required detail and asks an unsupported product question in the same message? → A: Save both, offer the sales choice first and show the summary if the customer continues.
- Q: Who should be allowed to submit messages to a conversation in this first version? → A: Only an authenticated internal caller that verifies the customer owns the conversation before forwarding a message.

### Session 2026-12-24

- Q: What happens to earlier quantity details when the customer says something new about quantity? → A: The new statement replaces all of them, including any minimum answer. Asking about the minimum again is acceptable.
- Q: How should limits, ranges and alternatives such as “até 20”, “entre 30 e 40” or “15 ou 25” be handled? → A: Treat them all as unclear and ask the minimum question. Hand off to sales if two replies leave it unclear. One extra question is better than a rule for every phrase.

## User Scenarios & Testing

### User Story 1 - Confirm an accurate order summary (Priority: P1)

As a customer, I can describe my order in Brazilian Portuguese, correct it in my own words and check what sales will receive.

**Why this priority**: Sales needs current contact and order details the customer has actually approved.

**Independent Test**: Give André’s opening message, answer a follow-up, supply a phone number and review the summary before confirming.

**Acceptance Scenarios**:

1. **Given** a new conversation, **when** the customer says “Oi, sou o André, tenho um restaurante em Campinas e preciso de 50 uniformes”, **then** capture all five facts, leave intended use unknown and ask one relevant question.
2. **Given** a question about intended use, **when** André replies “Pra cozinha. Na verdade, vou precisar de 60”, **then** record kitchen use and 60 uniforms, retain both messages and preserve unrelated facts.
3. **Given** the phone number completes the required details, **when** the assistant summarizes the order, **then** show 60 and ask for confirmation. Before approval, a correction requires a fresh summary and approval if still eligible. Confirmation ends qualification questions.
4. **Given** a summary awaiting approval, **when** the customer withdraws the phone number, **then** clear only that value, request it again and prevent approval of the outdated summary.
5. **Given** a confirmed summary for 60 uniforms, **when** the customer later requests 70, **then** retain the new message for sales, keep the confirmed summary at 60 and ask no further qualification questions.
6. **Given** a pending summary, **when** the customer rejects it without details and then replies “sim” to the correction question, **then** keep the lead unconfirmed. Require a fresh summary and separate approval even if the facts stay the same.

### User Story 2 - Check the minimum without guessing (Priority: P1)

As a customer, I can continue when I know I meet the minimum even if I am still counting pieces.

**Why this priority**: The quantity determines whether sales receives a qualified lead.

**Independent Test**: Supply only the four required details and vary the quantity evidence and policy.

**Acceptance Scenarios**:

1. **Given** an unknown count, **when** the customer answers “sim” to the 20-piece minimum question, **then** request summary approval immediately, showing the minimum acknowledgment and leaving the count unknown.
2. **Given** 20 pieces qualify, **when** the customer corrects the count to 19, **then** revoke eligibility, explain the minimum and offer sales help. Accepting records an unqualified request. Declining creates no request and stops questioning. If the customer later revises 19 to 20 with all required details still present, show the summary for approval immediately.
3. **Given** a minimum of 30 and an exact count requirement, **when** the customer answers yes to the question mentioning 30, **then** ask for the count. An exact 30 permits summary review.
4. **Given** the customer withdraws the only evidence of eligibility, **when** the order is reassessed, **then** ask about the minimum again.
5. **Given** a pending summary for 20 pieces, **when** the customer says “Talvez sejam 15 ou 25”, **then** invalidate the review, record no count and ask the minimum question. Use neither the old count nor either alternative to qualify or offer sales.
6. **Given** a declined offer at 19 pieces, **when** the customer asks an unsupported product question, **then** save it silently without a request. A later revision to 20 resumes intake without repeating the saved question.
7. **Given** a pending minimum question, **when** the customer replies “até 20”, **then** record no count and ask it again. A “sim” then prompts summary review. A second unclear reply hands off to sales without a third attempt.

### User Story 3 - Get help without repeating details (Priority: P2)

As a customer, I can ask for a person or save a product question for sales while finishing intake.

**Why this priority**: Customers need a way forward when the assistant lacks reliable information.

**Independent Test**: Start with a partial order and exercise each sales choice and the clarification limit separately.

**Acceptance Scenarios**:

1. **Given** an unsupported product question, **when** the customer elects to continue, **then** save the question for sales and resume from the next missing detail. Choosing immediate help instead ends intake with the question and partial summary.
2. **Given** any unfinished conversation, **when** the customer requests a person directly, **then** record the request and reason immediately without requiring more details or marking the lead complete.
3. **Given** an ambiguous city, **when** two attempts to clarify it fail, **then** flag the city for sales, retain known details and end intake without a third attempt. An ambiguous optional detail never causes escalation.
4. **Given** only the phone number is missing, **when** the customer provides it and asks an unsupported product question, **then** save both and ask only the sales choice. Continuing prompts summary review with the phone number. Choosing immediate help records the question and updated details without approving the lead.
5. **Given** only the phone is missing, **when** the customer gives it and asks for a person, **then** include the phone in exactly one sales request, return no reply and leave the lead unconfirmed.

### Edge Cases

- “Uns 30 aventais pra cozinha” describes an estimate. Preserve uncertainty and ask about the minimum if eligibility remains unclear.
- “Sou de Campinas mas a entrega é em Santos” identifies Campinas as the customer city and Santos as the destination.
- Interleave two conversations and restart the service. Each must resume with its own ordered exchanges, pending question and current details.
- If interpretation fails or yields an invalid result, report failure and leave the prior conversation intact.

## Requirements

### Functional Requirements

- **FR-001**: Accept name, email, phone, city, business type, product, quantity, intended use and deadline in any order. Interpret short answers in context and ask at most one relevant question per reply in Brazilian Portuguese.
- **FR-002**: During active intake, apply supplied facts, corrections and explicit withdrawals only. Preserve unmentioned details and ordered history. Recompute missing requirements and eligibility after each change. Trace each fact to supporting customer messages.
- **FR-003**: Use one configurable policy for required details, quantity rules, below-minimum response, clarification limits and wording. All collected details outside the required set are optional except quantity, which has its own rule. Policy changes must work without rewriting questions or decision rules.
- **FR-004**: Record quantity as an exact count, an estimate or unknown. An exact count decides whether the minimum is met. Otherwise ask “Nosso pedido mínimo é de {mínimo} peças. Você sabe se vai precisar de pelo menos essa quantidade?” with the current minimum and use the yes or no. Treat any other quantity statement, such as a limit, range or alternatives, as unknown. A new quantity statement replaces all earlier quantity details, including a minimum answer. A yes or no to the minimum question keeps an earlier estimate and counts even if the same message is unclear about quantity. A reply that gives neither an exact count nor a yes or no is an unsuccessful clarification under FR-007.
- **FR-005**: Below the minimum, explain the threshold and offer sales assistance. Keep the lead unqualified and record a request only upon acceptance. If the customer declines, retain the lead and stop questioning. Save new unsupported questions silently while paused. A direct request for a person still escalates immediately. Resume intake and reassess eligibility when the customer revises the quantity.
- **FR-006**: During active intake, present the current summary as soon as all requirements are met unless a sales choice, escalation or request for corrections after rejection takes precedence. Only explicit approval of that summary makes a lead complete and ready for normal sales handoff. A change or rejection invalidates pending approval. After a rejection without details, ask what to correct. Require a fresh review before accepting approval. After approval, preserve the confirmed lead and summary unchanged. Retain subsequent customer messages in the conversation history for sales without reopening intake.
- **FR-007**: Count unsuccessful clarifications separately for each ambiguous required detail, including quantity. At the limit or on a direct request for a person, even when the same turn completes the required details, stop automated intake and record the reason, unresolved details and partial summary. After human takeover, suppress automated replies until an authorized operator resumes them.
- **FR-008**: During active intake, save unsupported questions without asserting product facts. If escalating, include them in the request without asking a sales question. Otherwise ask “Ainda não tenho essa informação. Quer terminar o cadastro e levar essa dúvida para a equipe de vendas ou prefere falar com alguém agora?” If the same message satisfies the final requirement, save the details and ask the sales choice before showing the summary. If the customer continues and remains eligible, show the summary for separate approval immediately. If they request immediate help, end intake with a sales request.
- **FR-009**: Accept messages only from an authenticated internal caller. The caller must verify that the conversation belongs to the customer before forwarding any message, including a retry. Each successful turn must return the conversation identifier, reply, current lead, missing requirements and status. Isolate customer records across conversations and preserve them through restarts. Reject invalid interpretations before changing any record. Require a caller-supplied message ID unique within each conversation. A retry of a successfully processed message with the same ID in that conversation must return the original result without reprocessing or changing history, lead state or sales requests.
- **FR-010**: Support repeatable offline checks without credentials and separate live evaluations using the same synthetic messages, context and expected facts across providers. Report discrepancies, unsupported assumptions, latency and usage. Exclude sensitive content from logs and evaluation records.

### Key Entities

- **Conversation** holds one ordered exchange history, current lead, pending question, clarification counts and status.
- **Lead** holds the latest customer and order facts, quantity evidence, outstanding requirements and summary approval.
- **Qualification policy** defines what a lead needs for confirmation and when to offer or request help.
- **Sales request** records the conversation, reason, available summary and questions for sales. Early requests remain distinct from confirmed leads.

## Success Criteria

### Measurable Outcomes

- **SC-001**: In every scripted correction and withdrawal case during active intake, the next reply reflects the change, preserves all unrelated facts and asks zero questions about already resolved details.
- **SC-002**: During active intake, every eligible case that does not escalate reaches summary review on the turn that satisfies the final requirement, even with zero optional details. If an unsupported question makes a sales choice necessary, review occurs on the turn the eligible customer chooses to continue instead. Rejection without details prompts for corrections before a fresh review. An escalation takes precedence over review, including on the final detail. Zero unconfirmed summaries enter normal handoff.
- **SC-003**: All quantity boundary and policy override cases in Story 2 yield the expected decision without inventing a count.
- **SC-004**: Each accepted or required escalation produces exactly one request, including after replay. Identical text with a new ID counts as a new turn. Reusing an ID in a different conversation never returns the first conversation’s result. Declined offers produce zero. No clarification exceeds its field limit.
- **SC-005**: Two interleaved conversations retain their full separate histories through restart, with zero unintended changes after either failure case.
- **SC-006**: A live evaluation report covers all seven source examples and identifies every disagreement with the expected facts or uncertainty.
- **SC-007**: Reject every unauthenticated submission at intake. The internal caller must block every attempt by one customer to submit a message to another customer’s conversation, even with a valid conversation and message ID. In both cases, disclose no conversation data and change no records.

## Assumptions

- For development, tests and demos, require name, phone, city and product plus evidence of at least 20 pieces. Accept acknowledgment alone, offer sales below the minimum and allow two clarification attempts per ambiguous required field. Confirm all five rules with the customer before a live pilot.
- An estimate alone never meets the minimum. A yes applies only to the preceding question.
- The linked handoff preserves the delivery constraints, development setup, persistence checks and evaluation cases. Live evaluation depends on access to the extraction provider.
- Scope ends at recording sales readiness or a request. Product retrieval, CRM writes, live transfers and WhatsApp belong to later features.
