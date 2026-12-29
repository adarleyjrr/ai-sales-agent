---
id: f06
status: verified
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
- Date: 2026-12-28
- Outcome: Pydantic AI is the sole Gemini intake adapter on the migration branch. The API, saved conversations and business rules are unchanged. No deployment was performed.
- Convergence: passed
- Verification: make check passed all 526 offline tests, including controlled corrections, approval, isolation, takeover, replay, validation and retry limits. Five integration tests passed on real PostgreSQL with scripted extraction. Saved live Gemini runs covered all 25 synthetic cases per adapter with zero regressions. Trace privacy, latency and token comparisons were verified. Keep the existing scorer authoritative.
- Limitations: Both adapters scored 24/25. The owner accepted the missed target because both recognized reject-summary but omitted the negative answer. Fix that separately. For later cleanup, test whether Pydantic AI can handle raw response checks and prevent duplicate sends, assess client reuse, and retire the migration-only comparison report after acceptance. See [What could be simplified later?](https://github.com/adarleyjrr/ai-sales-agent/blob/a598f0d6f23f5783cb1ad51e5663093cb1054685/specs/002-migrate-pydantic-ai/research.md#what-could-be-simplified-later) for files, tests and safeguards to keep.
- Evidence: specs/002-migrate-pydantic-ai/quickstart.md
<!-- closure:end -->
