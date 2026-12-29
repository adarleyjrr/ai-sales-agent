# Live evaluation and offline comparison

[Specification](../spec.md) · [Records](../data-model.md) · [Validation commands](../quickstart.md)

These are planned interfaces for the existing evaluation suite. The only live entry point is `make eval`. The comparison reads local evidence without model access.

## Capture and resume

- `EVAL_RUN_ID=<name> make eval` creates a new run under `.evals/<name>/`. Without a name, generate and print a fresh ID. Derive the adapter from the checked-out implementation. Refuse to overwrite an existing run.
- `EVAL_RUN_ID=<name> EVAL_RESUME=1 make eval` opens only that run. Require the original [manifest conditions](../data-model.md#local-evaluation-records), including the requested model ID and adapter revision, before sending requests. On mismatch, list differing safe fields and leave the run unchanged. Skip every terminal ID, even failures. Preserve interruption reasons and identify resumed cases.
- Checkpoint operational failures as they occur. Save a terminal attempt and its scored outcome together in one atomic update before advancing. After interruption, use the last intact snapshot. Resume only when both the terminal attempt and outcome are absent. Keep any earlier operational failures.
- For both adapters, save the complete validated synthetic extraction in local `results.json` even when it fails an expectation. This includes synthetic evidence spans and question text. For invalid output keep a safe failure code and no payload. Never save credentials, raw provider responses or exception text.
- Use the exact 25 unique IDs and order from [cases.json](../../../evals/cases.json). The planning SHA-256 of its bytes is `5fee63641feb358603a0a7dca96ba81a20afc26e1c22c2eae2e524da627b95bb`. Retain the [runner's](../../../evals/runner.py) context construction, expected values, forbidden assumptions, classifications, operations, signals, uncertainty checks and full-result validation. Do not edit cases to improve a score.
- Keep [EvaluationRequests](../../../evals/requests.py) sequential. Each attempt gets one client call with its own configured timeout. Space starts by at least `60 / EVAL_REQUESTS_PER_MINUTE` seconds when set. Each missing case gets one initial call per invocation and up to four retries for transient failures after 1, 2, 4 and 8 seconds plus up to one second of jitter, respecting pacing. An explicit resume restarts this allowance and backoff schedule. Append to the saved attempt history. Daily quota stops the run. Invalid output has no repair retry.
- Keep the live test's nonzero exit on incomplete or imperfect scores. Save reports even then. The direct baseline can be complete with discrepancies. Never replace it with the latest or best run.

## Compare

`python -m evals.report --baseline <name> --replacement <name> [--checks <file>]` reads the two run directories. Produce a sanitized Markdown report on stdout. Treat input as untrusted. Validate types, allowed labels, adapter roles, IDs and provenance. Report invalid or conflicting evidence without echoing raw input. Leave source records unchanged.

Check each side independently in this order before comparing results.

1. **Check structure.** Reject conflicting provenance and unpaired terminal records even if the scorer is unavailable. Identify the affected run or case. For invalid extraction, require a null extraction and a safe failure code. If both terminal records are absent, the case is missing even when earlier operational failures exist.

2. **Check availability.** If required provenance is missing, the original suite digest cannot be matched locally or the recorded scorer version is unavailable, mark the affected rows **Incomplete** with the reason. Skip replay for that side. Never substitute another suite or scorer.
3. **Verify scores.** For each remaining pass or discrepancy, rebuild the original case context, apply `validate_result` and rerun [`compare`](../../../evals/runner.py) offline. Check the stored status, mismatch categories and fields, and unsupported fields. If validation fails or any of these disagree, identify the case and reject the inconsistent evidence before counting. Never overwrite a saved score. Invalid extractions have no payload to replay.

Compare requested model IDs, API settings, case and context digests, instructions, output schema, generation options, effective timeouts, retries, pacing and scoring. Record revisions, lock digests and transport differences separately. Explicit text and the equivalent default are documented in [research](../research.md). Explain other differences and their effect. Evaluate these conditions once per run pair. A different requested model ID or another material change makes every pair with complete evidence **Incomparable**. Any evidence gap takes precedence for that row.

Flag changed or unavailable returned versions by affected case across attempts, resumed sessions and adapters. These are informational even when the requested ID is an alias. Keep the results, continue the run and apply normal comparison and regression rules. Unavailable token counts alone do not invalidate a score.

If the local `cases.json` is absent, start the report without loading the scorer. When both manifests agree on the same 25 validated, unique IDs in the same order, use them only as row labels. Mark expectations unavailable and both sides **Incomplete** with the reason. Never derive scores from those labels or trust saved scores without verification. Reject conflicting ID lists without printing untrusted input.

Generate one row per canonical ID, in fixture order. Show safe expectation labels, each observed outcome with affected fields, comparison status, resumption markers and available measurements. Use the validated extraction to distinguish observed signals such as explicit rejection versus no answer, even when the scorer reports identical mismatch fields. Compare exact values in memory. Render field names, operations, classifications, signal enums and match or mismatch labels. Keep messages, quotes, arbitrary values and full extractions out of reports, traces and logs.

| Pair, evaluated in order | Row status | Counting rule |
| --- | --- | --- |
| Either result is missing or unverifiable | Incomplete | Retain the other side’s verified result. Exclude the gap from pass, failure and regression counts. |
| Both outcomes exist but conditions differ materially | Incomparable | Count individual outcomes, exclude the pair from regression claims. |
| Pass → discrepancy or exhausted invalid output | Regression | Count one regression and show the failed expectation or validation category. |
| Failure → pass | Improved | Keep the original failure visible. |
| Both pass or both fail | Both passed or Both failed | Show each side's differences even if both fail. |

Flag incorrect acceptance for extra or forbidden claims and incorrect rejection for missed required claims. Label each wrong value with the field name and `value mismatch`. Omit both expected and observed field values. Show differences in operations, classifications, uncertainty and signals explicitly. A substitution can show both directions when supported by the scorer. Count a failed case once. Report invalid extraction separately from wrong interpretation. Preserve recovered and outstanding rate limits, outages, overload and timeouts as operational events.

For report totals, count verified outcomes as completed and group unverifiable outcomes with missing evidence, giving the reason for each. A saved outcome remains ineligible for resumption. Summarize completed, passed, failed and missing counts separately for each side, plus comparable pairs, regressions and incomparable IDs. Any gap makes the overall comparison **Incomplete**. Otherwise any incomparable pair makes it **Incomparable**. With matching conditions, report known regressions even when another case is missing. With materially different conditions, make no regression claims. Only 25 comparable completed pairs allow a suite-wide zero-regressions verdict.

## Evidence for owner review

The optional checks JSON object contains `replacement_sha` and `checks`, an array of unique entries. Each entry supplies `name` (intake, offline, sequences, privacy, trace, measurements, reproduction, evals or integration), `status` (passed, failed or missing evidence), `count` for tests, `reason` (verified, assertion, discrepancy, skipped, blocked, empty or unavailable) and `evidence` (a safe project-relative reference or null when unavailable). Reject stale claims. Omitted, empty, skipped or blocked checks show missing evidence with a reason. Derive live totals and targets from case records, never from manual flags.

Show separate rows for sole-adapter intake acceptance, offline checks and sequence invariants, baseline completeness, replacement 25/25, full comparability, zero regressions, privacy and trace review, measurements, reproducibility and Evals assessment. Record simulated dependencies and any integration results separately. Identify blockers. A successful report generation or an all-green table does not accept the migration.

- **Timing.** Sum each case’s checkpointed attempt durations across sessions. Count completed pacing and retry waits once, with the next saved attempt. An interruption can shorten reported elapsed time because the gap after the last checkpoint, including any partial wait and downtime, is excluded. Show model call time separately for each attempt. Use only matched measurements for deltas and give denominators. No speed or cost threshold.
- **Token deltas.** Compare Gemini prompt and candidate tokens from the terminal attempt only. Report retries separately. For each counter, include a case only when both terminal attempts supply that counter. Preserve measured zeros. A missing counter excludes only that metric for the case. Show each metric’s matched case count and mark a delta unavailable when its count is zero.
- **Trace.** During synthetic evaluation, collect a local case span with model-attempt and validation children using an in-memory OpenTelemetry exporter. Save an allowlisted projection as `trace.json` in the run directory. Keep only synthetic case ID, span relationships, attempt number, stage, elapsed time, safe outcome codes and available counters. Disable automatic content capture, exception recording, status descriptions and remote export. Inspect serialized spans, events, logs, reports and error paths for messages, credentials and provider content.
- **Pydantic Evals.** Use the same 25 IDs as named cases, looking up sanitized outcomes offline. Supply deterministic status and failure reasons from the authoritative scorer. Keep missing cases distinct. Compare the ease of locating the failing ID, expected field, reason and gap in both presentations. Use independent modified copies if needed, label them simulated and exclude their timings and scores from live evidence. Give a recommendation with examples.
