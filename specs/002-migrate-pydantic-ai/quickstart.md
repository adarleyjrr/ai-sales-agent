# Validate the intake migration

Use this guide during implementation. The named run controls, report command and new test modules below are planned additions. The [intake](contracts/intake.md) and [comparison](contracts/comparison.md) contracts define the expected results.

## 1. Prepare a reproducible direct baseline

Use uv, Python 3.12 and the repository root on `feat/pydantic-migration`. Collect the baseline at the reviewed revision that adds evidence capture while the direct SDK is still the sole extractor. Record its full SHA. Do not collect from an unrecorded working tree.

```sh
git branch --show-current
git status --short
git rev-parse HEAD
make setup
make check
```

The offline suite must run without credentials or network. During development, run the focused test first and observe the intended failure, then rerun after the change. After Python edits run `make format` and `make check`. Repeat setup after dependency changes.

For live calls configure a private `.env` with `GEMINI_API_KEY`, explicit `GEMINI_MODEL`, the matching [timeout and pacing settings](../../README.md#development) and no run selectors. Charges may apply. Keep both revisions on identical settings. Capture the same 25 cases before removing the direct adapter.

```sh
EVAL_RUN_ID=direct-002 make eval
```

Inspect `.evals/direct-002/manifest.json` and `results.json`. Confirm the SHA, requested model ID, fixture and configuration fingerprints, and 25 distinct outcomes. Check that passes and discrepancies retain full validated synthetic extractions locally. Invalid extractions retain a safe failure code without the payload. Preserve failures even if the command exits nonzero. If interrupted, resolve availability and use the original revision and conditions.

```sh
EVAL_RUN_ID=direct-002 EVAL_RESUME=1 make eval
```

Expect requests only for missing IDs. If matching conditions cannot be restored, retain the run and report the gap. Never fill it from a different revision or substitute an earlier historical score. A changed or unavailable returned version only adds a notice when the requested model ID and other settings match.

## 2. Verify the replacement offline

At the recorded replacement revision, rerun setup and record its SHA. Check that both FastAPI startup and live evaluation instantiate the sole Pydantic AI adapter. Debugging a failed test must not select another adapter.

```sh
git rev-parse HEAD
make setup
.venv/bin/python -m pytest -q tests/test_review.py tests/test_escalation.py tests/test_turns.py tests/test_operator.py tests/test_api.py tests/test_forwarder.py
.venv/bin/python -m pytest -q tests/test_gemini.py tests/test_extraction.py tests/test_migration.py
.venv/bin/python -m pytest -q tests/test_evaluation.py tests/test_eval_requests.py tests/test_comparison.py
make check
```

Require nonempty results. Distinguish simulated storage and controlled outputs from tests that use the real Pydantic AI stack with a mocked Gemini HTTP transport.

| Scenario | Expected evidence |
| --- | --- |
| US1 · SC-001 | Reload a saved 40-piece review. Correct to 60 and approve together. Observe a new summary, unchanged unrelated facts and no confirmation or request. Approve separately, replay the same ID and verify one confirmation and identical response. |
| US2 · SC-001/002 | Supply the last detail plus a request for a person. Repeat with a 40-to-60 correction plus the request. Assert one updated request, no approval and null reply. Replay creates nothing. New messages stay silent until authorized resume. |
| Isolation and atomicity · SC-002 | Interleave owners. Try a foreign replay and a result mixing supported 60 with phone evidence found only in another conversation. Verify denial or whole-result rejection, unchanged records and no disclosure. Retry safely. |
| Limits and validation · SC-002 | Expire the operation while reading history and verify zero sends at the simulated HTTP transport. Exercise blocked, multiple, truncated, mixed and duplicate-key responses, conflicts, missing classification, continuation, transient errors, stalls, queueing and expiry during validation. Confirm no late writes or excess retries. |
| Reporting · SC-003/004 | Start with two complete passing runs. In one copy remove both the terminal attempt and outcome of one baseline case. Expect 24/25 baseline, 25/25 replacement, **Incomplete** and no extra failure or regression. In two more copies remove only the attempt or only the outcome. Expect each partial record to be rejected as inconsistent during comparison and before any resume request. |
| Regressions · SC-003/004 | In separate copies change a comparable replacement pass to a value discrepancy and to invalid extraction. Update the extraction, score and terminal attempt together for each outcome. Expect one explained regression per copy. Verify the discrepancy shows the field name and `value mismatch` without either value. Neither failure can resume. Check originals are unchanged. |
| Recovery · SC-003 | Interrupt the atomic save before and after replacement. Recover either the previous snapshot or both the terminal attempt and outcome. Never resend a saved failure. After a rate limit at 24 passes, resume only case 25. |
| Retry allowance · SC-003 | Interrupt a missing case after three transient failures. Explicitly resume and simulate continuing transient failures. Expect five more calls at most, with the delay schedule restarting at 1 s plus jitter. Keep all eight attempts if retries are exhausted. |
| Interrupted wait · SC-003/004 | With a controlled clock, checkpoint a transient failure after 2 s. Interrupt the retry wait after 0.5 s and resume the next day. If saved attempts after resumption total 3 s including completed waits, expect 5 s elapsed. Exclude the partial wait and downtime. |
| Unavailable evidence · SC-003 | Start with two passing runs. In separate copies omit the baseline commit SHA, simulate an unavailable baseline suite or simulate an unavailable baseline scorer. Keep replacement verification available. Expect **Incomplete** with a reason, 25 baseline evidence gaps, 25 verified replacement passes and no regression claim. A saved case cannot resume. With the scorer unavailable, also remove only one terminal outcome and expect rejection for inconsistent evidence. |
| Absent fixture · SC-003 | Start the report in an isolated copy without `evals/cases.json`. With matching validated manifests, expect 25 rows in manifest order, unavailable expectations, 25 evidence gaps on each side and **Incomplete** overall. No score or regression claims. |
| Terminal usage · SC-004 | Compare two cases. In the first, one side retries and then reports zero candidate tokens. Both terminal attempts supply both counters. In the second, only the replacement’s terminal prompt count is missing. Expect one matched prompt pair and two candidate pairs. Exclude earlier attempts from both deltas. |
| Score integrity · SC-003 | In a passing copy of `approve-summary`, replace only the saved extraction with the valid rejection from T004. Leave the terminal attempt and passing score intact. Expect a sanitized inconsistency identifying the case before counting results. |
| Comparison precedence · SC-003 | With matching conditions, remove one baseline result (both terminal records) and keep a regression on another case. Expect **Incomplete** with one regression. Separately compare different requested model IDs. Expect **Incomparable** for all 25 pairs. Remove one baseline result and expect **Incomplete** overall with 24 incomparable pairs. Neither mismatched run comparison supports a regression claim. |
| Model identity · SC-003 | Change the requested ID, revision or settings and expect resume to send nothing and leave the run intact. Vary or omit only the returned version and expect a notice with unchanged comparison and regression counts. |
| Diagnostics and privacy · SC-003/004 | Confirm the offline report distinguishes explicit rejection from absent signals with identical mismatch fields. Check missing usage, per-case gaps and a simultaneous regression and gap. Verify synthetic text stays out of logs, traces, errors and reports. Check all artifacts for credentials and raw responses. |

For PostgreSQL acceptance use [database setup](../../docs/homeserver.md) and `make integration` only with `TEST_DATABASE_URL` targeting `intake_test`, distinct from development. Report real PostgreSQL and scripted extraction separately. No storage changes or migrations are planned. Record any skipped or blocked check and its reason.

## 3. Collect and compare live outcomes

```sh
EVAL_RUN_ID=pydantic-002 make eval
```

If interrupted, use `EVAL_RUN_ID=pydantic-002 EVAL_RESUME=1 make eval` under matching conditions. Keep completed failures. Review `.evals/pydantic-002/trace.json` and measurement availability. The first report below must flag missing checks. Before the second command, record the actual check outcomes in `.evals/checks.json` using the [report contract](contracts/comparison.md#evidence-for-owner-review).

```sh
PYTHONPATH=src .venv/bin/python -m evals.report --baseline direct-002 --replacement pydantic-002
PYTHONPATH=src .venv/bin/python -m evals.report --baseline direct-002 --replacement pydantic-002 --checks .evals/checks.json > .evals/comparison.md
```

Verify all 25 rows, separate totals, failed expectations, gaps, comparability reasons, returned-version notices, resumed IDs, timing and token coverage. Review the offline Pydantic Evals comparison and its recommendation. Record the SHA pair, commands, settings, sanitized evidence and blockers for the owner. Acceptance requires owner review even when both live targets are met.

To reproduce later, use clean checkouts of the two full SHAs from the manifests, each with its own locked setup and matching private configuration. Repeat the corresponding live command with fresh run IDs. Bring local copies of the two synthetic run directories together under the replacement checkout's ignored `.evals/` and compare by those names. To reproduce only the original report, use the saved evidence and the replacement revision offline. Fresh live outcomes can vary.
