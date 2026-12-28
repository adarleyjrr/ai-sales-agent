---
description: "Implementation tasks for the Pydantic AI intake migration"
---

# Tasks for the Pydantic AI intake migration

**Inputs** — [Plan](plan.md), [specification](spec.md), [research](research.md), [data model](data-model.md), [intake contract](contracts/intake.md), [comparison contract](contracts/comparison.md) and [quickstart](quickstart.md).

**Execution** — Complete consistency analysis and review before implementation. Paths start at the repository root. Story labels follow the specification. Run tasks in order except for the parallel groups marked `[P]` below. Use synthetic inputs. Write and run focused tests first, verify the intended failure for new behavior, then rerun after implementation. Existing compatibility checks should stay green. Run `make format` and `make check` after Python changes. Routine tests run offline without credentials.

**Field references** — The [existing records](data-model.md#existing-application-records) use the [001 canonical names](../001-conversational-intake/data-model.md#canonical-fields) and current Python types. The [local evaluation records](data-model.md#local-evaluation-records) describe fields in prose. Tasks use PascalCase record names and snake_case field names for those descriptions, with the checks JSON keys from the [comparison contract](contracts/comparison.md#evidence-for-owner-review). These references identify logical fields without prescribing a new storage schema.

## Phase 1 — Setup

- [ ] T001 Confirm `feat/pydantic-migration`, run `make setup` with Python 3.12 and `make check` against the existing `requirements/locked.txt`. Verify `.gitignore` excludes private configuration and local evidence. Record any pre-existing failures separately.
- [ ] T002 [P] Verify the ordered 25 unique IDs and byte digest of `evals/cases.json` against `specs/002-migrate-pydantic-ai/contracts/comparison.md`. Identify the existing context builder and scorer in `evals/runner.py` and scheduler in `evals/requests.py` to preserve across revisions.
- [ ] T003 [P] Apply the exact [research pins](research.md#dependency-feasibility) for Pydantic AI Slim with Google and OpenTelemetry API in `requirements/runtime.txt`, and Hypothesis, Pydantic Evals and OpenTelemetry SDK in `requirements/dev.txt`. Retain existing direct pins, regenerate `requirements/locked.txt` using `README.md`, inspect the diff and rerun `make setup`. Keep direct SDK generation as the only path.

## Phase 2 — Foundation and direct baseline

**Goal** — Preserve reproducible evidence before replacing the extractor (FR-004–006, SC-003/004). The same collection code must work at both revisions.

### Capture and resume tests

- [ ] T004 [P] Update `tests/test_evaluation.py` to separate terminal discrepancies and invalid extractions, including stale evidence, from missing operational results. Exercise both error directions, substitutions, unavailable usage and a complete imperfect run. Preserve the existing scorer assertions.
- [ ] T005 [P] Add capture contract tests in `tests/test_comparison.py` using temporary synthetic runs. Cover unsafe names, exclusive creation, competing writers, interrupted writes, duplicate or foreign IDs, inconsistent evidence and resuming only case 25 after quota. Reject changed provenance before any send and quarantine a changed returned model version without altering completed results.
- [ ] T006 [P] Exercise the direct SDK through simulated HTTP in `tests/test_eval_requests.py`. Count sends per scheduled attempt, verify pacing, jitter, recovered errors, exhausted retries, daily stop and no invalid-output retry. Assert separate call and elapsed times, resolved model version, nullable usage and safe error codes. Scan serialized evidence and logs for injected secrets, message text and raw responses before live use.
- [ ] T007 [P] In `tests/test_gemini.py`, capture the direct request contract for all 25 contexts with simulated transport. Assert the path, serialized body, instructions, native schema, options and single send. Preserve a reproducible comparison using safe fingerprints without saving request content.

### Evidence collection

- [ ] T008 Implement immutable `manifest.json` creation and provenance validation in `evals/evidence.py` per [data-model.md](data-model.md#local-evaluation-records) for `RunManifest.format_version`, `RunManifest.run_id`, `RunManifest.adapter`, `RunManifest.git_sha`, `RunManifest.lock_digest`, `RunManifest.requested_model_version`, `RunManifest.api`, `RunManifest.suite_digest`, `RunManifest.ordered_ids`, `RunManifest.prompt_version`, `RunManifest.prompt_digest`, `RunManifest.context_encoder_digest`, `RunManifest.schema_digest`, `RunManifest.model_options`, `RunManifest.scorer_version`, `RunManifest.limits`, `RunManifest.pacing` and `RunManifest.retry_settings`. Derive identity from the checkout and effective configuration. Refuse ambiguous provenance.
- [ ] T009 Add single-writer, atomic `results.json` checkpoints and recovery in `evals/evidence.py` per [data-model.md](data-model.md#local-evaluation-records) for `Attempt.case_id`, `Attempt.sequence`, `Attempt.session`, `Attempt.elapsed_ms`, `Attempt.call_ms`, `Attempt.reason`, `Attempt.returned_model_version`, `Attempt.prompt_tokens` and `Attempt.candidate_tokens`. Validate ordered history, compare resume conditions and isolate version drift before merging.
- [ ] T010 Instrument the direct evaluation client in `evals/test_live_extraction.py` and `src/ai_sales_agent/adapters/gemini.py` to feed T009 on every attempt, including recovered failures. Guard against extra HTTP sends. Keep the direct generation request, synchronous port, service behavior and `evals/requests.py` scheduling unchanged.
- [ ] T011 Implement terminal scoring in `evals/runner.py` and checkpoint outcomes in `evals/evidence.py` per [data-model.md](data-model.md#local-evaluation-records) for `CaseOutcome.case_id`, `CaseOutcome.status`, `CaseOutcome.mismatch`, `CaseOutcome.unsupported`, `CaseOutcome.invalid_output`, `CaseOutcome.elapsed_ms`, `CaseOutcome.attempt_numbers` and `CaseOutcome.resumed`. Keep context, `compare` and `validate_result` authoritative. Derive totals from the canonical IDs and retain every terminal failure.
- [ ] T012 Replace latest-file selection in `evals/test_live_extraction.py` with the [capture and resume interface](contracts/comparison.md#capture-and-resume). Generate and print a fresh ID when omitted, validate named runs before calls, skip terminal IDs and retain safe checkpoints on interruption or nonzero exit. Rerun T004–T007 and verify imperfect and incomplete runs fail the live test.

### Baseline checkpoint

- [ ] T013 Run `make format` and `make check` with the direct path in `src/ai_sales_agent/adapters/gemini.py`. Present the evidence-capture changes unstaged for review. Before live collection verify a clean, reviewed commit with `git status --short` and record `git rev-parse HEAD` per `specs/002-migrate-pydantic-ai/quickstart.md`.
- [ ] T014 Run `EVAL_RUN_ID=direct-002 make eval` separately. Inspect `.evals/direct-002/manifest.json` and `.evals/direct-002/results.json` for revision, conditions, model versions and all 25 distinct terminal outcomes. Resume missing IDs only with `EVAL_RUN_ID=direct-002 EVAL_RESUME=1 make eval` under matching conditions. Preserve discrepancies and report any unresolved gap.

**Checkpoint** — A complete baseline may contain failures. If it remains incomplete, stop before replacement and report the missing IDs and cause. Keep the original evidence. Historical results cannot fill a gap.

## Phase 3 — US1 · Correct and approve an order (P1, MVP)

**Goal** — Replace generation behind the existing extractor while preserving saved reviews, evidence and the synchronous caller contract (FR-001–003, SC-001/002).

**Independent test** — Reload a saved 40-piece review. A correction to 60 with approval presents a fresh Portuguese summary, retains unrelated facts and creates no request. A later approval confirms once. Replaying its ID returns the original result without another call or write.

### Contract and acceptance tests

- [ ] T015 [P] [US1] Adapt `tests/test_gemini.py` to HTTPX2 simulation through the real Pydantic AI stack. Compare T007 across all cases, allowing the documented equivalent explicit TEXT default. Exercise blocked prompts and ratings, multiple candidates, truncation, thoughts, mixed parts, signatures, continuation, function history, nested duplicate keys, malformed or coerced output, absent classification, mapper disagreement and absent usage.
- [ ] T016 [P] [US1] In `tests/test_turns.py`, use controlled clocks and failed turns to check operation time consumed by locking, history and storage, smaller extraction budgets, rollback, ID reuse and late worker isolation. Verify expiry takes precedence over invalid output.
- [ ] T017 [P] [US1] In `tests/test_migration.py`, exercise FastAPI startup with simulated storage and Gemini HTTP. Test the US1 sequence plus loss of eligibility, uncertain quantity and silent history after confirmation. Check the five public keys, authentication, scope, input validation, sanitized 401/403/422/502/503 responses and no sensitive logs.
- [ ] T018 [P] [US1] Replace direct SDK mocks in `tests/test_eval_requests.py` with simulated HTTP responses. Verify the live factory selects the replacement, keeps T006 timing and failure accounting and never multiplies calls inside an evaluation attempt.
- [ ] T019 [US1] Add service-limit tests in `tests/test_gemini.py` for queueing, serialization, a stalled transport, expiry during validation, sub-millisecond time left and retry near expiry. Count actual sends, inspect decreasing positive timeouts, check capped backoff and cancellation, and exercise wrapped transient and permanent errors.

### Saved-state checks

- [ ] T020 [US1] Implement shared assertions for version 1 snapshots in `tests/test_migration.py` using the [record invariants in data-model.md](data-model.md#existing-application-records) and [001 data-model.md](../001-conversational-intake/data-model.md#canonical-fields) for `Conversation.id`, `Conversation.owner_key`, `Conversation.last_turn_no`, `Conversation.lead`, `Conversation.revision`, `Conversation.status`, `Conversation.policy_snapshot`, `Conversation.pending_question`, `Conversation.interrupted_question`, `Conversation.unresolved_fields`, `Conversation.failed_attempts`, `Conversation.saved_questions` and `Conversation.automation_mode`. Include `Conversation.asked_use` per [data-model.md](data-model.md#existing-application-records) and the version 1 model in `src/ai_sales_agent/models.py`.
- [ ] T021 [US1] Build the saved review fixture in `tests/test_migration.py` per [001 data-model.md](../001-conversational-intake/data-model.md#canonical-fields) for `Lead.name`, `Lead.email`, `Lead.phone`, `Lead.city`, `Lead.business_type`, `Lead.product`, `Lead.intended_use`, `Lead.deadline`, `Lead.delivery_destination` and `Fact.message_ids`. Check `Fact.value` and `Fact.classification` per [data-model.md](data-model.md#existing-application-records) and `src/ai_sales_agent/models.py` before and after the correction.
- [ ] T022 [US1] Implement eligibility assertions in `tests/test_migration.py` per [001 data-model.md](../001-conversational-intake/data-model.md#canonical-fields) for `Lead.quantity`, `Quantity.exact_count`, `Quantity.estimate`, `Quantity.minimum_answer`, `Quantity.threshold`, `Quantity.evidence`, `QualificationPolicy.required_fields`, `QualificationPolicy.minimum_quantity`, `QualificationPolicy.require_exact_quantity`, `QualificationPolicy.below_minimum_action` and `QualificationPolicy.max_clarification_attempts`. Reuse the existing policy and check correction evidence against the originating message.
- [ ] T023 [US1] Implement before-and-after review assertions in `tests/test_migration.py` per [001 data-model.md](../001-conversational-intake/data-model.md#canonical-fields) for `Lead.pending_review`, `Lead.confirmed_review`, `PendingReview.summary_text`, `PendingReview.lead_revision`, `PendingReview.policy_version`, `PendingReview.presenting_turn`, `ConfirmedReview.snapshot` and `ConfirmedReview.approving_message_id`. Check the revised summary and the separately approved snapshot.
- [ ] T024 [US1] Implement replay and history comparisons in `tests/test_migration.py` per [001 data-model.md](../001-conversational-intake/data-model.md#canonical-fields) for `Turn.conversation_id`, `Turn.message_id`, `Turn.turn_no`, `Turn.response`, `Turn.reply`, `Turn.policy_version`, `Turn.effective_action`, `Message.conversation_id`, `Message.turn_no`, `Message.position` and `Message.text`. Compare original delivery with replay after a later silent turn.

### Replacement and integration

- [ ] T025 [US1] Replace direct generation in `src/ai_sales_agent/adapters/gemini.py` with one non-streaming `model_request` using `GoogleModel`, `GoogleProvider(client=...)` and native `OutputObjectDefinition(json_schema=schema())`. Retain `intake-10`, v1beta and the existing encoding per [data-model.md](data-model.md#transient-model-exchange) for `Context.text`, `Context.facts`, `Context.unresolved`, `Context.prompt`, `Context.threshold` and `Context.recent`. Exclude identifiers, extra instructions, tools, repair, memory and fallbacks.
- [ ] T026 [US1] Implement request-scoped HTTPX2 send and response hooks in `src/ai_sales_agent/adapters/gemini.py`. Enforce the [full envelope checks](contracts/intake.md#extractor) before SDK continuation or normalization. Match mapped text to the validated parts, discard raw material and feed the existing evidence observer with safe version and usage metadata.
- [ ] T027 [US1] Preserve strict parsing and the synchronous return in `src/ai_sales_agent/adapters/gemini.py` per [data-model.md](data-model.md#transient-model-exchange) for `Extraction.changes`, `Extraction.answer`, `Extraction.intent`, `Extraction.questions`, `Change.field`, `Change.op`, `Change.value`, `Change.evidence`, `Change.classification`, `Completion.raw`, `Completion.input_tokens` and `Completion.output_tokens`. Keep whole-result validation in `src/ai_sales_agent/models.py` for every extractor. Leave source assignment and all business decisions in Python.
- [ ] T028 [US1] Enforce the [deadline and failure contract](contracts/intake.md#budgets-and-failure-mapping) in `src/ai_sales_agent/adapters/gemini.py`. Share one monotonic budget across preparation, bounded pool, waits, sends and validation. Bound the caller independently, isolate and close each worker loop and client, disable hidden retries, configure both timeouts and recheck before sending and returning. Preserve service retry policy, safe error mapping and log suppression.
- [ ] T029 [US1] Integrate the replacement through the existing `Gemini.live` call sites in `src/ai_sales_agent/api.py` and `evals/test_live_extraction.py` without changing the API. Verify sole-adapter startup, updated provenance and no direct generation path. Rerun T015–T024 plus `tests/test_extraction.py`, `tests/test_review.py`, `tests/test_quantity.py` and `tests/test_api.py` with `.venv/bin/python -m pytest -q`.

**Checkpoint** — Validate US1 independently. Keep Pydantic AI as the sole adapter on the migration branch from this point, including when a check fails.

## Phase 4 — US2 · Reach a salesperson once (P1)

**Goal** — Verify the existing application gives a human request priority, commits one updated request and respects takeover under failures and replays (FR-001–003, SC-001/002).

**Independent test** — Complete the last detail while requesting help, then repeat from a separate saved review with a correction to 60 and a human request. Each conversation gets one updated request, `sales_requested` and a null reply. Verify identical replay, silence for new messages and authorized resume.

### Contract and sequence tests

- [ ] T030 [P] [US2] Add both US2 mixed turns to `tests/test_migration.py` through the real adapter with simulated HTTP. Check saved questions, request contents, no approval or review prompt, identical replay after later state changes, silent takeover history, denied resume and one effective authorized resume despite duplicate events.
- [ ] T031 [P] [US2] In `tests/test_turns.py`, interleave owners and attempt a foreign replay. Combine supported 60 with phone evidence available only to another owner, then try conflicting operations and invalid question spans. Assert whole-result rejection, unchanged records, no leakage or request, and safe same-ID retry after validation, provider or storage failure.

### Compatibility checks

- [ ] T032 [US2] Implement a Hypothesis state machine in `tests/test_migration.py` using `tests/fakes.py` for controlled outputs and transactional snapshots. Generate corrections, approvals, requests, failed writes, repeated IDs, owner changes, takeover and resume. Compare independent expected state, calls, history, requests and audit counts after every step against [data-model.md](data-model.md#transition-priority).
- [ ] T033 [US2] Implement request and operator assertions in `tests/test_migration.py` per [001 data-model.md](../001-conversational-intake/data-model.md#canonical-fields) for `SavedQuestion.message_id`, `SavedQuestion.span`, `SalesRequest.conversation_id`, `SalesRequest.message_id`, `SalesRequest.reason`, `SalesRequest.flagged_fields`, `SalesRequest.partial_summary`, `SalesRequest.saved_questions`, `SalesRequest.resolution_state`, `OperatorEvent.conversation_id`, `OperatorEvent.event_id`, `OperatorEvent.operator_reference`, `OperatorEvent.action`, `OperatorEvent.time` and `OperatorEvent.effective_turn_boundary`. Run the US2 scenarios and state machine with `tests/test_escalation.py`, `tests/test_forwarder.py`, `tests/test_sales_offer.py` and `tests/test_operator.py`.

**Checkpoint** — Verify the two deterministic scenarios and generated sequences independently of live model quality. Preserve the existing policy, operator command, storage and record version.

## Phase 5 — US3 · Review the migration results (P2)

**Goal** — Give the owner an offline comparison, per-check evidence and reproducible diagnostics (FR-004–008, SC-003/004).

**Independent test** — Compare a complete synthetic pair. Remove one baseline outcome from a copy and expect 24/25 versus 25/25 and **Incomplete** without an added failure or regression. In separate copies change a comparable pass to a discrepancy and then to invalid extraction. Each produces one explained regression. Verify the originals remain byte-identical.

### Reporting tests

- [ ] T034 [P] [US3] Test the [comparison contract](contracts/comparison.md#compare) in `tests/test_comparison.py` with the independent copies above. Cover every pair status, unknown and changed versions, equivalent settings, simultaneous gaps, incomparable pairs and known regressions, both error directions, absent usage versus zero, matched denominators, and omitted, empty, stale, blocked or failed checks.
- [ ] T035 [P] [US3] In `tests/test_evaluation.py`, exercise synthetic trace parentage, retries, validation failures and offline Pydantic Evals replay. Inject sensitive sentinels in inputs, credentials, provider bodies and exceptions. Check spans, events, logs and serialized artifacts. Require deterministic reasons and distinct missing cases without network access.
- [ ] T036 [US3] Add adversarial report CLI tests in `tests/test_comparison.py` for unsafe run IDs, reversed adapters, malformed records, conflicting provenance, forged totals, arbitrary labels, paths and exception text. Assert sanitized stdout and stderr, no raw data in Markdown and no source mutations.

### Reporting and diagnostics

- [ ] T037 [US3] Implement read-only validation and the ordered full-suite join in `evals/report.py` per [data-model.md](data-model.md#local-evaluation-records) for `ComparisonRow.case_id`, `ComparisonRow.expectation`, `ComparisonRow.baseline`, `ComparisonRow.replacement`, `ComparisonRow.status`, `ComparisonRow.difference_reasons` and `ComparisonRow.measurements`. Compare effective conditions and resolved model versions separately from adapter identity, revision, lock and documented transport differences.
- [ ] T038 [US3] Implement pair precedence and aggregate counting in `evals/report.py` per the [comparison table](contracts/comparison.md#compare). Identify missed, extra, forbidden and substituted claims, affected expectations, terminal invalid responses and operational events including recovered attempts. Reconcile each side independently. Show known regressions even with gaps and gate the suite-wide verdict on all 25 comparable pairs.
- [ ] T039 [US3] Validate optional checks in `evals/report.py` per [data-model.md](data-model.md#local-evaluation-records) and [checks JSON](contracts/comparison.md#evidence-for-owner-review) for `CheckEvidence.replacement_sha`, `CheckEvidence.checks`, `Check.name`, `Check.status`, `Check.count`, `Check.reason` and `Check.evidence`. Bind unique entries to the replacement revision, distinguish missing evidence from failed checks and derive live targets only from run records.
- [ ] T040 [US3] Implement the offline `python -m evals.report` CLI in `evals/report.py`. Render allowlisted Markdown rows, expectations, observed outcomes, resumed IDs, blockers, separate check and target summaries, and timing and usage deltas with matched denominators. Distinguish per-attempt calls from elapsed time with waits. Leave acceptance to the owner.
- [ ] T041 [US3] Add local OpenTelemetry case, attempt and validation spans to `evals/runner.py` and `evals/test_live_extraction.py`. Use the in-memory exporter and save only the [trace projection](contracts/comparison.md#evidence-for-owner-review) in the active replacement run's `trace.json`. Disable content, exception, status-description and remote capture. Preserve scoring and request conditions.
- [ ] T042 [US3] Replay sanitized outcomes for the 25 named cases offline with Pydantic Evals in `evals/report.py`. Use the existing scorer's reasons, compare how easily each presentation reveals the ID, expectation, cause and gap, and label modified copies simulated. Exclude simulated scores and timings from live results. Rerun T034–T036 and the capture tests.

**Checkpoint** — Demonstrate the independent report test without credentials. A passing offline simulation supplies no live score.

## Phase 6 — Polish and cross-cutting verification

- [ ] T043 Update `README.md` to replace the old latest-file instructions with run selection, safe resume, matching private settings, locked setup at each recorded SHA, fresh IDs for new live runs and offline reproduction of the original report. Explain the explicit TEXT default, transport and client lifetime differences, their comparability impact and how to interpret the two targets.
- [ ] T044 Run `make format` and `make check`. Present changes unstaged for review. At the clean reviewed replacement SHA, rerun `make setup`, the three focused pytest groups in `specs/002-migrate-pydantic-ai/quickstart.md` and `make check`. Verify the sole adapter and record actual counts, failures, skips and simulated dependencies in `.evals/checks.json`. Empty suites provide no passing evidence.
- [ ] T045 Follow `docs/homeserver.md` for `make integration` using only the separate `intake_test` database. Record real PostgreSQL results and scripted extraction separately in `.evals/checks.json`, or record why blocked or skipped. No storage change or migration is planned.
- [ ] T046 Collect `EVAL_RUN_ID=pydantic-002 make eval` at the recorded SHA under T014 conditions. Inspect `.evals/pydantic-002/manifest.json` and `.evals/pydantic-002/results.json`. Resume only gaps with `EVAL_RUN_ID=pydantic-002 EVAL_RESUME=1 make eval` when conditions match. Keep completed failures, document differences and continue reporting even on nonzero exit.
- [ ] T047 Run the no-checks report from `specs/002-migrate-pydantic-ai/quickstart.md` and verify missing checks. Inspect `.evals/pydantic-002/trace.json`, logs, error paths, reports and measurement coverage for prohibited content and missing data. Record the Pydantic Evals recommendation with examples, evidence references and actual review outcomes in `.evals/review.md` and reference the evidence from `.evals/checks.json`.
- [ ] T048 Run the quickstart report with `--checks .evals/checks.json` into `.evals/comparison.md`. Reproduce it offline and verify both SHAs, 25 ordered rows, reconciled counts, gaps, regressions and separate target verdicts. Map evidence to each acceptance scenario and SC-001–004, identify blockers and leave the migration open for owner review. Keep all run artifacts ignored.

## Dependencies and execution order

```text
Setup → capture and resume → reviewed direct SHA → complete live baseline
  → US1 replacement and corrected review → US2 takeover and replay
  → US3 offline comparison → reviewed replacement SHA
  → acceptance and live replacement run → owner report
```

US1 supplies the sole adapter used by US2. US2 exercises the existing workflow with its own fixtures. US3 can test reporting from synthetic records once Phase 2 defines the format. Its final report needs evidence from both P1 stories. Serialize edits to shared test modules and keep the live runs sequential.

### Parallel examples

| Stage | Independent work once prerequisites pass |
| --- | --- |
| Setup and foundation | T002 and T003 after T001. T004–T007 after setup. |
| US1 | T015 transport, T016 operation limits, T017 saved review and T018 scheduler tests after T014. Finish T015 before T019. |
| US2 | T030 mixed requests and T031 owner isolation after T029. |
| US3 | T034 comparison fixtures and T035 trace and Evals tests after the P1 checks. Finish T034 before T036. |

## Implementation strategy

1. Preserve the direct baseline before changing generation. Use the reviewed revision checkpoints for reproducibility. Leave changes unstaged at reviews and wait for explicit direction to continue.
2. Demonstrate US1 as the smallest independently testable migration increment. Add US2 and rerun the P1 checks before collecting replacement evidence.
3. Validate US3 with copies before using the saved runs. Report any failed or missing check with Pydantic AI still the only adapter on this branch. Leave `main` unchanged. Acceptance, closeout and deployment are separate decisions.
