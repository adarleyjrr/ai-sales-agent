# Feature Specification: Preserve conversational intake during migration

**Feature Branch**: `feat/pydantic-migration`

**Created**: 2026-12-26

**Status**: Draft

**Input**: f06 · [Pydantic AI for conversational intake](handoff.md) · [Source revision](source.json)

## Clarifications

### Session 2026-12-28

- Q: What counts as the same model for this migration check? → A: Match the requested Gemini model ID. If the provider reports a different version or omits it, flag that for the reviewer and continue under the other matching conditions.
- Q: What evidence should survive an interruption? → A: Save each terminal attempt and outcome together. Keep complete validated synthetic extractions locally so the reviewer can distinguish different answers that received the same score.
- Q: The replacement passed 24 of 25 live cases with zero regressions. Is the missed 25/25 target acceptable? → A: Yes. The release owner accepts this exception because `reject-summary` fails the same way on the direct baseline. Keep reporting the target as missed. Do not change the prompt or rerun the case here. Fix it in a separate feature.

### Session 2026-12-27

- Q: If a migration check fails or lacks evidence, which adapter should remain on the migration branch? → A: Keep Pydantic AI as the sole adapter there, report the blocker and leave the main branch unchanged.
- Q: If a rate limit stops a live run after 24 of 25 cases, how should the missing result be collected? → A: Resume only missing cases under matching evaluation conditions. Preserve completed results and identify resumed cases.
- Q: How should an invalid structured response after all permitted retries be scored? → A: Count it as a completed failure and a regression if the comparable baseline passed.
- Q: What rollback documentation should this migration deliver? → A: None. The migration remains isolated on a separate branch.

## User Scenarios & Testing

### User Story 1 - Correct and approve an order (Priority: P1)

A customer can continue a saved conversation in Brazilian Portuguese, change an order and approve the revised summary.

**Why this priority**: Customers need to see the corrected summary before they approve it.

**Independent Test**: Resume a conversation awaiting approval of 40 pieces. Correct the quantity to 60, review the updated summary and approve it in a separate message.

**Acceptance Scenarios**

1. **Given** the assistant has asked the customer to approve a summary for 40 pieces, **when** the customer replies “Na verdade são 60, pode confirmar”, **then** keep the other details, show the revised summary for 60 pieces and ask for approval again. The correction invalidates the original summary. “Pode confirmar” in that same message does not approve the revised summary or request a salesperson.
2. **Given** the revised summary, **when** the customer explicitly approves it, **then** confirm it once. If the caller resends the approval with the same message ID in that conversation (a replay), return the original response without processing the approval again.

### User Story 2 - Reach a salesperson once (Priority: P1)

A customer can ask for a salesperson at any point during intake. An explicit request for a person takes priority over summary approval.

**Why this priority**: Duplicate requests and automated interruptions disrupt sales conversations.

**Independent Test**: Send the final detail and a request for help together, retry with the same message ID, then send a new message after takeover.

**Acceptance Scenarios**

1. **Given** one missing detail, **when** the customer supplies it and requests a person in the same turn, **then** save the detail, include it in the single sales request, acknowledge the request and stop intake without asking for summary approval. A retry with the same message ID returns the original response without creating another request.
2. **Given** the assistant has asked the customer to approve a summary for 40 pieces, **when** the customer replies “Na verdade são 60, quero falar com um vendedor”, **then** save 60 pieces, include the correction in one sales request and acknowledge the request. Stop intake without asking for approval or marking the order confirmed.
3. **Given** human takeover, **when** another message arrives, **then** suppress automated replies until an authorized operator resumes them.

### User Story 3 - Review the migration results (Priority: P2)

The release owner can see what passed, what failed and which evidence is missing before deciding whether to accept the migration.

**Why this priority**: A perfect score for the replacement alone cannot establish whether the comparison is complete.

**Independent Test**: Start with a complete report. Use a separate offline copy for each missing, inconsistent or regressed result below. Preserve the originals.

**Acceptance Scenarios**

1. **Given** saved direct Gemini SDK results and a completed Pydantic AI run, **when** the owner reviews the report, **then** a table shows both outcomes side by side for each of the 25 cases. A summary shows the status of each migration check and leaves acceptance to the owner.
2. **Given** 25 Pydantic AI passes, **when** one baseline case lacks both its terminal attempt and its outcome, **then** identify the missing case, show 24 of 25 baseline results and retain all 25 replacement passes. Mark the affected comparison and the overall comparison **Incomplete**. The omission counts as neither a failed evaluation nor a regression.
3. **Given** a comparable baseline pass, **when** the replacement fails the same case, **then** flag the regression and show which expectation failed. Report any missing or failed intake and offline checks separately.
4. **Given** a terminal attempt without its outcome or an outcome without its terminal attempt, **when** the owner reviews either copy, **then** identify the case and reject the evidence as **inconsistent**. A partial record cannot count as a missing case eligible for resumption.
5. **Given** both terminal records for a case, **when** the saved extraction disagrees with its recorded score under the original scoring rules, **then** identify the case and reject the inconsistent evidence before counting results.
6. **Given** structurally consistent records, **when** required provenance is missing or the original suite or scorer is unavailable, **then** explain the gap and mark the affected rows and overall comparison **Incomplete**. Retain verified results from the other run. Never substitute a scorer or rerun a saved case.

### Edge Cases

