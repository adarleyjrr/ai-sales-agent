# Research for the intake migration

[Specification](spec.md) · [Implementation plan](plan.md) · 2026-12-27

## Which behavior is frozen?

**Decision.** Follow the December 27 clarifications and FR-001/008. Capture the direct SDK run on `feat/pydantic-migration`, then replace its one extractor in place. Leave `main` alone. A failed or missing check after replacement keeps the branch open for owner review with only Pydantic AI wired. Exclude rollback documentation.

**Rationale.** The [frozen brief](handoff.md) predates the branch and rollback decisions. In [intake 001, story 3](../001-conversational-intake/spec.md), a sales request returns no reply. [The escalation tests](../../tests/test_escalation.py) check both `sales_requested` and a null reply. That status acknowledges the request to the caller. Introducing a new spoken acknowledgment would change intake behavior.

**Alternatives considered.** A runtime switch, a shadow request to both models and a new acknowledgment message would change the comparison, permissions or caller contract.

## How can one Gemini request preserve the output contract?

**Decision.** Use Pydantic AI's [direct model API](https://ai.pydantic.dev/direct/) with [GoogleModel](https://github.com/pydantic/pydantic-ai/blob/v2.84.0/pydantic_ai_slim/pydantic_ai/models/google.py) and `GoogleProvider(client=...)`. Send one non-streaming `model_request` per attempt. Pass the existing instructions, one serialized context and native `OutputObjectDefinition(json_schema=schema())` without an extra name, description or tools. Keep strict Pydantic `Extraction` validation and the application's evidence checks.

**Rationale.** The [current adapter](../../src/ai_sales_agent/adapters/gemini.py) specializes the domain schema for Gemini. It requires explicit classification even when null, orders alternatives and includes field descriptions. Rebuilding it from the domain model alone loses details. The direct API uses Pydantic AI for request preparation and response mapping without a conversation loop or a second state store.

