# Implementation plan — conversational intake

**Git branch** `main` · **Spec Kit feature** `001-conversational-intake` · **Date** 2026-12-20 · [Specification](spec.md) · [Frozen brief](handoff.md)

## Summary

Build one internal FastAPI message endpoint over a transport-independent Python intake service. Gemini extracts customer statements and intent. Python validates evidence, applies the qualification policy and asks at most one question in Brazilian Portuguese. Store each turn, its original result and any sales request together in PostgreSQL. A qualified lead becomes ready only on explicit approval. Keep early sales requests separate.

## Technical context

| Area | Decision |
| --- | --- |
| Language and platform | Python 3.12 web service, local development and a dedicated Supabase PostgreSQL project on the home server |
| Dependencies | FastAPI, Uvicorn, Pydantic v2, google-genai and psycopg 3. Pin direct requirements and compile a uv lock as described in [research](research.md). |
| Testing | Ruff, BasedPyright, pytest, pytest-socket and HTTPX. Offline fakes under make check, separate PostgreSQL integration tests and live Gemini cases under make eval. |
| Performance | Serialize writes per conversation. Skip extraction on replay and suppressed turns. Bound provider and lock waits. Measure latency and usage per case. No throughput or latency target was specified. |
| Scope | One endpoint, one authenticated forwarding service, isolated simultaneous conversations, seven live examples. No retrieval, CRM, live transfer, WhatsApp or deployment. |
| Constraints | Keep the five provisional rules configurable and confirm them before a pilot. Use synthetic data. No sensitive content in tracked artifacts, logs or evaluation traces. |

### Runtime limits

Use deployment settings independent of qualification policy. Default to a 10-second total extraction deadline (GEMINI_TIMEOUT_SECONDS), one attempt including the first call (GEMINI_MAX_ATTEMPTS), a 2-second conversation lock wait (INTAKE_LOCK_TIMEOUT_SECONDS) and a 20-second total for each message or operator command (INTAKE_TIMEOUT_SECONDS). Require positive integers at startup. These are configurable development defaults, not service guarantees.

Start the extraction deadline after acquiring the lock. Include all attempts and backoff in that budget, cap each call at the remaining time and prevent additional SDK retries. Retry only transient provider failures within both limits. Apply the lock wait to messages and operator commands. On timeout, roll back, release the lock and return the contract's unavailable error. A caller can retry with the same ID.

## Constitution check

Against [constitution v1.2.0](../../.specify/memory/constitution.md). Both reviews assess the design. Principles VI–IX were added after planning and reviewed on 2026-12-24. Delivery evidence remains outstanding.

| Principle | Before research | After design |
| --- | --- | --- |
| I. Code quality | Pass. Three stories and seven outcomes define observable cases. | Pass. [Quickstart](quickstart.md) maps cases to offline checks and separate persistence tests. |
| II. AI evaluation | Pass. Seven synthetic examples have expected facts. | Pass. [Extraction contract](contracts/extraction.md) requires comparable results, errors, latency, usage and regression reporting. |
| III. Factual accuracy | Pass. Only customer statements and configured intake rules are in scope. | Pass. Store message evidence, preserve uncertainty and refer unsupported questions to sales. Never assert product, price, inventory or order status claims. |
| IV. Tool execution | Pass. No model tools or external sales writes. | Pass. Validate and authorize commands in Python, serialize retries, deduplicate requests and require explicit operator resume after takeover. |
| V. Data protection | Pass. Authenticated caller verifies ownership on every submission. | Pass. Scope storage and history before replay, enforce negative access tests and redact diagnostics. |
| VI. Natural-language interpretation | Not yet defined. | Pass. Gemini interprets messages. Python checks structure, formats and exact quotes only. |
| VII. Business logic | Not yet defined. | Pass. Python applies one versioned policy to validated structured inputs. |
| VIII. Model interfaces | Not yet defined. | Pass. The [extraction contract](contracts/extraction.md) defines a strict provider-neutral result, rejected whole when invalid. Prompt, schema and configuration are versioned. |
| IX. State and reliability | Not yet defined. | Pass. PostgreSQL commits each turn atomically. [Runtime limits](#runtime-limits) bound extraction, attempts and lock waits, and a total limit covers each operation. |

## Project structure

### Documentation

- [research.md](research.md) records Phase 0 decisions and alternatives.
- [data-model.md](data-model.md) defines state, persistence and transitions.
- [contracts/messages.md](contracts/messages.md) defines forwarding, responses, errors and operator control.
- [contracts/extraction.md](contracts/extraction.md) defines provider inputs, outputs and evaluation.
- [quickstart.md](quickstart.md) defines validation after implementation.

### Proposed repository layout

```text
src/ai_sales_agent/
├── api.py                 FastAPI dependency checks and composition
├── intake.py              process_message and operator commands
├── models.py              validated state, evidence and extraction types
├── policy.py              QualificationPolicy and pure decisions
├── replies.py             Portuguese templates
├── ports.py               extractor and transactional store protocols
└── adapters/
    ├── gemini.py
    └── postgres.py
tests/                     offline service, caller and HTTP contract tests
integration/               explicit PostgreSQL tests outside routine pytest
evals/                     synthetic fixtures and live extraction runner
supabase/
├── config.toml
└── migrations/
docs/homeserver.md
requirements/              direct pins and compiled lock
```

Keep the existing package and Make entry points. Extend lint, formatting and type coverage to integration/ while keeping routine pytest limited to tests/. Update README.md and Makefile for uv. Document configuration sync, loopback networking, startup, status, SSH forwarding, migration and restart verification in the home server guide. Never copy status output containing keys into evidence.

## Delivery boundaries

Use the shared service and fake adapters to verify the correction and confirmation path first (FR-001, FR-002, FR-006). Drive quantity, optionality and wording from one policy (FR-003–005). Exercise interruptions and human control against the same state transitions (FR-007–008). Apply ownership and atomic replay to every path (FR-009). Compare fake and real adapter behavior through the separate validation runs (FR-010).

No constitution exceptions are needed. This plan ends at Phase 1. Task generation, consistency analysis, implementation and closeout remain separate stages.
