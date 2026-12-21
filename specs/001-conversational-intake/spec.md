# Feature Specification: Conversational intake

**Feature Branch**: `main`

**Created**: 2026-12-20

**Status**: Draft

**Input**: f01 · [Conversational intake](handoff.md) · [Source revision](source.json)

## User Scenarios & Testing

### User Story 1 - Confirm an accurate order summary (Priority: P1)

As a customer, I can describe my order in Brazilian Portuguese, correct it in my own words and check what sales will receive.

**Why this priority**: Sales needs current contact and order details the customer has actually approved.

**Independent Test**: Give André’s opening message, answer a follow-up, supply a phone number and review the summary before confirming.

**Acceptance Scenarios**:

1. **Given** a new conversation, **when** the customer says “Oi, sou o André, tenho um restaurante em Campinas e preciso de 50 uniformes”, **then** capture all five facts, leave intended use unknown and ask one relevant question.
2. **Given** a question about intended use, **when** André replies “Pra cozinha. Na verdade, vou precisar de 60”, **then** record kitchen use and 60 uniforms, retain both messages and preserve unrelated facts.
3. **Given** the phone number completes the required details, **when** the assistant summarizes the order, **then** show 60 and ask for confirmation. A correction requires a fresh summary and approval if still eligible. Confirmation ends qualification questions.
4. **Given** a summary awaiting approval, **when** the customer withdraws the phone number, **then** clear only that value, request it again and prevent approval of the outdated summary.

### User Story 2 - Check the minimum without guessing (Priority: P1)

As a customer, I can continue when I know I meet the minimum even if I am still counting pieces.

**Why this priority**: The quantity determines whether sales receives a qualified lead.

**Independent Test**: Supply only the four required details and vary the quantity evidence and policy.

**Acceptance Scenarios**:

1. **Given** an unknown count, **when** the customer answers “sim” to the 20-piece minimum question, **then** request summary approval immediately, showing the minimum acknowledgment and leaving the count unknown.
2. **Given** 20 pieces qualify, **when** the customer corrects the count to 19, **then** revoke eligibility, explain the minimum and offer sales help. Declining creates no request. Accepting records an unqualified request.
3. **Given** a minimum of 30 and an exact count requirement, **when** the customer answers yes to the question mentioning 30, **then** ask for the count. An exact 30 permits summary review.
4. **Given** the customer withdraws the only evidence of eligibility, **when** the order is reassessed, **then** ask about the minimum again.

### User Story 3 - Get help without repeating details (Priority: P2)

As a customer, I can ask for a person or save a product question for sales while finishing intake.

**Why this priority**: Customers need a way forward when the assistant lacks reliable information.

**Independent Test**: Start with a partial order and exercise each sales choice and the clarification limit separately.

**Acceptance Scenarios**:

1. **Given** an unsupported product question, **when** the customer elects to continue, **then** save the question for sales and resume from the next missing detail. Choosing immediate help instead ends intake with the question and partial summary.
2. **Given** any unfinished conversation, **when** the customer requests a person directly, **then** record the request and reason immediately without requiring more details or marking the lead complete.
3. **Given** an ambiguous city, **when** two attempts to clarify it fail, **then** flag the city for sales, retain known details and end intake without a third attempt. An ambiguous optional detail never causes escalation.

### Edge Cases

- “Uns 30 aventais pra cozinha” describes an estimate. Preserve uncertainty and ask about the minimum if eligibility remains unclear.
- “Sou de Campinas mas a entrega é em Santos” identifies Campinas as the customer city and Santos as the destination.
- Interleave two conversations and restart the service. Each must resume with its own ordered exchanges, pending question and current details.
- If interpretation fails or yields an invalid result, report failure and leave the prior conversation intact.

## Requirements

### Functional Requirements

