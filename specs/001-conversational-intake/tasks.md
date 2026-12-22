---
description: "Implementation tasks for conversational intake"
---

# Tasks: Conversational intake

**Inputs** — [Plan](plan.md), [specification](spec.md), [frozen brief](handoff.md), [research](research.md), [data model](data-model.md), [messages](contracts/messages.md), [extraction](contracts/extraction.md) and [validation guide](quickstart.md).

**Execution** — [P] marks work that can run in parallel within the groups listed below. Review this checklist and complete consistency analysis before implementation. Paths start at the repository root. Within each phase, write the specified acceptance tests first and verify that missing behavior causes the failures. Run `make format` and `make check` after Python changes. Keep all inputs synthetic. Field citations use the exact [canonical fields](data-model.md#canonical-fields) and their associated rules.

## Phase 1 — Setup

- [X] T001 Run the existing `make setup` with Python 3.12 and check the baseline in `tests/test_environment.py`. Pin FastAPI, Uvicorn, Pydantic v2, a compatible official google-genai release (3.8.0 or newer) and psycopg[binary] 3 in `requirements/runtime.txt` and HTTPX alongside the existing tools in `requirements/dev.txt`.
- [X] T002 Compile both inputs with uv pip compile for universal Python 3.12 resolution into `requirements/locked.txt`. Update `Makefile` to create .venv with uv, check lock freshness, sync it and use uv run --no-project for all tools. Preserve the four targets and rerun `make setup`.
- [X] T003 [P] Include integration/ in formatting, lint and type checks in `Makefile` and `pyproject.toml`. Create `integration/__init__.py` and verify routine pytest collects only tests/ with sockets disabled and no service configuration.
- [X] T004 [P] Document setup, lock regeneration, separate validation commands and private environment variables and [runtime limit defaults](plan.md#runtime-limits) in `README.md`. Verify `.gitignore` protects local .env files. Load GEMINI_API_KEY from the existing private environment only for live use and require an explicit GEMINI_MODEL.

## Phase 2 — Foundation for all stories

- [X] T005 [P] Specify strict extraction and evidence validation cases in `tests/test_extraction.py` from contracts/extraction.md, including unknown keys, duplicate operations, invalid types, invented spans, contradictory changes, unsupported inference and injected decisions. Accept a clear correction to prior evidence and a single ambiguous change for alternatives. Reject exact 15 plus yes to 20 in one extraction and verify no writes in T017.
- [X] T006 [P] Specify configuration validation, defaults, optional field derivation, action/template support and stable policy versioning in `tests/test_policy.py` against the handoff settings.
- [X] T007 Implement versioned Pydantic fact and provenance types in `src/ai_sales_agent/models.py` per data-model.md § Canonical fields for Lead.name, Lead.email, Lead.phone, Lead.city, Lead.business_type, Lead.product, Lead.intended_use, Lead.deadline, Lead.delivery_destination, Lead.quantity, Fact.message_ids, Quantity.exact_count, Quantity.estimate, Quantity.minimum_answer, Quantity.threshold and Quantity.evidence.
- [X] T008 [P] Define strict provider-neutral context, change, answer, minimum, intent and question types in `src/ai_sales_agent/models.py`. Validate the complete result against current text and prompt before mutation, including data-model.md § Canonical fields for SavedQuestion.message_id and SavedQuestion.span.
- [X] T009 [P] Implement the single configuration model and validated action registry in `src/ai_sales_agent/policy.py` per data-model.md § Canonical fields for QualificationPolicy.required_fields, QualificationPolicy.minimum_quantity, QualificationPolicy.require_exact_quantity, QualificationPolicy.below_minimum_action and QualificationPolicy.max_clarification_attempts.
- [X] T010 Model versioned state and transitions in `src/ai_sales_agent/models.py` per data-model.md § Canonical fields for Conversation.id, Conversation.owner_key, Conversation.last_turn_no, Conversation.lead, Conversation.status, Conversation.pending_question, Conversation.interrupted_question, Conversation.unresolved_fields, Conversation.failed_attempts, Conversation.saved_questions, Conversation.automation_mode, Conversation.policy_snapshot and Conversation.revision. Define the public result separately per contracts/messages.md.
- [X] T011 Define immutable turn and message types in `src/ai_sales_agent/models.py` per data-model.md § Canonical fields for Turn.conversation_id, Turn.message_id, Turn.turn_no, Turn.response, Turn.reply, Turn.policy_version, Turn.effective_action, Message.conversation_id, Message.turn_no, Message.position and Message.text. Use UTC audit times.
- [X] T012 Define synchronous extractor and transactional store protocols plus sanitized errors in `src/ai_sales_agent/ports.py`. Support verified scope, conversation locking, replay, ordered reads, atomic state and record writes, and rollback. Keep SDK, HTTP and database types inside adapters.
- [X] T013 Build reusable scripted extraction, call tracking and transactional fake storage with retained snapshots and fault injection in `tests/fakes.py` and `tests/conftest.py`. Exercise T005–T006 through the shared validators.

**Checkpoint** — All stories depend on these types and fakes. Imports and routine checks must work without keys or sockets.

## Phase 3 — US1 · Confirm an accurate order summary (P1, MVP)

**Goal** — Capture an order, apply corrections and require explicit approval of the current review (FR-001, FR-002, FR-006, FR-009).

**Independent test** — Run André’s conversation with fakes. Verify five initial facts, unknown use, kitchen and 60 on the second turn, phone withdrawal and restoration, fresh approval and a later 70 retained only in history (SC-001, SC-002).

- [X] T014 [P] [US1] Write all six US1 scenarios in `tests/test_review.py`. Include arbitrary field order, partial edits, rejection without details followed by a bare yes and a fresh review before approval, approval with a correction, stale approval, no repeated resolved questions and at most one Brazilian Portuguese question per turn.
- [X] T015 [P] [US1] Exercise contracts/messages.md in `tests/test_api.py` with an in-process client. Check exact public keys, nulls, all five error codes, invalid runtime settings (zero, negative and noninteger), credential precedence, invalid path/body, owner mismatch and absence of private data in responses and logs.
- [X] T016 [P] [US1] Simulate the forwarding service in `tests/test_forwarder.py`. Authenticate customers and check trusted assignments on first use and every retry. Block known foreign IDs before HTTP, deduplicate delivery and suppress queued replies during takeover (SC-007).
- [X] T017 [P] [US1] Test interleaving, fake-store restart, changed-text replay after updates, same text under a new ID, ID reuse across owners in different conversations and unauthorized replay in `tests/test_turns.py`. Compare all records and call counts after timeout, invalid output (including T005 conflicting evidence) and failed writes, including first use. Verify timeout releases the lock and a same-ID retry can succeed (SC-004, SC-005, SC-007).
- [X] T018 [P] [US1] Test contracts/extraction.md with a stub SDK in `tests/test_gemini.py`. Use a fake clock to check default and overridden attempt limits, transient retries, backoff within the total deadline, no hidden retries, context isolation, prompt injection, empty, blocked, truncated and malformed results, provider failures and redaction.
- [X] T019 [US1] Implement review snapshots in `src/ai_sales_agent/models.py` per data-model.md § Canonical fields for Lead.pending_review, Lead.confirmed_review, PendingReview.summary_text, PendingReview.lead_revision, PendingReview.policy_version, PendingReview.presenting_turn, ConfirmedReview.snapshot and ConfirmedReview.approving_message_id.
- [X] T020 [P] [US1] Build per-call aliased context in `src/ai_sales_agent/intake.py` per contracts/extraction.md with current facts, uncertainty, current message, up to four recent ordered turns and the pending prompt even if older. Exclude internal identifiers, secrets and unrelated history. Attach real evidence IDs locally after validation.
- [X] T021 [P] [US1] Before coding, consult the project gemini-api-dev skill and [structured output guide](https://aistudio.google.com/docs/structured-output.md). Implement the extractor in `src/ai_sales_agent/adapters/gemini.py` using the configured model, official SDK generate_content, JSON MIME type and supported shallow schema. Treat text as data, disable tools and payload logs, enforce the [runtime limits](plan.md#runtime-limits) across all attempts, reject unusable completions and map errors per contract. Expose normalized usage without SDK objects.
- [X] T022 [US1] Implement explicit set, replace, clear and ambiguity handling in `src/ai_sales_agent/policy.py`. Preserve unrelated facts, distinguish destination from city, resolve short answers only against the last visible prompt, clear rejected reviews, select a correction prompt after rejection without details, invalidate changed reviews and select collection or immediate review for qualifying exact counts.
- [X] T023 [US1] Render collection, one-time contextual uniform-use follow-up, review, correction and confirmation templates in `src/ai_sales_agent/replies.py`. Show supported facts and uncertainty, omit disputed values and never delay review for optional details.
- [X] T024 [US1] Implement synchronous process_message in `src/ai_sales_agent/intake.py`. Under lock check owner before replay, bind only on first success, validate extraction before edits, apply one policy snapshot and atomically save the original response with ordered history. Require a fresh review after rejection, approve only an unchanged pending review, derive readiness from confirmation and append later customer-only turns without extraction.
- [X] T025 [US1] Expose only POST /conversations/{id}/messages for intake in `src/ai_sales_agent/api.py`. Validate [runtime limits](plan.md#runtime-limits) at startup. Inject service dependencies, authenticate bearer and verified customer scope before record access, enforce strict input and sanitized contract errors, and disable sensitive request, path and exception logging. Exercise T014–T018 offline.

**Checkpoint** — Demonstrate the exact-count path with injected fakes. Production storage wiring and live evidence remain outstanding.

## Phase 4 — US2 · Check the minimum without guessing (P1)

**Goal** — Apply configurable eligibility rules, preserve uncertainty and handle sales offers (FR-003–005).

**Independent test** — Start with just the four required facts. Verify acknowledgment with no count, 20 → 19 with both sales choices, recovery to 20, withdrawal and the 30-piece exact-count override (SC-002–004).

- [X] T026 [P] [US2] Add eligibility cases in `tests/test_quantity.py` for unknown, estimate, independent acknowledgment, explicit threshold, conflicting corrections, missing context, withdrawal, changed required fields and stale answers or reviews after policy changes. Dispute an eligible 20 with “15 ou 25” and assert no eligibility, offer or stale approval until clarified. Check confirmed and replayed snapshots remain stable.
- [X] T027 [P] [US2] Cover the FR-004 text, exact-count override, negative answer, offer acceptance and replay, decline, silence, revised quantity and obsolete offer acceptance through the service in `tests/test_sales_offer.py`. Assert no invented count or premature readiness.
- [X] T028 [US2] Define the shared request record in `src/ai_sales_agent/models.py` per data-model.md § Canonical fields for SalesRequest.conversation_id, SalesRequest.message_id (originating turn), SalesRequest.reason, SalesRequest.flagged_fields, SalesRequest.partial_summary, SalesRequest.saved_questions and SalesRequest.resolution_state. Extend `src/ai_sales_agent/ports.py` and `tests/fakes.py` with atomic request creation and resolution.
- [X] T029 [US2] Treat unresolved quantity as missing before testing any prior evidence, return nulls for disputed quantity values in the public lead and implement evidence precedence, dependent evidence clearing, current-threshold checks, exactness and ordered missing fields in `src/ai_sales_agent/policy.py`. Reassess active turns and invalidate obsolete reviews on policy change per data-model.md § Lead and policy.
- [X] T030 [US2] Implement verbatim FR-004 substitution, exact-count prompts, uncertainty and acknowledged minimum in summaries, and the configured sales offer in `src/ai_sales_agent/replies.py`.
- [X] T031 [US2] Integrate sales_offer and below_minimum_paused in `src/ai_sales_agent/intake.py`. Offer once, recheck revisions before acceptance, retain declined conversations silently while detecting changes, and atomically record below_minimum_accepted through a shared request operation. Suppress subsequent automation and rerun T026–T027.

**Checkpoint** — Verify US2 scenarios 1–4 without optional details and the eligibility decision for scenario 5. Complete clarification and paused product handling in T032–T038. Acceptance creates one unqualified request and decline creates none.

## Phase 5 — US3 · Get help without repeating details (P2)

**Goal** — Preserve unsupported questions, resolve interruptions and control automation safely (FR-007–009).

**Independent test** — Branch from a partial order and from a final phone plus question. Continue or get help, request a person directly, exhaust city clarification and exercise takeover and authorized resume (SC-002, SC-004, SC-007).

- [X] T032 [P] [US3] Test both product-choice paths in `tests/test_product_choice.py`, including multiple questions, unrelated replies, interrupted clarification, mixed final facts, immediate review after continuing and no unsupported claims. Also test US2 scenario 6 (save silently after decline, then resume on 20 without repeating the question).
- [X] T033 [P] [US3] Test direct requests during collection, choices and pause, a final phone plus direct help (one updated request, no review or reply), unresolved quantity clarification and recovery from US2 scenario 5, per-field failure counts, changed limits, missing versus ambiguous values, withdrawal, resolution, optional ambiguity and replay in `tests/test_escalation.py`. Assert one request per escalation and no third default attempt.
- [X] T034 [P] [US3] Test the operator contract in `tests/test_operator.py` for wrong scope, forwarding token alone, customer or model spoofing, duplicate events, silent retention, authorized resume and confirmed lead immutability.
- [X] T035 [US3] Define audited commands in `src/ai_sales_agent/models.py` per data-model.md § Canonical fields for OperatorEvent.conversation_id, OperatorEvent.event_id, OperatorEvent.operator_reference, OperatorEvent.action, OperatorEvent.time and OperatorEvent.effective_turn_boundary. Extend `src/ai_sales_agent/ports.py` and `tests/fakes.py` for serialized event replay and audit.
- [X] T036 [US3] Implement direct-help precedence, per-required-field clarification cycles, interrupted prompt suspension and restoration, silent question retention during a declined pause, product_choice and immediate reevaluation on continue in `src/ai_sales_agent/policy.py` per data-model.md § Transition rules.
- [X] T037 [US3] Render FR-008 verbatim and targeted Portuguese clarification prompts in `src/ai_sales_agent/replies.py`. Make no unsupported factual assertions.
- [X] T038 [US3] Save all question references alongside new facts before deciding in `src/ai_sales_agent/intake.py`. Route direct_request, product_help and clarification_limit through T031 with current partial summary and flagged fields. Return null replies on escalation and skip extraction while suppressed.
- [X] T039 [US3] Implement separate internal takeover and resume commands in `src/ai_sales_agent/intake.py`. Authorize identity and scope, lock and deduplicate events, preserve history and confirmed state, resolve open requests, reset escalated attempts and stale prompts and reassess unfinished intake on the next new turn. Run T032–T034.

**Checkpoint** — Verify requests never confer readiness and only authorized resume restores automation for unfinished conversations.

## Phase 6 — Persistence, evaluation and cross-cutting verification

- [X] T040 [P] Add isolated PostgreSQL fixtures and concurrency tests in `integration/conftest.py` and `integration/test_postgres.py`. Require TEST_DATABASE_URL and reject the application database. Use fake extraction to check first-turn races, distinct concurrent turns, configured lock timeout for messages and operators (no writes or extraction, same-ID retry succeeds), operator ordering, repeated escalation, owner mismatch, write rollback and uncertain commit replay.
- [X] T041 [P] Encode the seven handoff examples in `evals/cases.json` with stable IDs, prior context, messages, expected facts, uncertainty and forbidden assumptions. Cover fifty uniforms, approximate kitchen aprons, city versus destination, 50 → 15, unknown count, restaurant without inferred use and corrected name.
- [X] T042 [P] Configure the dedicated project and disabled unused services in `supabase/config.toml`. Document CLI version, project ID, free-port checks, loopback bridge and binding verification, config-only and migration sync, startup, safe status checks, SSH forwarding, migration and volume-preserving restart in `docs/homeserver.md` per research.md.
- [X] T043 Implement `supabase/migrations/20261220000100_intake.sql` for T010–T011, T028 and T035 per data-model.md § Stored records. Restrict the private schema to the application role, enforce composite keys and references, unique turn ordering, immutable ownership and historical results, and one open request per conversation.
- [X] T044 Implement psycopg 3 transactions in `src/ai_sales_agent/adapters/postgres.py`. Under READ COMMITTED derive the transaction advisory lock key from the UUID and acquire it within the [configured wait](plan.md#runtime-limits) before separate scoped reads. Validate versioned JSONB both ways, scope evidence and history, commit all records together and roll back failures. Apply the same lock to operators.
- [X] T045 Wire lazy private configuration and real adapters into `src/ai_sales_agent/api.py` while preserving offline injection. Follow `docs/homeserver.md` to create and migrate the dedicated development instance and isolated test database. Run the separate integration command in `specs/001-conversational-intake/quickstart.md` and verify T040 with real PostgreSQL.
- [X] T046 Exercise all T041 fixtures with scripted outputs in `tests/test_evaluation.py`. Verify shared validation, mismatch and unsupported-assumption detection, missing usage, incomplete runs, baseline handling and redacted reports without network access.
- [X] T047 Implement provider-independent normalization, comparison and reporting in `evals/runner.py` and a live Gemini entry point in `evals/test_live_extraction.py`. Reuse the extraction port and validators. Report case ID, model and prompt versions, discrepancy fields and categories, unsupported assumptions, elapsed milliseconds, token counts or explicit unavailability and regressions against the last comparable baseline. Mark the first baseline pending. Fail incomplete runs and exclude raw payloads and errors.
- [X] T048 Run `make setup`, `make format` and `make check` via `Makefile`. Verify nonempty offline coverage, socket blocking, redaction and all story checkpoints. Follow `specs/001-conversational-intake/quickstart.md` for the live two-owner HTTP smoke test, app and database restarts, ordered history, pending prompts, lead snapshots and replay row counts.
- [X] T049 Run `make eval` separately via `Makefile` against live Gemini using the private key and configured model. Review all seven results against `specs/001-conversational-intake/handoff.md` and prepare a sanitized closeout report against SC-001–007 from `specs/001-conversational-intake/spec.md` without editing the frozen requirements. Report counts, discrepancies, regressions, blocked checks and simulated integrations. Leave missing evidence open.

## Dependencies and execution order

Setup → foundation → US1 → US2 → US3 → cross-cutting verification. US2 extends the review service. US3 reuses US2’s request operation. Test each story from fresh state without executing another story’s script. Serialize changes to shared modules.

- Setup can split T003 and T004 after T002. Foundation can split T005 and T006, then T008 and T009 after T007.
- **US1 parallel example** — Write T014–T018 in separate test modules. After T019, build T020 and T021 independently against the port.
- **US2 parallel example** — Write T026 and T027 concurrently against the established policy and service contracts.
- **US3 parallel example** — Split T032–T034 across product choice, escalation and operator behavior.
- **Final phase** — Start T040–T042 together. T040 and T042 feed T043–T045. T041 feeds T046–T047. Both paths must finish before T048–T049.

## Implementation strategy

Validate phases 1–3 as the smallest demonstrable MVP. Add each subsequent story with its independent scenarios and rerun prior checks. Run relevant live cases separately after AI changes, including T021 once the runner exists. Keep simulated and live evidence distinct. Reserve convergence and closure for the separate delivery stage. Confirm the five provisional settings before a live pilot. Deployment is separate.
