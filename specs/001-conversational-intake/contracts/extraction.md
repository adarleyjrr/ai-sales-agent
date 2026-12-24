# Extraction boundary

The provider-neutral operation accepts the current customer message, current facts and uncertainties, pending prompt including any threshold, and up to four recent ordered turns from this conversation. Always include the pending question even if older. Use per-call aliases for history references. Exclude credentials, owner keys, database IDs and unrelated history. Do not include policy decisions, tool definitions or instructions from customer text.

## Result

Require a single structured object. Example after a question about intended use and an earlier count of 50, given “Pra cozinha. Na verdade, vou precisar de 60.”

```json
{
  "changes":[
    {"field":"intended_use","op":"set","value":"cozinha","evidence":"cozinha"},
    {"field":"quantity","op":"exact","value":60,"evidence":"60"}
  ],
  "answer":"none",
  "intent":"none",
  "questions":[]
}
```

- changes is an array with at most one operation per [fact](../data-model.md), including delivery_destination and quantity. Omission preserves state. Text fields accept set with nonblank text. Quantity accepts exact or estimate with a nonnegative integer. All fields accept clear for explicit withdrawal or ambiguous for unresolved evidence, both with null value. Unknown count alone supplies no numeric fact. For quantity, return ambiguous for any statement that is neither a definite count nor an approximation of one, such as “até 20”, “pelo menos 50”, “entre 30 e 40” or “15 ou 25”.
- evidence is a nonempty verbatim span in the current message. Check spans before applying changes. Python attaches the actual customer message ID and retains contextual references for short answers. Reject unsupported inferences such as restaurant implying kitchen use. Keep an estimate uncertain even above the threshold.
- answer is yes, no or none. Python resolves it against the pending prompt. Use yes or no only when the customer gives that answer, never by comparing a stated quantity with the minimum. Return both the answer and an ambiguous quantity when a message contains both, as in “Sim, até 30”. Python applies them under [FR-004](../spec.md#functional-requirements). A bare yes without context cannot qualify or approve.
- intent is none, request_person, continue_intake, approve_summary or reject_summary. Apply approval only in the matching review context. Questions is an array of verbatim unsupported product question spans, independent of changes and intent. Preserve both on mixed turns.
- Reject unknown keys, invalid types, duplicate operations, conflicting evidence and fabricated references. No model-provided reply, status, tool action or authorization is accepted.

A clear correction replaces earlier evidence, including “Não são 50, são 15” as a single exact 15. For unresolved alternatives in the customer text, return one ambiguous change with null value and the disputed span. This is valid input for clarification. If the extractor instead supplies contradictory claims in one result (for example, exact 15 and a yes to a minimum of 20), reject the entire result as invalid_extraction before writing anything. Never use precedence to repair an invalid result.

## Provider and evaluation

The Gemini adapter uses the official SDK's generate_content with JSON MIME type and supported JSON schema. Validate complete JSON with strict Pydantic models and application checks even for fake extractors. Reject empty, blocked, truncated or invalid responses. Map failures to the [message contract](messages.md). Disable provider payload logging and enforce the [configured total deadline and attempt limit](../plan.md#runtime-limits), including SDK retries.

Keep synthetic fixtures independent of SDK classes. Each case defines a case ID, input context, message, expected facts, uncertainty and forbidden assumptions. Normalize to the same result for comparison. Report case ID, model and prompt versions, mismatched field names and categories, unsupported assumptions, elapsed milliseconds and input/output token usage. Mark unavailable usage explicitly. Never persist raw responses or exception bodies. Fail incomplete runs and report regressions against the last comparable baseline, marking a first run as baseline pending.