An isolated Python 3.12 probe used the current SDK path and Pydantic AI 2.84.0 with mocked synchronous and asynchronous SDK transports. All 25 request paths and bodies matched after removing only the replacement's explicit `responseModalities: ["TEXT"]`. [Gemini's API reference](https://ai.google.dev/api/generate-content) defines the empty default as text only. Record this as an equivalent representation for the text model and verify again on the chosen revisions. This probe tested serialization only. It provides no live scores.

**Alternatives considered.** Agent tool output changes the request format. Prompted JSON introduces new instructions. A typed Agent with native output would also require customizing the generated schema and disabling output repair. A single model request fits this port.

## What must be checked before Pydantic AI normalizes the response?

**Decision.** Supply an adapter-owned HTTPX2 async client through the [Google client](https://ai.pydantic.dev/models/google/). Use request-scoped hooks to enforce one outbound call and check the complete successful Gemini response before SDK continuation or Pydantic AI conversion. Decode the wire aliases, enforce the existing envelope and JSON rules, capture nullable usage and model version, and require agreement with the mapped text. Only the validated object crosses the extraction port. Keep errors and evidence checks separate from transport retries.

**Rationale.** In a mocked two-candidate response without usage, the stock model returned one part and zero-valued token counters. [GoogleModel processing](https://github.com/pydantic/pydantic-ai/blob/v2.84.0/pydantic_ai_slim/pydantic_ai/models/google.py#L1480-L1528) takes the first candidate. [Google SDK continuation](https://github.com/googleapis/python-genai/blob/v3.12.0/google/genai/models.py#L8258-L8283) can make extra calls independently of retry limits. Reject a continuation before it triggers another request. Record the direct evaluation's single-call constraint too. Test at the HTTP transport so SDK behavior is exercised.

**Alternatives considered.** Reading only mapped text loses blocked or extra candidates. Re-serializing a parsed object loses duplicate keys and absent fields. A private model method override is version-sensitive and would run after SDK continuation.

## Where do retries and deadlines belong?

**Decision.** Retain the synchronous port, bounded worker pool and caller wait. Compute an absolute monotonic deadline in the caller before queuing. Give each worker attempt an isolated async client and event loop with explicit cleanup. Pass remaining seconds to both `timeout` and `request_timeout`, set `max_retries=0` and SDK attempts to one. Recheck before transport and after validation. Preserve the [service limits](../001-conversational-intake/plan.md#runtime-limits) and the separate [evaluation schedule](../../evals/requests.py).

**Rationale.** [Pydantic AI maps retries to SDK attempts plus the initial call](https://github.com/pydantic/pydantic-ai/blob/v2.84.0/pydantic_ai_slim/pydantic_ai/models/google.py#L629-L663). Independent retries would multiply calls. An HTTP timeout alone cannot bound queueing, slow reads or validation. The operation context belongs to the calling thread. Late workers must have no authority to commit state. Per-attempt client construction can affect latency and must be disclosed.

**Alternatives considered.** A shared async client across transient event loops risks reuse on a closed loop. A persistent loop and pooled client add lifecycle work beyond the current synchronous boundary. Provider repair attempts would alter scoring.

## How should evidence survive interruptions?

**Decision.** Keep [cases.json](../../evals/cases.json), context construction and [compare](../../evals/runner.py) authoritative. Add separately named runs, an immutable manifest and incremental case checkpoints before collecting the direct baseline. Score invalid extraction as a completed failure. Track operational interruptions independently. Require a matching revision and conditions to resume. Compare completed pairs by shared conditions across revisions.

**Rationale.** The [live test](../../evals/test_live_extraction.py) currently replaces a model/suite file on completion. Its summary can lose earlier results and the runner counts every error as incomplete. [Existing tests](../../tests/test_evaluation.py) encode that assumption for invalid evidence. Change those assertions test-first while preserving mismatch checks. The [earlier verification](../001-conversational-intake/verification.md) records variation on `reject-summary`. Neither a historical perfect score nor a rerun chosen for its score is a migration baseline.

**Alternatives considered.** A single latest file, comparing totals alone or rerunning completed failures obscures gaps and differences. Requiring identical Git SHAs across adapters would prevent the intended comparison.

## Which measurements and reporting tools help review?

**Decision.** Use explicit local OpenTelemetry spans for synthetic model calls and validation. Keep automatic instrumentation off. Compare Gemini prompt and candidate token counts directly and distinguish paced elapsed time from call latency. Replay only sanitized case outcomes through [Pydantic Evals](https://ai.pydantic.dev/evals/) offline and assess diagnostic value against the existing scorer.

**Rationale.** [Instrumentation defaults](https://github.com/pydantic/pydantic-ai/blob/v2.84.0/pydantic_ai_slim/pydantic_ai/models/instrumented.py) can include text, and [OpenTelemetry spans](https://github.com/open-telemetry/opentelemetry-python/blob/v1.46.2/opentelemetry-api/src/opentelemetry/trace/__init__.py) can record exceptions. Framework output totals can include thinking tokens. [Evals reporting](https://github.com/pydantic/pydantic-ai/blob/v2.84.0/pydantic_evals/pydantic_evals/reporting/__init__.py) can expose reasons differently in individual and comparison views. Check whether the reviewer can find the case and failed expectation in each view.

**Alternatives considered.** Remote telemetry, a second live benchmark and a model judge add disclosure risk or change the evidence. No Logfire account is needed.

## Dependency feasibility

**Decision.** Pin `pydantic-ai-slim[google]==2.84.0` and `opentelemetry-api==1.46.2` in runtime. Retain the existing Google GenAI, HTTPX2 and Pydantic pins for direct imports. Pin `hypothesis==6.179.0`, `pydantic-evals==2.84.0` and `opentelemetry-sdk==1.46.2` in development. Use [Hypothesis stateful testing](https://hypothesis.readthedocs.io/en/latest/stateful.html) for interleavings and explicit pytest examples for rule priority.

**Rationale.** A temporary universal uv compile and isolated Python 3.12 sync succeeded with these candidates and the existing pins. No existing locked version needed changing. Regenerate the repository lock and run setup during implementation. Inspect actual wire behavior again on any pin change.

**Alternatives considered.** The full framework installs unrelated providers. Handpicked sequences alone miss combinations of retries, access checks and operator actions.

## What could be simplified later?

**Not part of this feature.** Consider this only after convergence and owner acceptance. It adds no requirement or task here. Start a separate feature, because relaxing a rule changes the spec and needs a new live evaluation.

The adapter repeats checks that Pydantic AI may already provide. Test each one before removing it.

- **Raw response checks.** Does the framework's response object reliably expose blocked, truncated and mixed output? If so, remove most of the raw response models and the comparison between mapped and raw text.
- **Single-send guard.** Can the libraries still resend through redirects or continuations when retries are disabled? If not, remove the hook.
- **Client per attempt.** Would a long-lived event loop or an async service allow one shared client and avoid the setup cost?

Keep whole-result validation, the single overall deadline and errors without customer content.

Delete `evals/report.py` and its tests in `tests/test_comparison.py` once the migration is accepted. The report only compares the direct and Pydantic AI adapters. Keep the capture and resume tests, `evals/evidence.py` and `evals/runner.py`, which `make eval` uses.
