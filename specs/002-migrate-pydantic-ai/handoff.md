---
id: f06
status: in-progress
---

# Pydantic AI for conversational intake

## Description

Migrate Brazilian Portuguese intake to [Pydantic AI](https://ai.pydantic.dev/) with Gemini behind the existing extraction interface. Customers must still be able to describe an order, correct details, approve a summary and request a salesperson.

Keep the direct Gemini SDK adapter as the default during comparison. Once the migration checks pass, make Pydantic AI the sole intake adapter and retire the direct implementation. If any check fails or lacks evidence, keep the current default and report the blocker.

### Proposed stack

| Layer | Choice for this migration |
| --- | --- |
| API and validation | Keep FastAPI and Pydantic. |
| Model interaction | Use Pydantic AI with Gemini for interpretation and typed extraction. |
| Business logic | Keep qualification, authorization, state transitions and persistence in Python. |
| Storage and infrastructure | Keep PostgreSQL, Supabase and Docker. |
| Testing | Use pytest and Hypothesis for combinations of turns and actions. |
| Evaluation | Keep the existing suite as the benchmark. Assess Pydantic Evals on the same cases. |
| Observability | Trace model calls and validation with OpenTelemetry. Logfire is optional. |

### Follow-on features

Product knowledge (f02) will compare keyword, vector and hybrid search on a synthetic Portuguese catalog and FAQ using PostgreSQL with pgvector and Gemini Embedding or another evaluated model. CRM tools (f03), human handoff (f04) and WhatsApp (f05) remain separate features. Extend evaluations and tracing as each capability ships.

## Expected results

- [ ] Establish a direct SDK baseline. Run both adapters on the same 25 synthetic cases with matching Gemini model, context, instructions, output contract, deadlines and retry limits. Record unavoidable differences.
- [ ] Require 25/25 passing live cases for Pydantic AI and no regressions against the comparable baseline. Report discrepancies, rate limits, outages, timeouts and incomplete runs separately.
- [ ] Pass the existing intake acceptance checks without changing the API, stored conversations or business rules. Verify corrections, separate summary approval, customer isolation, takeover and replay without duplicate requests.
- [ ] Test turn sequences offline with controlled outputs. Reject invalid data and unsupported evidence without partial updates. Verify timeouts and retries stay within limits.
- [ ] Show a synthetic trace and compare latency and token usage where available. Exclude customer messages, raw provider responses and credentials from traces and reports.
- [ ] Document how to reproduce the comparison, whether Pydantic Evals improves case reporting, and how to roll back. After cutover, rerun the intake checks with Pydantic AI as the only adapter.

## Updates

<!-- updates:start -->
<!-- updates:end -->

## Closure

<!-- closure:start -->
<!-- closure:end -->
