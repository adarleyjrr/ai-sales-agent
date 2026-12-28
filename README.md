# ai-sales-agent

Internal Brazilian Portuguese order intake. The forwarding service authenticates customers, verifies their conversation assignments on every attempt and deduplicates deliveries. Suppress queued replies during takeover. See the [message contract](specs/001-conversational-intake/contracts/messages.md).

## Development

Install uv and run `make setup` initially and after dependency changes. It verifies the Python 3.12 lock and syncs .venv. After editing exact pins regenerate it with

```sh
uv pip compile --python-version 3.12 --universal requirements/runtime.txt requirements/dev.txt --no-header -o requirements/locked.txt
```

- `make format` fixes lint and formats Python.
- `make check` runs Ruff, BasedPyright and offline tests with network sockets blocked (asyncio uses a local Unix socket pair).
- `make integration` runs the PostgreSQL tests against `intake_test` through an SSH tunnel. It reads INTAKE_SSH_HOST, an isolated TEST_DATABASE_URL and a separate DATABASE_URL from private .env. See [database setup](docs/homeserver.md).
- `make eval` reads private .env and runs the synthetic Gemini cases in `evals/cases.json` with network access. Provider charges may apply.

Set `EVAL_REQUESTS_PER_MINUTE=12` in the private `.env` to space evaluation attempts at least five seconds apart within a run. Use a positive integer or omit the setting to disable pacing. Each attempt has its own `GEMINI_TIMEOUT_SECONDS` budget. Evaluations retry transient failures after 1, 2, 4 and 8 seconds plus up to one second of jitter, waiting longer if pacing requires it. The service's `GEMINI_MAX_ATTEMPTS` setting applies only to the service.

### Evaluation runs

`make eval` needs a clean committed revision and writes `.evals/<run>/`. The folder is ignored by Git.

```sh
EVAL_RUN_ID=<name> make eval                 # new run, never overwrites
EVAL_RUN_ID=<name> EVAL_RESUME=1 make eval   # only the cases without a result
```

Without a name, a fresh ID is printed. A resume requires the revision, dependency lock, requested model and settings of the original run, and otherwise sends nothing. Saved failures are never retried. A daily quota error stops the run, so resume it once the quota resets.

- `manifest.json` records the revision, lock, model and settings.
- `results.json` holds every attempt and complete extractions of the synthetic cases, including quoted text. Keep it local.
- `trace.json` holds case, attempt and validation timings, outcome codes and token counts, without content.

### Compare two runs offline

```sh
PYTHONPATH=src .venv/bin/python -m evals.report --baseline <direct run> --replacement <pydantic run>
```

The report makes no model calls and changes no files. It verifies saved scores against the original cases and scorer, then prints Markdown without messages, quotes or field values. Save it with `> .evals/comparison.md`. Exit code 2 means the evidence was rejected. Exit code 0 means only that a report was produced.

- `--checks <file>` adds [reviewer checks](specs/002-migrate-pydantic-ai/contracts/comparison.md#evidence-for-owner-review).
- `--evals` adds the same outcomes as a Pydantic Evals table.
- `--simulated` labels modified copies and withholds the live targets.

Read the two targets separately. **Replacement 25/25** asks whether every case passed. **Zero regressions** asks whether any case that passed in the baseline now fails, and needs 25 comparable pairs. A missing result is a gap, not a failure. Neither target accepts the migration, which remains the release owner's decision.

Only the requested model ID (`GEMINI_MODEL`) decides whether the models match. The returned version can change behind an alias or be absent, so differences are shown as notices. Other differing conditions, such as prompt, schema, timeout or pacing, make the pairs incomparable.

Two adapter differences do not affect comparability:

- The replacement asks for text output explicitly. That is Gemini's default, which the direct adapter relied on.
- The direct adapter kept one synchronous client. The replacement opens an asynchronous client for each attempt, so its call time includes setup and a new connection. Consider this when reading time differences.

To repeat both live runs, check out each `git_sha` from the manifests in its own clean checkout. Run `make setup` there, use the same private model, timeout and pacing settings, and choose fresh run IDs. Bring both run folders under `.evals/` in the replacement checkout to compare them. Fresh results can vary. To reproduce an original report, use its saved folders at the replacement revision.

For live use supply GEMINI_API_KEY and an explicit GEMINI_MODEL privately. The service also needs DATABASE_URL and INTAKE_SERVICE_TOKEN. Use positive integers for GEMINI_TIMEOUT_SECONDS (10 total), GEMINI_MAX_ATTEMPTS (1 including first), INTAKE_LOCK_TIMEOUT_SECONDS (2) and INTAKE_TIMEOUT_SECONDS (20 for the entire message or operator command, including database work and extraction). The shorter remaining limit applies at each step. Retry an unavailable operation with the original ID. Start behind a protected tunnel with
`uv run --no-project --env-file .env python -m uvicorn ai_sales_agent.api:app --app-dir src --host 127.0.0.1 --no-access-log`. Never expose the endpoint publicly.

Apply both migrations before using the database. The second migration synchronizes existing request snapshots with the resolution flag and keeps them consistent on resume. It preserves the application role’s column-level update grant.

Override Portuguese wording with `QualificationPolicy.templates`. Overrides must preserve each default’s placeholders and question count. The policy version includes the selected wording.

## Repository layout

- `requirements/` separates runtime dependencies from development tools.
- `docs/` holds application-specific documentation.

- `src/ai_sales_agent/` holds application code and integrations.
- `tests/` holds deterministic software checks with fake services.
- `evals/` holds synthetic conversations, retrieval examples and model evaluation procedures.
- `specs/` holds numbered Spec Kit features. Each vault-backed feature keeps its original brief and evidence alongside the spec.
- The [shared lifecycle guide](../agent-workflows/workflows/feature/README.md) and [template](../agent-workflows/workflows/feature/handoff-template.md) live in the sibling checkout.
- [Constitution](.specify/memory/constitution.md) sets engineering rules. Spec Kit manages the rest of `.specify/` and the `speckit-*` skills for Codex (`.agents/skills/`) and Claude Code (`.claude/skills/`).

## Starting a feature

Keep a trusted checkout of agent-workflows beside this repository. The three feature links under `.agents/skills/` resolve there. The shared skills must also be available in the vault for vault-side invocation.

Use `$feature-draft` in the vault. After review and commit, `$feature-start` creates the spec and synchronizes the brief. Review before implementation. Use `$feature-closeout` to pause or verify, and `$feature-start` to resume. See [agent instructions](AGENTS.md).

The Spec Kit stages run in either agent. Use `$speckit-plan` in Codex or `/speckit-plan` in Claude Code, and likewise for the other `speckit-*` skills. Both share `.specify/` and `specs/`, so work on a feature with one agent at a time. The `feature-*` skills are currently linked for Codex only.

Each numbered spec keeps a synchronized handoff.md and immutable source.json. Verification belongs in the closure section. Link separate reports only when useful. Never include client identifiers, private conversations or credentials.