- **Customer isolation and partial updates** — In an offline test, the model proposes a quantity of 60 supported by the current customer's message and a phone number citing another customer's message. Reject the entire response, leave both saved fields unchanged and reveal no other customer's data.
- A rate limit after 24 passes leaves the run incomplete. Report it separately from a wrong interpretation. If conditions match, run only the missing case and retain the original 24 passes. If conditions differ, keep the original run incomplete and report the difference.
- If saving the last attempt is interrupted, recovery shows either the previous state or the attempt and its outcome together. Never rerun a saved failure.
- A retry near the overall deadline must respect the remaining time. Exhausting either limit ends the attempt without applying unvalidated changes.
- Label unavailable measurements explicitly. Never count missing usage as zero.

## Requirements

### Functional Requirements

- **FR-001** Preserve the [existing intake contract](../001-conversational-intake/spec.md), including caller-visible inputs and results, saved history, evidence, qualification, approval, access boundaries, takeover and replay behavior.
- **FR-002** Limit the replacement to interpreting language and returning structured facts and requests through the existing extraction boundary. The application retains control of permissions, business decisions, state changes and storage.
- **FR-003** Exercise combinations of turns and actions offline with controlled results. Reject malformed data, conflicting operations and unsupported references as a whole. Verify per-call time, total time and retry limits under failures.
- **FR-004** Before replacing the direct Gemini SDK adapter on the migration branch, run the existing 25 synthetic cases live and save the baseline by case ID with the commit SHA, requested model ID and evaluation settings. After migration, rerun the same cases with Pydantic AI on that branch. Match the requested Gemini model ID, context, instructions, output contract, deadlines, retry limits and scoring. Record unavoidable differences and their effect on comparability. Save each terminal attempt and its outcome atomically. Resume only missing IDs under the same adapter revision and evaluation conditions. On explicit resume, allow one initial call per missing case and up to four retries for transient failures. Retain prior attempts. Preserve completed outcomes, including failures, and identify resumed cases in the report.
- **FR-005** Compare each run against the same expected outcomes. Show case ID, expectation, both observed outcomes and comparison status in a table. Flag changed or unavailable provider-reported model versions for reference only. These flags never block resumption or affect comparability, scores or regression counts. Identify incorrect acceptance and rejection. An invalid structured response after all permitted retries counts as a completed failure and is ineligible for resumption. Flag a regression whenever a comparable baseline pass becomes a replacement failure, including this case. Reject contradictory records first. Classify missing required evidence or unavailable original scoring inputs as **Incomplete**. Exclude unverified results from pass, failure and regression counts. A material difference in run conditions makes all otherwise complete pairs **Incomparable** and prevents regression claims. Under matching conditions, report known regressions even when another case is missing. Distinguish discrepancies, rate limits, outages, timeouts and incomplete runs.
- **FR-006** Keep each complete validated extraction from the synthetic suite in local run evidence for offline review, including valid outputs that fail expectations. Record a validation failure without retaining the invalid payload. Show a synthetic trace covering model calls and validation. Compare latency where available. Compare prompt and candidate tokens separately using only terminal attempts with that counter available on both sides. Report retries separately. Sum elapsed time for checkpointed attempts across sessions. Include completed pacing and retry waits with the following attempt. Exclude downtime and any time lost before the next checkpoint, including interrupted waits. Report value mismatches by field name and label, without printing expected or observed field values. Keep raw provider responses and credentials out of all evidence. Exclude messages, quotes and full extractions from logs, traces and reports, including error details.
- **FR-007** Document how to reproduce both runs from the recorded baseline and migration versions. Assess whether Pydantic Evals makes failures easier to identify on the same cases. Keep the existing suite authoritative.
- **FR-008** Run the intake acceptance and offline checks with Pydantic AI as the sole intake adapter on the migration branch. Summarize each migration check as passed, failed or missing evidence, with the reason for each gap. Report whether the targets of 25/25 live passes and zero regressions against a complete, comparable baseline were met. If any check fails or lacks evidence after replacement, report the blocker and keep Pydantic AI as the sole intake adapter on the migration branch. The release owner decides acceptance after review.

### Key Entities

- **Conversation** holds one customer's message history, supported order facts, pending or approved summary and sales request status.
- **Comparison record** pairs each synthetic case with results from both runs, comparison conditions, failure categories and available measurements.

## Success Criteria

### Measurable Outcomes

- **SC-001** All existing intake acceptance checks pass on the migration branch with only the replacement available, including continuation of saved conversations and separate approval of corrections.
- **SC-002** Controlled sequences produce zero partial changes from rejected results, unauthorized disclosures, duplicate requests, automated replies during takeover or exceeded time and retry limits.
- **SC-003** The report accounts for all 25 case IDs, gives separate totals for each run and identifies every failure and evidence gap. It distinguishes missing results from inconsistent records. A missing baseline result prevents a claim of zero regressions across the full suite.
- **SC-004** A reviewer can reproduce the comparison, locate case failures and evaluate the reporting recommendation. The sample trace and reports contain zero prohibited disclosures.

## Assumptions

- The migration stays on a separate branch. The main branch keeps the direct Gemini SDK as its default throughout verification. The saved baseline allows comparison without switching branches or keeping both adapters available at runtime. Merge decisions, rollback decisions and rollback documentation are outside this feature.
- The live comparison checks migration compatibility at the same requested model ID. The provider may serve different versions behind that ID.
- Timing and usage inform the decision. No numerical improvement target was specified.
- Product search, new sales integrations, expanded handoff workflows and WhatsApp remain separate features.
