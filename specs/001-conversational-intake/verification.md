# Conversational intake implementation evidence

Reviewed 2026-12-20 against the [specification](spec.md) and [seven source examples](handoff.md). This records implementation checks only. Delivery review and pilot approval remain separate.

## Gates

- Python 3.12, `make setup`, `make format` and `make check` passed. Ruff and BasedPyright reported no errors. All 83 offline tests passed. The in-process HTTP client uses asyncio's Unix socket pair. Network sockets were blocked. Extraction, forwarding, operator identities and storage were simulated.
- One separate PostgreSQL integration test passed against the isolated development test database. It used real transactions, advisory locks and concurrent connections with scripted extraction. The test simulated a failed write and a lost commit acknowledgement through replay.
- Live HTTP checks used local Uvicorn, Gemini and the dedicated Supabase database over SSH. The forwarding caller was simulated. No external sales action was performed.
- Live `make eval` passed all seven cases twice with prompt intake-2. The first complete run established the baseline. The comparison had zero regressions, discrepancies or unsupported assumptions. No required checks were skipped or blocked.

## Acceptance evidence

| Criterion | Observed result |
| --- | --- |
| SC-001 | The review tests preserved unrelated details through 50 → 60, phone withdrawal and restoration. A post-confirmation 70 appeared only in history. |
| SC-002 | Eligible leads reached immediate review or review on continuing after a product question. Rejection required a fresh summary. Direct help on the final phone suppressed review. Only confirmed leads were ready. |
| SC-003 | Quantity tests covered unknown, estimate, threshold acknowledgment without a count, 20 → 19 → 20, dispute, withdrawal and the exact 30 override. |
| SC-004 | Replayed escalations created one request each. Declines created none. Tests covered independent IDs, per-field limits, operator suppression and resume. Real concurrent duplicates performed one extraction. |
| SC-005 | Two synthetic owners retained distinct two-turn conversations, each with four ordered messages. State, pending prompts, lead snapshots, original responses and row counts matched across app and database restart. Scripted failures left records unchanged. |
| SC-006 | The comparison below covered every handoff case, including uncertainty and prohibited inferences. |
| SC-007 | Missing or invalid credentials failed before processing. The simulated forwarder blocked foreign assignments before HTTP. Intake rejected wrong owners before replay in memory and PostgreSQL. |

## Live comparison

Model `gemini-3.1-flash-lite`, prompt `intake-2`. Durations cover extraction and validation. Tokens are provider-reported input and candidate output.

| Case | Result | ms | Input | Output |
| --- | --- | ---: | ---: | ---: |
| uniforms | 50 and product | 803 | 428 | 121 |
| aprons | Approximate 30, product and use | 822 | 429 | 164 |
| destination | Separate city and destination | 537 | 431 | 55 |
| count-correction | Replaced 50 with 15 | 645 | 436 | 80 |
| unknown | No invented count | 673 | 427 | 19 |
| restaurant | Business only, no inferred use | 886 | 425 | 41 |
| name-correction | Corrected name | 822 | 433 | 78 |
| Total | 7 passed | 5188 | 3009 | 558 |

Earlier intake-1 evaluation passed five cases, omitted the uniforms product and returned an invalid extraction for aprons. The revised prompt and schema distinguish product, count, evidence and use. During HTTP testing, intermittent 503 responses and an invalid minimum extraction (502) required new attempts. Strict validation remained enabled. The successful runs demonstrate recovery and persistence. They do not establish provider availability.

Confirm required fields, threshold, exactness, below-minimum action and clarification limit before a pilot.
