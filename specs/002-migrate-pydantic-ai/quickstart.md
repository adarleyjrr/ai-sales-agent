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

Inspect `.evals/direct-002/manifest.json` and `results.json`. Confirm the SHA, model version, fixture and configuration fingerprints, and 25 distinct outcomes. Preserve failures even if the command exits nonzero. If interrupted, resolve availability and use the original revision and conditions.

```sh
EVAL_RUN_ID=direct-002 EVAL_RESUME=1 make eval
```

Expect requests only for missing IDs. If matching conditions cannot be restored, retain the run and report the gap. Never fill it from a different revision or substitute an earlier historical score.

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
| Limits and validation · SC-002 | Exercise blocked, multiple, truncated, mixed and duplicate-key responses, conflicts, missing classification, continuation, transient errors, stalls, queueing and expiry during validation. Count actual sends. Confirm no late writes or excess retries. |
| Reporting · SC-003/004 | Use separate temporary copies of a complete synthetic pair. Omit one baseline result in one copy. Expect 24/25 baseline, 25/25 replacement, Incomplete and no extra failure. In another, turn one matched pass into a discrepancy. Expect the failed expectation and one regression. Repeat with invalid extraction and verify it cannot resume. Check originals are unchanged. |
| Interruption and privacy · SC-003/004 | Simulate rate limiting after 24 passes. Resume only the last case. Vary the revision or settings and expect no calls or merge. Check missing usage, per-case gaps, simultaneous regression and gap, and sentinel values in logs, traces, errors and reports. |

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

Verify all 25 rows, separate totals, failed expectations, gaps, comparability reasons, resumed IDs, timing and token coverage. Review the offline Pydantic Evals comparison and its recommendation. Record the SHA pair, commands, settings, sanitized evidence and blockers for the owner. Acceptance requires owner review even when both live targets are met.

To reproduce later, use clean checkouts of the two full SHAs from the manifests, each with its own locked setup and matching private configuration. Repeat the corresponding live command with fresh run IDs. Bring copies of the two sanitized run directories together under the replacement checkout's `.evals/` and compare by those names. To reproduce only the original report, use the saved evidence and the replacement revision offline. Fresh live outcomes can vary.
