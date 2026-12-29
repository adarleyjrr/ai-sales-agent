# Intake compatibility contract

[Specification](../spec.md) · [Record invariants](../data-model.md)

## Caller and operator

The [001 message contract](../../001-conversational-intake/contracts/messages.md) remains authoritative. Retain `POST /conversations/{id}/messages`, bearer authentication, verified `X-Customer-ID`, UUID path and strictly nonblank `message_id` and `text`. Preserve the five success fields `conversation_id`, `lead`, `reply`, `missing_fields` and `status`. Keep all existing statuses, public lead fields and Portuguese templates.

The caller verifies assignment before every submission. Check ownership before replay. Return the original response for an already committed ID in that conversation, with no model call or duplicate delivery. A new request for a salesperson yields `status="sales_requested"` and `reply=null`. This status acknowledges the request. Further messages in human mode are stored silently. Only the existing authorized, scoped operator command can resume automation.

Keep the one-code error body and statuses 401 `unauthorized`, 403 `forbidden`, 422 `invalid_request`, 502 `invalid_extraction` and 503 `unavailable`. No input, provider details or internal identifiers in errors.

## Extractor

Preserve [Extractor.extract(Context) → Completion](../../../src/ai_sales_agent/ports.py) and the [001 output semantics](../../001-conversational-intake/contracts/extraction.md). Production composition and live evaluation use the same sole implementation in `adapters/gemini.py`. Tests may inject controlled outputs or a simulated HTTP transport.

1. Use the configured Gemini model, `v1beta`, existing `intake-10` system instructions and the same UTF-8 JSON serialization with `text` last. Send one user part. History is scoped, aliased and bounded. Exclude customer keys, conversation and message IDs, authorization data, model memory, tools and policy actions.
2. Request native JSON with the existing provider schema and no automatic tool execution. Keep the exact field enum, descriptions, operation and value alternatives, required properties and explicit nullable `classification`. Verify the outbound body at the transport. No extra instructions, model repair prompts or fallbacks.
3. Before normalization, inspect the entire successful response. Require exactly one unblocked `STOP` candidate with a nonempty list of model text parts. Reject a prompt block reason, any blocked rating, thought content, actions, continuation or function history. Permit existing text-part signatures. Join text in order. Reject malformed JSON, repeated keys at any depth, extra extraction keys, coercions and missing classifications. Require the mapped text to preserve the validated content. Discard raw material after processing.
4. Return the decoded structured object with nullable Gemini prompt and candidate counts. Keep the strict [validate_result](../../../src/ai_sales_agent/models.py) check for every extractor, including fakes. Require exact evidence and question spans in current text, compatible field/operation/value/classification, one change per field and consistent answers and intent. No lookup of another customer's message to resolve a citation. Reject the whole result on any violation.
5. Only Python applies facts, attaches evidence, computes eligibility and decides what to save or return. The model alone interprets language. Product questions confer no authority to make claims.

## Budgets and failure mapping

| Boundary | Required behavior |
| --- | --- |
| Operation | Keep the 20 s default total, including lock, history and storage, and 2 s default lock cap. Use existing positive settings. |
| Extraction | Start before serialization using the smaller of remaining operation time and `GEMINI_TIMEOUT_SECONDS` (default 10 s). Share that deadline across queueing, preparation, calls, waits and adapter validation. The caller bounds the wait independently of the worker. |
| Attempt | Pass the remaining positive budget to the request and transport, never a zero or rounded-up timeout. The advisory `X-Server-Timeout` header alone is at least 10 s because Gemini rejects shorter values. Stop below 1 ms. One HTTP generation per attempt, with no hidden transport retries or continuations. Cancel on expiry and ignore late results. Workers receive no transaction. |
| Service retry | Keep `GEMINI_MAX_ATTEMPTS` (default 1, including the first call). For retryable provider errors only, retain exponential delay starting at 0.2 s, capped at 1 s. Skip another attempt if the delay or call cannot fit. |
| Failure | Preserve sanitized quota, daily quota, overload, timeout and unavailable classifications through wrapped exceptions. Return 503 for availability failures and 502 for invalid output. Expiry takes priority over invalid output. A failed turn can retry with the same ID. |

The [evaluation scheduler](comparison.md) owns live benchmark retries separately. Verify limits with fake clocks, a queued request, a stalled transport and a late validation result. Never rely solely on counting framework calls.
