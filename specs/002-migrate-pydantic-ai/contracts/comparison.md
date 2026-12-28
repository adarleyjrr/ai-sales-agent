# Live evaluation and offline comparison

[Specification](../spec.md) · [Records](../data-model.md) · [Validation commands](../quickstart.md)

These are planned interfaces for the existing evaluation suite. The only live entry point is `make eval`. The comparison reads local evidence without model access.

## Capture and resume

- `EVAL_RUN_ID=<name> make eval` creates a new run under `.evals/<name>/`. Without a name, generate and print a fresh ID. Derive the adapter from the checked-out implementation. Refuse to overwrite an existing run.
- `EVAL_RUN_ID=<name> EVAL_RESUME=1 make eval` opens only that run. Require the original [manifest conditions](../data-model.md#local-evaluation-records) and adapter revision before sending requests. On mismatch, list differing safe fields and leave the run unchanged. Skip every terminal ID, even failures. Preserve interruption reasons, identify resumed cases and checkpoint each outcome before advancing.
- Use the exact 25 unique IDs and order from [cases.json](../../../evals/cases.json). The planning SHA-256 of its bytes is `5fee63641feb358603a0a7dca96ba81a20afc26e1c22c2eae2e524da627b95bb`. Retain the [runner's](../../../evals/runner.py) context construction, expected values, forbidden assumptions, classifications, operations, signals, uncertainty checks and full-result validation. Do not edit cases to improve a score.
- Keep [EvaluationRequests](../../../evals/requests.py) sequential. Each attempt gets one client call with its own configured timeout. Space starts by at least `60 / EVAL_REQUESTS_PER_MINUTE` seconds when set. Retry transient failures up to four times after 1, 2, 4 and 8 seconds plus up to one second of jitter, respecting pacing. Daily quota stops the run. Invalid output has no repair retry. A missing result can be resumed separately.
- Keep the live test's nonzero exit on incomplete or imperfect scores. Save reports even then. The direct baseline can be complete with discrepancies. Never replace it with the latest or best run.

## Compare

`python -m evals.report --baseline <name> --replacement <name> [--checks <file>]` reads the two run directories. Produce a sanitized Markdown report on stdout. Treat input as untrusted. Validate types, allowed labels, adapter roles, IDs and provenance. Report invalid or conflicting evidence without echoing raw input. Leave source records unchanged.

Compare requested and returned model versions, API settings, case and context digests, instructions, output schema, generation options, effective timeouts, retries, pacing and scoring. Record revisions, lock digests and transport differences separately. Explicit text and the equivalent default are documented in [research](../research.md). Explain other differences and their effect. A changed material condition makes affected results **Incomparable**. Missing required provenance makes them **Incomplete**. A model alias alone cannot establish equal versions if the resolved version is unknown. Unavailable token counts alone do not invalidate a score.

Generate one row per canonical ID, in fixture order. Show safe expectation labels, each observed outcome with affected fields, comparison status, resumption markers and available measurements. Compare exact values in memory. Render field names, operations, classifications, signal enums and match or mismatch labels. Never include quoted text or arbitrary values.

| Pair, evaluated in order | Row status | Counting rule |
| --- | --- | --- |
| Either side lacks terminal evidence or required provenance | Incomplete | Retain the other side's own result. The gap adds no failure or regression. |
| Both outcomes exist but conditions differ materially | Incomparable | Count individual outcomes, exclude the pair from regression claims. |
| Pass → discrepancy or exhausted invalid output | Regression | Count one regression and show the failed expectation or validation category. |
| Failure → pass | Improved | Keep the original failure visible. |
| Both pass or both fail | Both passed or Both failed | Show each side's differences even if both fail. |

Flag incorrect acceptance for extra or forbidden claims and incorrect rejection for missed required claims. Show wrong values, operations, classifications, uncertainty and signals explicitly. A substitution can show both directions when supported by the scorer. Count a failed case once. Report invalid extraction separately from wrong interpretation. Preserve recovered and outstanding rate limits, outages, overload and timeouts as operational events.

Summarize completed, passed, failed and missing counts separately for each side, plus comparable pairs, regressions and incomparable IDs. Any gap makes the overall comparison **Incomplete**. Otherwise any incomparable pair makes it **Incomparable**. Always flag known regressions on comparable pairs. Only 25 comparable completed pairs allow a suite-wide zero-regressions verdict.

## Evidence for owner review

The optional checks JSON object contains `replacement_sha` and `checks`, an array of unique entries. Each entry supplies `name` (intake, offline, sequences, privacy, trace, measurements, reproduction, evals or integration), `status` (passed, failed or missing evidence), `count` for tests, `reason` (verified, assertion, discrepancy, skipped, blocked, empty or unavailable) and `evidence` (a safe project-relative reference or null when unavailable). Reject stale claims. Omitted, empty, skipped or blocked checks show missing evidence with a reason. Derive live totals and targets from case records, never from manual flags.

Show separate rows for sole-adapter intake acceptance, offline checks and sequence invariants, baseline completeness, replacement 25/25, full comparability, zero regressions, privacy and trace review, measurements, reproducibility and Evals assessment. Record simulated dependencies and any integration results separately. Identify blockers. A successful report generation or an all-green table does not accept the migration.

- **Timing and usage.** Show per-case elapsed milliseconds including waits and retries, and per-attempt model call time separately. Report Gemini prompt and candidate tokens with matching definitions. Mark absent values unavailable. Use only matched measurements for deltas and give denominators. No speed or cost threshold.
- **Trace.** During synthetic evaluation, collect a local case span with model-attempt and validation children using an in-memory OpenTelemetry exporter. Save an allowlisted projection as `trace.json` in the run directory. Keep only synthetic case ID, span relationships, attempt number, stage, elapsed time, safe outcome codes and available counters. Disable automatic content capture, exception recording, status descriptions and remote export. Inspect serialized spans, events, logs, reports and error paths for messages, credentials and provider content.
- **Pydantic Evals.** Use the same 25 IDs as named cases, looking up sanitized outcomes offline. Supply deterministic status and failure reasons from the authoritative scorer. Keep missing cases distinct. Compare the ease of locating the failing ID, expected field, reason and gap in both presentations. Use independent modified copies if needed, label them simulated and exclude their timings and scores from live evidence. Give a recommendation with examples.
