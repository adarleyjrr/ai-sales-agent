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

The following fields supplement the [001 canonical names](../001-conversational-intake/data-model.md#canonical-fields) for compatibility checks. The [version 1 types](../../src/ai_sales_agent/models.py) remain authoritative.

| Existing field | Constraint |
| --- | --- |
| `Conversation.asked_use` | Boolean, initially false. Records whether the optional intended-use question has already been asked. |
| `Fact.value` | Required nonblank text. |
| `Fact.classification` | Optional classification, default null. The stored type permits `restaurant`, `uniform` or `other`. The extraction rules below restrict which fields can supply each label. |

### Transition priority

1. Verify scope under the lock before replay. Replay skips extraction, writes and new sales actions.
2. For a new message under takeover or after confirmation, save history silently. Preserve the frozen lead. Authorized resume remains a separate audited command.
3. Otherwise validate the entire result, apply supported facts and retain questions before deciding. A change invalidates the old review. An explicit request for a person takes priority over review and approval.
4. Preserve [existing intake rules](../001-conversational-intake/spec.md#functional-requirements) for offers, paused intake, clarification limits, product choices, minimum answers, withdrawals and rejections. For an eligible correction from 40 to 60, present 60 for fresh approval. A same-turn approval cannot confirm the revision. With a request for a person, include 60 in the request and enter human mode instead.
5. Commit the turn, history, state and any request together. Invalid evidence, provider failure or deadline expiry leaves no partial update or reserved message ID.

## Transient model exchange

Keep the existing [model types and validation](../../src/ai_sales_agent/models.py), [field names](../../src/ai_sales_agent/policy.py), [Gemini schema](../../src/ai_sales_agent/adapters/gemini.py) and [completion port](../../src/ai_sales_agent/ports.py). These canonical names describe the existing [extraction boundary](contracts/intake.md#extractor). Provider objects, model history and evaluation metadata stay outside persisted intake records.

| Field | Constraint |
| --- | --- |
| `Context.text` | Required nonblank current customer message. |
| `Context.facts` | Public facts keyed by string with text, integer, boolean or null values. Defaults to an empty mapping. |
| `Context.unresolved` | List of disputed `TextField` names, initially empty. Quantity is tracked separately. |
| `Context.prompt` | Pending `Prompt` or null, default null. |
| `Context.threshold` | Positive integer, default 20. |
| `Context.recent` | Up to four ordered, aliased exchanges from this conversation. Defaults to an empty list. |
| `Extraction.changes` | Required list of changes, at most one per field. Omitted fields retain their state. |
| `Extraction.answer` | Required `yes`, `no` or `none`. Reject `yes` with rejection and `no` with approval. |
| `Extraction.intent` | Required `none`, `request_person`, `continue_intake`, `approve_summary` or `reject_summary`. |
| `Extraction.questions` | Required list of nonblank verbatim question spans from the current message. |
| `Change.field` | Required `FieldName`, either a text field or `quantity`. |
| `Change.op`, `Change.value` | Both required. Use `set` with nonblank text found in the evidence for text fields, `exact` or `estimate` with a nonnegative integer for quantity, and `clear` or `ambiguous` with null for either. |
| `Change.evidence` | Required nonblank verbatim span of the current message. A digits-only quantity span must match the proposed count. |
| `Change.classification` | Required in Gemini output, nullable. Only `set` may carry a label, with `uniform` or `other` for product and `restaurant` or `other` for business type. The domain type defaults to null. |
| `Completion.raw` | Required decoded object. Validate the entire extraction against the current context before applying changes. |
| `Completion.input_tokens`, `Completion.output_tokens` | Gemini prompt and candidate counts respectively. Each is an optional integer, default null. Preserve measured zeros. |

## Local evaluation records

Store synthetic runs under ignored `.evals/<run-id>/`, independent of PostgreSQL. Use a safe local run name, exclusive creation, one writer and an immutable `manifest.json`. Keep credentials, raw provider responses and exception text out of every record.

Checkpoint each operational failure by atomically replacing `results.json`, even when the next retry succeeds. When an attempt produces a terminal result, finish validation and scoring first. Write that attempt and its outcome in **one** atomic replacement. Recovery reads the last intact snapshot. A terminal attempt without its outcome, or the reverse, is inconsistent evidence.

### Canonical evaluation fields

| Fields | Meaning and constraints |
| --- | --- |
| `RunManifest.format_version`, `RunManifest.run_id`, `RunManifest.adapter`, `RunManifest.git_sha`, `RunManifest.lock_digest` | Identify the format, run, installed adapter, full commit SHA and dependency lock digest. Derive provenance from the checkout and reject ambiguous identity. |
| `RunManifest.requested_model_version`, `RunManifest.api`, `RunManifest.model_options` | Record the exact requested `GEMINI_MODEL` ID (including an alias), API version and effective generation settings. Exclude secrets, paths and environment dumps. |
| `RunManifest.suite_digest`, `RunManifest.ordered_ids`, `RunManifest.prompt_version`, `RunManifest.prompt_digest`, `RunManifest.context_encoder_digest`, `RunManifest.schema_digest`, `RunManifest.scorer_version` | Fingerprint the suite, its 25 unique IDs in fixture order, instructions, context encoding, output schema and scoring rules. |
| `RunManifest.limits`, `RunManifest.pacing`, `RunManifest.retry_settings` | Capture effective deadlines, pacing and retry policy. |
| `Attempt.case_id`, `Attempt.sequence`, `Attempt.session`, `Attempt.reason` | Append attempts in order for the canonical case. Mark initial or resumed session and use a safe outcome or failure code. |
| `Attempt.elapsed_ms`, `Attempt.call_ms`, `Attempt.prompt_tokens`, `Attempt.candidate_tokens` | Include completed pacing and retry waits in the following attempt’s elapsed time, once that attempt is saved. Record model call duration separately. Use null for unavailable measurements and preserve measured zeros. |
| `Attempt.returned_model_version` | Provider-reported version or null when unavailable. Informational only. |
| `CaseOutcome.case_id`, `CaseOutcome.status`, `CaseOutcome.elapsed_ms`, `CaseOutcome.attempt_numbers`, `CaseOutcome.resumed` | One terminal result at most per canonical ID. Record the status (passed, discrepancy or invalid extraction), associated attempts and whether the case resumed. Sum elapsed milliseconds for those checkpointed attempts across sessions, including the terminal attempt. Exclude downtime and uncheckpointed time. |
| `CaseOutcome.extraction`, `CaseOutcome.invalid_output` | Store the complete synthetic `Extraction` after full validation for passes and discrepancies, with a null error code. For invalid output store a null extraction and a safe validation code. |
| `CaseOutcome.mismatch`, `CaseOutcome.unsupported` | Preserve the scorer's mismatch categories, affected field names and unsupported fields for that case. |
| `ComparisonRow.case_id`, `ComparisonRow.expectation`, `ComparisonRow.baseline`, `ComparisonRow.replacement` | Join every canonical ID to safe expectation labels and two outcome summaries or gaps. Keep copied text, quotes and full extractions out of rows. |
| `ComparisonRow.status`, `ComparisonRow.difference_reasons`, `ComparisonRow.measurements` | Apply [pair precedence](contracts/comparison.md#compare), show reasons and version notices separately from the verdict, and label missing measurements. |
| `CheckEvidence.replacement_sha`, `CheckEvidence.checks` | Bind the unique check entries to the reviewed replacement revision. Keep owner acceptance separate. |
| `Check.name`, `Check.status`, `Check.count`, `Check.reason`, `Check.evidence` | Use the [checks JSON values](contracts/comparison.md#evidence-for-owner-review). A test pass needs a positive count. Distinguish failures from missing evidence and use a safe relative reference or null when unavailable. |

### State and identity

- A case starts **missing**. It remains missing while both the terminal attempt and outcome are absent. Reject either one alone as inconsistent before resumption or comparison. An attempt can complete as **passed**, **discrepancy** or **invalid extraction**. The last two are failures. Quota, outage, timeout or interruption leaves the case missing with a reason and attempt history.
- A run is **complete** when all 25 distinct IDs have terminal outcomes, regardless of score. Missing cases make it **Incomplete**. Reject duplicate, foreign or contradictory evidence. A complete run can still have an **Incomplete** comparison if its [scores cannot be verified](contracts/comparison.md#compare). This does not reopen terminal cases. Recompute totals from rows.
- Resume only missing cases with the same adapter, SHA, lock, requested model ID and effective settings. Keep all completed outcomes intact.
- Across adapters, revisions and library identities identify the two sides. Match the requested model ID and shared evaluation conditions. Flag changed or missing returned versions across sessions and runs without excluding results or changing the [comparison verdict](contracts/comparison.md#compare).