- **FR-001**: Accept name, email, phone, city, business type, product, quantity, intended use and deadline in any order. Interpret short answers in context and ask at most one relevant question per reply in Brazilian Portuguese.
- **FR-002**: Apply supplied facts, corrections and explicit withdrawals only. Preserve unmentioned details and ordered history. Recompute missing requirements and eligibility after each change. Trace each fact to supporting customer messages.
- **FR-003**: Use one configurable policy for required details, quantity rules, below-minimum response, clarification limits and wording. All collected details outside the required set are optional except quantity, which has its own rule. Policy changes must work without rewriting questions or decision rules.
- **FR-004**: Track exact count, estimates and minimum acknowledgment separately. When the count is unknown and minimum evidence is missing, ask “Nosso pedido mínimo é de {mínimo} peças. Você sabe se vai precisar de pelo menos essa quantidade?” Substitute the current minimum. A contradictory correction supersedes prior evidence.
- **FR-005**: Below the minimum, explain the threshold and offer sales assistance. Keep the lead unqualified and record a request only upon acceptance.
- **FR-006**: Once all requirements are met, present the current summary immediately. Only explicit approval of that summary makes a lead complete and ready for normal sales handoff. A change invalidates pending approval.
- **FR-007**: Count unsuccessful clarifications separately for each ambiguous required detail. At the limit or on a direct request for a person, stop automated intake and record the reason, unresolved details and partial summary. After human takeover, suppress automated replies until an authorized operator resumes them.
- **FR-008**: Save unsupported questions without asserting product facts. Ask “Ainda não tenho essa informação. Quer terminar o cadastro e levar essa dúvida para a equipe de vendas ou prefere falar com alguém agora?” Honor either choice.
- **FR-009**: Each successful turn must return the conversation identifier, reply, current lead, missing requirements and status. Isolate customer records across conversations and preserve them through restarts. Reject invalid interpretations before changing any record. Replaying an event must never duplicate a sales request.
- **FR-010**: Support repeatable offline checks without credentials and separate live evaluations using the same synthetic messages, context and expected facts across providers. Report discrepancies, unsupported assumptions, latency and usage. Exclude sensitive content from logs and evaluation records.

### Key Entities

- **Conversation** holds one ordered exchange history, current lead, pending question, clarification counts and status.
- **Lead** holds the latest customer and order facts, quantity evidence, outstanding requirements and summary approval.
- **Qualification policy** defines what a lead needs for confirmation and when to offer or request help.
- **Sales request** records the conversation, reason, available summary and questions for sales. Early requests remain distinct from confirmed leads.

## Success Criteria

### Measurable Outcomes

- **SC-001**: In every scripted correction and withdrawal case, the next reply reflects the change, preserves all unrelated facts and asks zero questions about already resolved details.
- **SC-002**: Every eligible case reaches summary review in the same turn that satisfies the final requirement, even with zero optional details. Zero unconfirmed summaries enter normal handoff.
- **SC-003**: All quantity boundary and policy override cases in Story 2 yield the expected decision without inventing a count.
- **SC-004**: Each accepted or required escalation produces exactly one request, including after replay. Declined offers produce zero. No clarification exceeds its field limit.
- **SC-005**: Two interleaved conversations retain their full separate histories through restart, with zero unintended changes after either failure case.
- **SC-006**: A live evaluation report covers all seven source examples and identifies every disagreement with the expected facts or uncertainty.

## Assumptions

- For development, tests and demos, require name, phone, city and product plus evidence of at least 20 pieces. Accept acknowledgment alone, offer sales below the minimum and allow two clarification attempts per ambiguous required field. Confirm all five rules with the customer before a live pilot.
- An estimate alone does not guarantee a lower bound. A yes applies only to the preceding question.
- The linked handoff preserves the delivery constraints, development setup, persistence checks and evaluation cases. Live evaluation depends on access to the extraction provider.
- Scope ends at recording sales readiness or a request. Product retrieval, CRM writes, live transfers and WhatsApp belong to later features.
