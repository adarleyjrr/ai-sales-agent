# Intake and evaluation records

[Plan](plan.md) · [Intake contract](contracts/intake.md) · [Comparison contract](contracts/comparison.md)

## Existing application records

Keep the [001 data model](../001-conversational-intake/data-model.md) and [current Pydantic types](../../src/ai_sales_agent/models.py). No DDL, record version change, backfill or stored agent history. An existing version 1 record must load without a conversion step.

| Record | Fields and relationships | Invariant |
| --- | --- | --- |
| Conversation | UUID, owner key, turn number, lead, revision, status, policy snapshot, pending/interrupted prompts, unresolved fields, failed attempts, saved questions, automation mode, use-question flag | One authorized conversation supplies all facts and history. Only an authorized operator can resume automation. |
| Lead and evidence | Named text facts with classification and source message IDs, quantity with exact count or estimate, minimum answer and threshold, evidence by quantity field | Each accepted change has current-message support. Omission preserves state. Only the application assigns source IDs. Preserve the existing minimum and uncertainty rules. |
| Review | Pending summary text, lead revision, policy version and presenting turn. Confirmation holds the snapshot and approving message ID. | At most one pending or confirmed review. Only a later approval of the current eligible snapshot confirms. |
| Turn and messages | Conversation, message ID, turn number, original public response, effective action, policy version, ordered customer and optional assistant messages | One committed result per conversation and message ID. Replay returns that result even after later changes. |
| Sales request and operator event | Triggering message, reason, flags, partial summary, questions and resolution. Operator event ID, authorized reference, action and effective boundary. | One request for the triggering turn. Resume resolves open requests. Duplicate operator events have no effect. |

### Transition priority

1. Verify scope under the lock before replay. Replay skips extraction, writes and new sales actions.
2. For a new message under takeover or after confirmation, save history silently. Preserve the frozen lead. Authorized resume remains a separate audited command.
3. Otherwise validate the entire result, apply supported facts and retain questions before deciding. A change invalidates the old review. An explicit request for a person takes priority over review and approval.
4. Preserve [existing intake rules](../001-conversational-intake/spec.md#functional-requirements) for offers, paused intake, clarification limits, product choices, minimum answers, withdrawals and rejections. For an eligible correction from 40 to 60, present 60 for fresh approval. A same-turn approval cannot confirm the revision. With a request for a person, include 60 in the request and enter human mode instead.
5. Commit the turn, history, state and any request together. Invalid evidence, provider failure or deadline expiry leaves no partial update or reserved message ID.

## Transient model exchange

`Context` contains current text, public facts, unresolved fields, pending prompt, threshold and up to four aliased exchanges. One `Extraction` contains changes, answer, intent and questions. Each change has field, operation, value, evidence and explicit classification, possibly null. [Boundary validation](contracts/intake.md) produces a `Completion` with the decoded object and optional token counters. Provider objects, model history and evaluation metadata stay outside persisted intake records.

## Local evaluation records

Store synthetic evidence under ignored `.evals/<run-id>/`. Use a safe local run name, exclusive creation and one writer per run. Keep immutable `manifest.json` and atomically replace `results.json` after each attempt or completed case. On interruption read the last intact snapshot. Never replace a terminal case. Keep these records independent of PostgreSQL.

| Record | Fields | Validation |
| --- | --- | --- |
| Run manifest | Format version, run ID, adapter, full Git SHA, dependency lock digest, requested Gemini model/version and API, suite digest and ordered IDs, prompt version and digest, context encoder and schema digests, model options, scorer version, limits, pacing and retry settings | Derive from the actual revision and effective settings. Refuse ambiguous provenance. Exclude environment dumps, paths and secrets. |
| Attempt | Case ID, sequence, initial/resumed session, elapsed and call milliseconds, reason code, returned model version and nullable prompt/candidate token counts | Append in order, including recovered transient failures. Keep unavailable counters null. No free-form exception fields. |
| Case outcome | Case ID, terminal pass or failure, mismatch categories and field names, unsupported fields, invalid-output code, measured elapsed time, associated attempt numbers and resumed flag | At most one terminal row per canonical ID. Score only against that case. A completed failure cannot be resumed. |
| Comparison row | Canonical ID, safe expectation labels, two outcome summaries or gaps, comparison status, difference reasons, measurements | Derived by joining against the full suite. No copied message text, quotes or provider payloads. |
| Check evidence | Migration SHA, check name, status, count where applicable, reason code and safe evidence reference | A failed check and a check without evidence are distinct. Require nonempty results for test passes. Keep the owner decision separate. |

### State and identity

- A case starts **missing**. An attempt can complete as **passed**, **discrepancy** or **invalid extraction**. The last two are failures. Quota, outage, timeout or interruption leaves the case missing with a reason and attempt history.
- A run is **complete** when all 25 distinct IDs have terminal outcomes, regardless of score. Missing cases make it **Incomplete**. Reject duplicate, foreign or contradictory evidence. Recompute totals from rows.
- Resume matches the same adapter, SHA, lock and effective conditions. Compare reported model versions when known, including across resumed sessions. Quarantine a changed version and leave affected evidence unmerged. Keep original outcomes intact.
- Across adapters, revisions and library identities identify the two sides. Compare shared evaluation conditions and model versions separately. The [comparison contract](contracts/comparison.md) defines how missing and incomparable pairs affect the summary.
