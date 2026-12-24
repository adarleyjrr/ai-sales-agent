# Validation guide for the implemented slice

These are implementation targets. The planning checkout has no intake endpoint, database migrations or live cases yet. Use Python 3.12, uv, Make and synthetic data. Run commands from the repository root.

## Offline gate

```sh
make setup
make format
make check
```

Require Ruff, BasedPyright and a nonempty pytest suite with sockets blocked, fake storage, scripted extraction and an in-process FastAPI client. No credentials required. Exercise the [service and HTTP contract](contracts/messages.md) against the same [transition rules](data-model.md).

| Scenario | Expected evidence |
| --- | --- |
| Story 1, SC-001 and SC-002 | Replay the handoff's André example. Verify five initial facts, unknown use, then kitchen and 60. Add a synthetic phone, withdraw it, attempt stale approval, restore it and confirm. A later 70 appears only in history. Separately reject a summary without details, answer “sim” and require a fresh review before approval. Assert every reply asks at most one question. |
| Story 2, SC-003 | Supply four required facts only. Check the exact minimum wording, yes with null count, withdrawal, estimate, 20 → 19, accept and decline in separate runs, then 19 → 20 after decline. Override to 30 with exact count required. Yes still needs a count. After 20, send “15 ou 25” and require the minimum question with null counts and no review or offer. Answer yes and require review. Separately give two unclear replies to the minimum question and require one sales request. After declining at 19, save a product question silently and resume at 20. Vary required fields and the clarification limit independently. |
| Story 3, SC-002 and SC-004 | Combine the final phone with a product question. Assert the exact sales choice, then branch to continue or immediate help. Combine the final phone with direct help and verify one updated request without review or reply. Check direct help, two failed city clarifications, optional ambiguity and takeover. Verify one request per escalation, none on decline, no automated reply until authorized resume and no normal readiness before approval. |
| SC-004 and SC-005 | Interleave IDs, restart the service over retained fake storage, replay old IDs after updates and use the same text with a new ID. Assert exact snapshots, ordered history and call counts. Inject timeout and invalid extraction separately, including an exact 15 with a positive answer to 20. Verify a clear correction from 50 to 15 succeeds. Compare all stored records before and after each failure. |
| SC-007 | Reject missing and bad tokens. Simulate a forwarding caller rejecting a different customer's known IDs before HTTP. Independently attempt a mismatched owner at intake. Assert no disclosed records, extraction calls or writes, including retries. |

Check [runtime limits](plan.md#runtime-limits) with a fake clock and stub SDK. Reject invalid configuration, bound retries and backoff, and verify rollback and successful retry with the same ID after timeout.

## HTTP and persistence smoke test

Follow the planned docs/homeserver.md to validate free ports, sync the dedicated config and migrations, start the loopback project, apply migrations and open the SSH tunnel. Configure DATABASE_URL, INTAKE_SERVICE_TOKEN, GEMINI_API_KEY and GEMINI_MODEL privately. The following smoke test uses live Gemini and can incur charges. Use a fresh synthetic UUID assigned to the test owner.

```sh
uv run --no-project python -m uvicorn ai_sales_agent.api:app --app-dir src --host 127.0.0.1
```

In another configured shell, keep the same ID for retries.

```sh
id=$(uuidgen)
curl --fail-with-body -sS "http://127.0.0.1:8000/conversations/$id/messages" \
  -H "Authorization: Bearer $INTAKE_SERVICE_TOKEN" \
  -H 'X-Customer-ID: synthetic-a' -H 'Content-Type: application/json' \
  -d '{"message_id":"m1","text":"Preciso de 20 uniformes."}'
```

Expect the [example response](contracts/messages.md) with the assigned ID and equivalent wording. Repeat with a second UUID, owner synthetic-b, the same m1 and an unknown quantity. Send distinct m2 answers to each pending question. Restart the app and normally stop/start the dedicated database preserving volumes. Reopen the tunnel. Verify both histories, pending prompts and leads against pre-restart snapshots. Replay m1 and check the original response and unchanged row counts.

Run the planned PostgreSQL integration suite against an isolated test database with fake extraction, separately from make check.

```sh
uv run --no-project python -m pytest -o addopts= integration/
```

Require simultaneous first-turn retries, distinct concurrent messages, lock timeout and retry for both messages and operator events, repeated escalation, rollback after injected write failure and owner mismatch. Check one extraction per committed duplicate pair, one request per escalation and no partial records. Require a dedicated TEST_DATABASE_URL and refuse the application database.

## Live evaluation (SC-006)

```sh
make eval
```

Require seven completed [source cases](handoff.md#live-extraction-evaluations) covering fifty uniforms, approximate aprons, city versus destination, 50 to 15, unknown count, restaurant without inferred use and name correction. Inspect the [evaluation report fields](contracts/extraction.md). Record counts, discrepancies, regressions, latency, usage and simulated dependencies. Missing credentials, skipped cases or an empty suite leave verification open. Keep raw data and secrets out of evidence.
