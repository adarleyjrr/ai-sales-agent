# Implementation plan for the Pydantic AI intake migration

**Git branch** `feat/pydantic-migration` · **Spec Kit feature** `002-migrate-pydantic-ai` · **Date** 2026-12-27 · [Specification](spec.md)

## Summary

Replace direct Gemini generation behind the existing synchronous extractor. Use one Pydantic AI model request per attempt with Gemini native JSON output. Preserve the Portuguese intake contract, existing records and Python decisions. The release owner reviews a fresh direct baseline and a separate replacement run on the same 25 cases.

The [December clarifications](spec.md#clarifications) govern branch behavior. After replacement, Pydantic AI remains the sole intake adapter on this branch even when evidence is incomplete or checks fail. Report blockers and keep the feature open. Leave `main` unchanged. Merge, rollback documentation and deployment are outside scope.

## Technical context

| Area | Design |
| --- | --- |
| Language, platform and project | Python 3.12 internal FastAPI service on Uvicorn. Existing local development and Linux home server environment. |
| Runtime dependencies | Pydantic v2, Pydantic AI Slim with Google support, Google GenAI client configuration, HTTPX2, OpenTelemetry API and psycopg 3. [Research](research.md#dependency-feasibility) records candidate exact pins and the isolated resolution check. |
| Storage | Existing PostgreSQL on Supabase and Docker. Keep record version 1 and transaction boundaries. Use ignored local files for synthetic run evidence. No migrations. |
| Testing | Ruff, BasedPyright, pytest, pytest-socket, Hypothesis and simulated HTTP transport offline. Separate PostgreSQL checks and live Gemini evaluation. Pydantic Evals and OpenTelemetry SDK are development dependencies. |
| Performance | Preserve default 10 s extraction, one attempt, 2 s lock and 20 s operation limits. Check the remaining budget before each call. Sum saved attempt durations, including their preceding waits. Exclude downtime and uncheckpointed time. Compare terminal prompt and candidate counts independently on matched cases without an improvement threshold. |
| Constraints | One requested Gemini model ID, one versioned prompt, one output contract and one scorer across both runs. Report changed or unavailable returned versions for reference only. No tools, semantic parsing in application code, sensitive diagnostics or extra business actions. |
| Scope | One message endpoint, existing operator command, one production extractor at a time, two recorded revisions and 25 canonical cases. Exclude product retrieval, CRM, new handoff flows and WhatsApp. |

## Constitution check

Against [constitution v1.3.0](../../.specify/memory/constitution.md). Both columns assess design readiness. Implementation and delivery evidence are outstanding.

| Principle | Before research | After Phase 1 design |
| --- | --- | --- |
| I. Code quality | Pass. Three stories define observable outcomes and edge cases. | Pass. [Quickstart](quickstart.md) requires failing focused tests first, deterministic priority cases and generated sequences offline. |
| II. AI evaluation | Pass. Separate live interpretation and controlled behavior. | Pass. [Comparison](contracts/comparison.md) preserves the scorer, both error directions, comparable pairs and incomplete evidence. |
| III. Factual accuracy | Pass. No new product claims or live business lookups. | Pass. Link accepted facts to customer messages, check verbatim support, preserve uncertainty and save unsupported questions. |
| IV. Tool execution | Pass. The model proposes facts and requests only. | Pass. No tools, application authorization before replay, atomic requests and operator-only resume. |
| V. Data protection | Pass. Owner isolation and synthetic evidence are explicit. | Pass. Scoped context, foreign-owner denial, allowlisted local traces and error-path disclosure checks. |
| VI. Natural-language interpretation | Pass. Gemini alone interprets Portuguese. | Pass. Python validates types, exact spans and structured conflicts. Interpretation discrepancies require observed model output. |
| VII. Business logic | Pass. The existing policy remains authoritative. | Pass. [Transition priority](data-model.md#transition-priority) preserves correction, approval, escalation and replay rules. |
| VIII. Model interfaces | Pass. Keep the extractor boundary and strict result. | Pass. [Intake contract](contracts/intake.md) validates the entire response before changes and versions instructions, schema and configuration. |
| IX. State and reliability | Pass. Application state and transaction ownership stay in place. | Pass. Bound waits, count transport attempts, reject late results and retain completed evaluation outcomes. |

Both design gates pass without exceptions. No unresolved design questions remain. Actual retry counts, model scores and trace contents require verification on the implementation revisions.

## Design and verification order

1. **Preserve the baseline (FR-004–006, SC-003/004).** Extend the existing runner while the direct adapter is installed. Freeze the 25 cases, scorer and effective settings. On both revisions, save the terminal attempt and outcome in one atomic checkpoint. Keep complete validated synthetic extractions in local results only. Validate terminal attempt and outcome pairs before resuming or comparing. Reject either half alone. Compare values in memory and report field names with mismatch labels. Keep reports and traces free of message text and full extractions. Collect the live baseline at a reproducible, reviewed commit before replacing the adapter. Keep gaps visible. Explicitly resuming a missing case starts a new scheduler invocation under matching conditions and preserves earlier attempts.
2. **Replace the provider path (FR-001–003, SC-001/002).** Use Pydantic AI's direct API and an HTTP response hook to retain full candidate and safety checks. Preserve `Extractor`, `Completion`, application validation and the service's deadlines. Remove direct generation and update SDK-specific test doubles. Verify startup and saved-conversation flows through the actual adapter with simulated transport. Exercise generated interleavings of corrections, duplicate IDs, foreign callers, takeover, resume and failures. Compare state and action counts after each step.
3. **Review evidence (FR-004–008, SC-003/004).** Record the replacement revision, run intake and offline checks, then collect live results separately. Reject structural contradictions first. Defer fixture loading until verification so the report can start without the local suite. Mark missing provenance or an unavailable original suite or scorer as incomplete. Otherwise verify saved extractions offline with the original scorer and reject discrepancies between stored and recomputed scores. Compare run conditions once and join by case ID, giving gaps precedence over incomparability. Assess Pydantic Evals on the saved outcomes, inspect a local synthetic trace and explain any differences. Report 25/25 replacement passes and zero regressions as separate targets. Flag missing, failed or incomparable evidence for the owner.

## Project structure

### Documentation

- [research.md](research.md) records decisions, alternatives and simulated compatibility probes.
- [data-model.md](data-model.md) defines application invariants and local evaluation records.
- [contracts/intake.md](contracts/intake.md) covers callers, extractor validation and limits.
- [contracts/comparison.md](contracts/comparison.md) defines collection, resumption and owner reporting.
- [quickstart.md](quickstart.md) gives validation scenarios and reproduction commands.

### Source code at the repository root

This layout follows the existing repository. The labels show the planned scope of the migration.

```text
src/ai_sales_agent/
├── api.py                           adapter initialization only if needed (API and limits unchanged)
├── ports.py                         extractor and storage interfaces (unchanged)
├── intake.py                        turn processing and operator actions (unchanged)
├── models.py                        records and extraction validation (unchanged)
├── policy.py                        qualification and business rules (unchanged)
├── replies.py                       Portuguese reply formatting (unchanged)
└── adapters/
    ├── gemini.py                    Gemini calls through Pydantic AI (modified)
    └── postgres.py                  database access, locks and transactions (unchanged)
supabase/
├── config.toml                      Supabase configuration (unchanged)
└── migrations/                      versioned SQL schema and grants (unchanged)
evals/
├── cases.json                       25 synthetic cases and expectations (unchanged)
├── requests.py                      pacing and retry schedule (unchanged)
├── runner.py                        outcome accounting, same scoring rules (modified)
├── test_live_extraction.py          run capture and resume via make eval (modified)
└── evidence.py, report.py           checkpoints and offline reporting (new)
tests/
├── test_gemini.py, test_turns.py    provider and deadline checks (modified)
├── test_eval_requests.py            simulated provider requests (modified)
├── test_evaluation.py               outcome and completeness checks (modified)
├── test_migration.py                intake sequences and adapter compatibility (new)
└── test_comparison.py               comparison and reporting checks (new)
integration/                         PostgreSQL checks against intake_test (unchanged)
requirements/                        runtime.txt, dev.txt and locked.txt (modified)
docs/homeserver.md                   database and server setup (unchanged)
Makefile                             setup, checks and evaluation targets (unchanged)
pyproject.toml                       lint, typing and pytest settings (unchanged)
README.md                            evaluation and reproduction instructions (modified)
```

The PostgreSQL adapter reads and writes the tables defined by the SQL migrations under `supabase/`. The Gemini replacement keeps the same extractor interface, so neither the database schema nor the storage adapter needs to change. Existing offline tests omitted from the tree remain unchanged and still run under `make check`.

Keep framework and Google types inside the provider integration. Keep evidence collection outside business records. Retain the current Make targets. This plan ends at Phase 1 for review before task generation and consistency analysis.
