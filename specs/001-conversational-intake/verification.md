# Conversational intake implementation evidence

Reviewed 2026-12-20 against the [specification](spec.md) and [seven source examples](handoff.md). This records implementation checks only. Delivery review and pilot approval remain separate.

## Gates

- Python 3.12, `make setup`, `make format` and `make check` passed. Ruff and BasedPyright reported no errors. All 83 offline tests passed. The in-process HTTP client uses asyncio's Unix socket pair. Network sockets were blocked. Extraction, forwarding, operator identities and storage were simulated.
- One separate PostgreSQL integration test passed against the isolated development test database. It used real transactions, advisory locks and concurrent connections with scripted extraction. The test simulated a failed write and a lost commit acknowledgement through replay.
- Live HTTP checks used local Uvicorn, Gemini and the dedicated Supabase database over SSH. The forwarding caller was simulated. No external sales action was performed.
- Live `make eval` passed all seven cases twice with prompt intake-2. The first complete run established the baseline. The comparison had zero regressions, discrepancies or unsupported assumptions. No required checks were skipped or blocked.

## Acceptance evidence

| Criterion | Observed result                                                                                                                                                                                                                                              |
| --------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| SC-001    | The review tests preserved unrelated details through 50 → 60, phone withdrawal and restoration. A post-confirmation 70 appeared only in history.                                                                                                             |
| SC-002    | Eligible leads reached immediate review or review on continuing after a product question. Rejection required a fresh summary. Direct help on the final phone suppressed review. Only confirmed leads were ready.                                             |
| SC-003    | Quantity tests covered unknown, estimate, threshold acknowledgment without a count, 20 → 19 → 20, dispute, withdrawal and the exact 30 override.                                                                                                             |
| SC-004    | Replayed escalations created one request each. Declines created none. Tests covered independent IDs, per-field limits, operator suppression and resume. Real concurrent duplicates performed one extraction.                                                 |
| SC-005    | Two synthetic owners retained distinct two-turn conversations, each with four ordered messages. State, pending prompts, lead snapshots, original responses and row counts matched across app and database restart. Scripted failures left records unchanged. |
| SC-006    | The comparison below covered every handoff case, including uncertainty and prohibited inferences.                                                                                                                                                            |
| SC-007    | Missing or invalid credentials failed before processing. The simulated forwarder blocked foreign assignments before HTTP. Intake rejected wrong owners before replay in memory and PostgreSQL.                                                               |

## Live comparison

Model `gemini-3.1-flash-lite`, prompt `intake-2`. Durations cover extraction and validation. Tokens are provider-reported input and candidate output.

| Case             | Result                          |   ms | Input | Output |
| ---------------- | ------------------------------- | ---: | ----: | -----: |
| uniforms         | 50 and product                  |  803 |   428 |    121 |
| aprons           | Approximate 30, product and use |  822 |   429 |    164 |
| destination      | Separate city and destination   |  537 |   431 |     55 |
| count-correction | Replaced 50 with 15             |  645 |   436 |     80 |
| unknown          | No invented count               |  673 |   427 |     19 |
| restaurant       | Business only, no inferred use  |  886 |   425 |     41 |
| name-correction  | Corrected name                  |  822 |   433 |     78 |
| Total            | 7 passed                        | 5188 |  3009 |    558 |

Earlier intake-1 evaluation passed five cases, omitted the uniforms product and returned an invalid extraction for aprons. The revised prompt and schema distinguish product, count, evidence and use. During HTTP testing, intermittent 503 responses and an invalid minimum extraction (502) required new attempts. Strict validation remained enabled. The successful runs demonstrate recovery and persistence. They do not establish provider availability.

Confirm required fields, threshold, exactness, below-minimum action and clarification limit before a pilot.

## Phase 7 implementation checks, 2026-12-23

- T050–T053 moved language interpretation into Gemini, tied classifications to fact evidence, rejected duplicate JSON keys and added schema and configuration fingerprints. Controlled tests covered conflicting keys, rollback and retry. The live suite added Portuguese number words above 100, alternatives, a final exact correction and positive and negative business/product contexts.
- T054 bounded each operation to 20 seconds by default, including database setup, lock, extraction and commit. Tests stalled message and operator reads and writes with PostgreSQL sleep, verified rollback and retried the original IDs.
- T055–T060 covered minimum corrections in both directions, independent acknowledgment with estimates, mixed offer answers and questions, policy refresh while paused, interrupted corrections and versioned wording overrides.
- T061 synchronized serialized request resolution with the relational flag using a migration. It repaired one inconsistent synthetic row. Resume, replay and a subsequent escalation produced one resolved and one open request.
- Python 3.12.4 setup, formatting, lint, type checks and 106 offline tests passed. Five integration tests passed on temporary local PostgreSQL 16.2 under the application role with scripted extraction. The development tunnel was closed. No shared database changes, deployment or repeat of the earlier HTTP restart smoke test.
- Live Gemini 3.1 Flash Lite passed 12/12 with prompt intake-5, schema fingerprint prefix ec0f4ce26460 and configuration prefix 091ddaac3f77. The comparison against the previous complete run on the expanded suite showed zero regressions, discrepancies or unsupported assumptions. Total elapsed time was 46,205 ms with 7,776 reported input and 1,063 candidate tokens. Earlier runs missed classifications, added a generic product or unsupported minimum, or were incomplete due to provider unavailability. The successful evaluation allowed six attempts and 20 seconds per case. Runtime extraction defaults remain one attempt and 10 seconds.

## Phase 8 implementation checks, 2026-12-23

- T062–T063 (SC-003, SC-005) verified that Gemini rejects omitted nullable keys and accepts explicit nulls. A quantity withdrawal or dispute conflicts with either an explicit minimum statement or a yes/no answer to the current minimum prompt. Controlled failures preserved all records and allowed same-ID retries. Compatible estimates and answers to unrelated prompts remained valid.
- T064–T065 (SC-002, SC-005) covered rejection after a change to the clarification limit or minimum, blocked stale approval and required separate approval of a fresh review. Continuing after a product question used the current correction wording. Replay preserved the original wording.
- T066–T067 (SC-004, SC-005) used a controlled clock and stub SDK. With a 20-second operation and 10-second extraction limit, 6 and 14 seconds of prior work left 10 and 6 seconds for extraction. Expiry skipped the provider, rolled back and allowed retry. Quantity disputes escalated silently once at the active limit, including increases and decreases during clarification.
- Python 3.12.4 passed `make setup`, `make format` and `make check` with 133 offline tests. All five integration tests passed on temporary local PostgreSQL 16.2 under the application role with scripted extraction. The earlier live HTTP restart smoke test was not repeated. No shared database changes or deployment.
- Live `make eval` used Gemini 3.1 Flash Lite, schema prefix `ec0f4ce26460` and configuration prefix `091ddaac3f77` with up to six attempts and 20 seconds per case. Runtime defaults are unchanged. Prompt `intake-6` passed 11/12 and regressed on `number-words` by adding an unsupported product. Prompt `intake-7` added a quantity-only example. Its first run was incomplete because `uniforms` and `number-words` were unavailable. Both subsequent runs passed 12/12 with no discrepancies, unsupported assumptions or regressions. The final comparison took 17,004 ms across all cases and reported 9,156 input and 1,159 candidate tokens (SC-006).

## Phase 9 implementation checks, 2026-12-24

- T068, T071 and T075 (SC-001, SC-002) preserved literal question marks in a synthetic email across review, confirmation and sales requests. Disputed deadlines appeared as uncertain in fresh reviews and confirmed snapshots. Requests flagged each unresolved field once. Resolution and withdrawal cleared the flag and the uncertainty wording.
- T069–T070 (SC-003, SC-004) retained independent minimum evidence with an exact count and a later estimate. Changing the threshold retired the acknowledgment and preserved the count. A revised 18 at a minimum of 20 honored either answer to the pending offer. Replays created no duplicate requests.
- T073 and T076 (SC-004) verified that a second unsuccessful city clarification escalated silently even when the count dropped to 19. Authorized resume resolved the original request, preserved the dispute and allowed exactly two new failed attempts before one further escalation.
- T072 and T074 (SC-005) exercised the pinned SDK with simulated calls. A read timeout retried within budget and an unsupported protocol stopped after one attempt. A STOP candidate combining approval JSON and a function call failed validation. The pending review and all records stayed unchanged and a text-only retry with the same ID confirmed it.
- Python 3.12.4 passed `make setup`, `make format` and `make check` with 164 offline tests, including simulated forwarding and owner isolation (SC-007). Runtime imports passed in a fresh environment with the locked runtime dependencies alone. All five integration tests passed under the application role on temporary local PostgreSQL 16.2 with scripted extraction. The earlier live HTTP restart smoke test was not repeated. No shared database changes or deployment.

### Live Gemini evaluation (SC-006)

`make eval` used the 12 synthetic cases, Gemini 3.1 Flash Lite, prompt `intake-7` and schema prefix `ec0f4ce26460`. The 20-second runs allowed six attempts per case (configuration prefix `091ddaac3f77`). The 60-second run allowed 12 (`b86e326aa1c1`). These overrides applied only to evaluation. Runtime defaults remain one attempt and 10 seconds.

| Run | Limit | Passed | Unavailable                      | Total ms | Reported input tokens | Reported output tokens |
| --- | ----: | -----: | -------------------------------- | -------: | --------------------: | ---------------------: |
| 1   |  20 s |  11/12 | other-context                    |   44,554 |                 8,395 |                    781 |
| 2   |  20 s |  11/12 | destination                      |   28,147 |                 8,392 |                    842 |
| 3   |  20 s |   9/12 | destination, unknown, restaurant |   81,849 |                 6,874 |                    890 |
| 4   |  60 s |  10/12 | aprons, count-correction         |  128,353 |                 7,625 |                    887 |
| 5   |  20 s |  12/12 | None                             |   30,344 |                 9,156 |                  1,019 |

Runs 1–4 were incomplete. The evaluator flagged unavailable cases as regressions against the last complete baseline. Usage was unavailable for those cases. All returned extractions matched expectations. Run 5 completed with zero discrepancies, unsupported assumptions or regressions.

## Phase 10 implementation checks, 2026-12-24

- T077, T080 and T082 (SC-005) rejected approval when any candidate or prompt safety rating was blocked. Text changes had to match their cited spans verbatim, including case and Unicode spelling. With a simulated clock, an approval received at 9.9 seconds and converted at 10.1 exceeded the 10-second extraction limit inside a 20-second operation. Each failure preserved the pending review and all other records. Valid retries with the same IDs succeeded.
- T078 and T083 (SC-001, SC-002) checked all five opening facts and the single uniform-use question. A complete order went straight to review. After phone withdrawal, even a stale approval kept the phone prompt active. Restoration required a fresh review and separate approval.
- T079, T081 and T084 (SC-003, SC-004) verified a single silent escalation with a saved question on the second ambiguous city answer. A question alone suspended clarification. Correcting 20 to 19 revoked review. Acceptance created one request and replay created none. After a decline, operator takeover and resume preserved silence until a quantity revision or direct request for help.
- T085 (SC-005, SC-007) checked two owners, independent prompts, complete ordered histories and extraction counts across a fake-store restart. A separate FastAPI TestClient check restarted the application process and temporary PostgreSQL 16.2 instance. Both earlier IDs replayed without extraction or record changes and each next turn used its own pending prompt.
- Python 3.12.4 passed `make setup`, `make format` and `make check` with 176 offline tests. All five PostgreSQL integration tests passed under the application role. The integration and restart checks used scripted extraction and simulated callers. No shared database or deployment changes.

### Live Gemini evaluation (SC-006)

`make eval` used the 12 synthetic cases with Gemini 3.1 Flash Lite, prompt `intake-7` and schema prefix `ec0f4ce26460`. Runtime defaults remain one attempt and 10 seconds.

| Run | Evaluation limit  | Passed | Unavailable                    | Total ms | Reported input tokens | Reported output tokens |
| --- | ----------------- | -----: | ------------------------------ | -------: | --------------------: | ---------------------: |
| 1   | 20 s, 6 attempts  |  10/12 | name-correction, other-context |   72,001 |                 7,629 |                    797 |
| 2   | 60 s, 12 attempts |  11/12 | number-words                   |  104,668 |                 8,394 |                    957 |
| 3   | 20 s, 6 attempts  |  12/12 | None                           |   42,219 |                 9,156 |                  1,057 |

Runs 1 and 2 were incomplete. The evaluator flagged the unavailable cases as regressions against the previous complete baseline. Usage excludes those cases. Run 3 matched all expected facts and uncertainty with no unsupported assumptions or regressions. Two cases took longer than the 10-second runtime default. The configuration prefixes were `091ddaac3f77` for runs 1 and 3 and `b86e326aa1c1` for run 2.

## Phase 11 implementation checks, 2026-12-24

- T086 (SC-005) applied one absolute deadline to serialization, queueing, attempts, backoff and response validation. With a simulated clock, 10-second extraction limit and 20-second operation limit, 6 seconds of preparation or queueing left a 4-second SDK timeout. At 10 and 10.1 seconds the SDK was never called. Approval and malformed JSON received at 9.9 seconds both returned unavailable when conversion finished at 10.1. At 9.95 the approval succeeded and the malformed JSON was invalid. Each failure preserved the pending review and all other records, and a same-ID retry confirmed it.
- T087 (SC-004) counted a yes or no accompanied by a product question once while the prompted city stayed disputed. On the second failure one silent request saved the question and flagged the city. Replay added nothing. A question alone left the count unchanged. Resolution and withdrawal cleared it.
- T088 (SC-003, SC-005) raised the minimum from 20 to 30 after acknowledgment. The first extraction omitted the old answer and threshold but kept the visible prompt, history and any exact count or estimate. Invalid output left records unchanged, a same-ID retry used 30 and replays returned the original results without extraction.
- The new tests failed before the fixes in the expected places. Python 3.12.4 then passed `make setup`, `make format` and `make check` with 193 offline tests. Extraction and storage were simulated.
- The PostgreSQL integration suite first ran against `intake_test` on the home server with four passes and one failure. `test_serialized` found a resolved request still marked `open` in its serialized state because `supabase/migrations/20261223000100_request_resolution.sql` had never been applied to the server. Phases 7–10 tested it only on temporary local PostgreSQL. With approval, it was applied to `intake_test`, repairing seven inconsistent synthetic requests, and all five tests then passed under the application role with scripted extraction. It was then applied to the development database with Supabase CLI 3.2.0. That database held no requests and its six conversations remained. The migration history, trigger and validated constraint were confirmed. The live HTTP restart smoke test was not repeated.

### Live Gemini evaluation (SC-006)

`make eval` used the 12 synthetic cases with Gemini 3.1 Flash Lite, prompt `intake-7`, schema prefix `ec0f4ce26460` and configuration prefix `091ddaac3f77`. Evaluation allowed 20 seconds and six attempts per case. Runtime defaults remain one attempt and 10 seconds.

| Run | Passed | Unavailable  | Total ms | Reported input tokens | Reported output tokens |
| --- | -----: | ------------ | -------: | --------------------: | ---------------------: |
| 1   |  11/12 | restaurant   |   27,583 |                 8,398 |                    929 |
| 2   |  11/12 | number-words |   33,837 |                 8,394 |                    979 |
| 3   |  12/12 | None         |   14,442 |                 9,156 |                  1,113 |

Runs 1 and 2 were incomplete. The evaluator flagged the unavailable cases as regressions against the previous complete baseline. Usage excludes those cases. All returned extractions matched expectations. Run 3 had zero discrepancies, unsupported assumptions or regressions. The cases do not exercise a changed minimum, so T088 has controlled evidence only.

## Phase 12 implementation checks, 2026-12-24

- T089 (SC-006, FR-010) let evaluation cases supply a pending prompt and compared answers, intents, questions, bounds and explicitly expected change operations. Six conversational cases joined the original 12. Ten scripted discrepancies were each reported under the correct case and category without message text.
- T090 (SC-003, SC-005) used a minimum of 20. “Pelo menos 50” met it, “menos de 10” fell below it and “pelo menos 10” or “menos de 50” kept the other facts and asked the minimum question. This held with no earlier quantity, after an exact 30 and after a dispute. Bounds contradicting a count or a direct answer in the same message were rejected without changing records. An unsettled bound repeated alongside “15 ou 25” kept the dispute and still escalated at the clarification limit.
- T091 (SC-002, SC-003) replaced all earlier quantity evidence on a new count or bound. After 30, “pelo menos 50” left no count in the summary, which shows the acknowledged minimum of 20. A yes followed by an estimate of 10 returned to the minimum question and could not be approved. A declined offer followed by an estimate of 100 resumed with the minimum question and no new offer or request. A count and bound from one message stayed together, and a direct yes after an estimate kept both.
- The T090 and T091 tests failed before the fixes in the expected places. Python 3.12 passed `make format` and `make check` with 231 offline tests. Extraction and storage were simulated. `make setup` was not rerun because dependencies did not change. The PostgreSQL integration suite and live HTTP restart smoke test were not repeated.

### Live Gemini evaluation (SC-006)

`make eval` used Gemini 3.1 Flash Lite and schema prefix `ec0f4ce26460`. The configuration prefix was `091ddaac3f77` at 20 seconds and six attempts per case and `b86e326aa1c1` at 60 seconds and 12. Runtime defaults remain one attempt and 10 seconds. The 18-case suite (`7ada6b932ad1`) covers T089. The 19-case suite (`49251b41336a`) adds “pelo menos 50”. “Draft” is an earlier wording of `intake-8` that was replaced before commit.

| Run | Prompt         | Limit | Passed | Unavailable | Discrepancies                                 | Total ms | Reported input tokens | Reported output tokens |
| --- | -------------- | ----: | -----: | ----------: | --------------------------------------------- | -------: | --------------------: | ---------------------: |
| 1   | intake-7       |  20 s |  15/18 |           0 | minimum-yes, phone-withdrawal, request-person |   18,169 |                14,070 |                  1,290 |
| 2   | intake-7       |  20 s |  12/18 |           3 | minimum-yes, phone-withdrawal, request-person |   53,988 |                11,782 |                  1,075 |
| 3   | intake-8 draft |  20 s |  16/19 |           1 | other-context, phone-withdrawal               |   33,446 |                17,044 |                  1,328 |
| 4   | intake-8 draft |  20 s |  17/19 |           1 | phone-withdrawal                              |   38,487 |                17,047 |                  1,490 |
| 5   | intake-8 draft |  20 s |  16/19 |           3 | None                                          |   40,284 |                15,136 |                  1,235 |
| 6   | intake-8       |  20 s |  17/19 |           2 | None                                          |   26,599 |                17,391 |                  1,094 |
| 7   | intake-8       |  20 s |  13/19 |           6 | None                                          |   43,964 |                13,178 |                  1,098 |
| 8   | intake-8       |  20 s |  18/19 |           1 | None                                          |   18,107 |                18,358 |                  1,336 |
| 9   | intake-8       |  20 s |  11/19 |           8 | None                                          |   57,102 |                11,372 |                    773 |
| 10  | intake-8       |  60 s |  18/19 |           1 | None                                          |   78,304 |                18,393 |                  1,297 |
| 11  | intake-8       |  60 s |  19/19 |           0 | None                                          |   38,884 |                19,394 |                  1,361 |

- With `intake-7`, “Sim” to the minimum question added an unstated bound, a phone withdrawal was also marked as a summary rejection and a request for a person was returned with an invalid question, so the message would have failed with 502. Separate probes returned “pelo menos 50” as a bound plus an exact 50. The `intake-8` prompt addresses all four.
- In run 3, other-context got a wrong product classification. It did not recur in later runs where the case was available.
- Run 11 is the first complete run and the new baseline. No regression comparison was possible because the suite changed. Unavailable cases have no usage and provide no evidence. Runs 5–10 were incomplete.
- Provider availability remains a risk. One case in run 11 took longer than the 10-second runtime default.
- Separate probes answering the minimum question with “menos de 10” and “pelo menos 10” returned only the bound and, for “menos de 10”, a direct no. One of six probes was unavailable. The suite does not include these two replies.

## Phase 13 implementation checks, 2026-12-24

- T092 (SC-003, SC-005) removed the separate bound from extraction, validation, policy, the Gemini schema and the evaluator. “15 ou 25”, “até 20” and “pelo menos 50” each cleared an earlier count, estimate or minimum answer, left no unresolved field and asked the minimum question. A yes then reached review. “Sim” or “não” beside an ambiguous quantity counted, while one contradicting an exact count was rejected without changing records.
- T093 (SC-004) counted “não sei”, an estimate and an ambiguous quantity as unsuccessful replies to the minimum question. In every pairing the second produced one silent `clarification_limit` request and replay added nothing. A product question alone left the count unchanged. An exact count, a yes or no, a withdrawal and an authorized resume cleared it. A yes to a question naming a superseded minimum neither failed nor qualified.
- T094 (SC-004) recorded `below_minimum_accepted` for a yes that also asked for a person, including beside a revised count still below the minimum. Without a yes, after a minimum change or once the count met it, the reason stayed `direct_request`. Each case left one silent request, an unconfirmed lead and no duplicate on replay.
- With the previous source restored, the new behavior tests failed. With the changes, Python 3.12 passed `make format` and `make check` with 252 offline tests. Extraction and storage were simulated. `make setup` was not rerun because dependencies did not change.
- `make integration` passed all five tests against `intake_test` with scripted extraction. No migration was added and none is pending on the development database. The live HTTP restart smoke test was not repeated.
- Policy snapshots stored before this change would no longer load. A read-only check found no conversations in the development database and none with the old template in `intake_test`, so nothing was cleared. The six development conversations recorded in phase 11 were already gone. Table statistics show six inserts and no row deletions, which is consistent with a truncate.

### Live Gemini evaluation (SC-006)

`make eval` used the 22-case suite (`6735bb5416b0`), Gemini 3.1 Flash Lite and schema prefix `78a49704611d`. The configuration prefix was `e0d22c852a89` at 10 seconds and one attempt per case, `091ddaac3f77` at 20 seconds and six and `b86e326aa1c1` at 60 seconds and 12. “Draft” is an earlier wording of `intake-9` that was replaced before commit.

| Run | Prompt         | Limit | Passed | Unavailable | Discrepancies                   | Total ms | Reported input tokens | Reported output tokens |
| --- | -------------- | ----: | -----: | ----------: | ------------------------------- | -------: | --------------------: | ---------------------: |
| 1   | intake-9 draft |  10 s |  18/22 |           2 | phone-withdrawal, minimum-range |   14,521 |                19,756 |                  1,236 |
| 2   | intake-9       |  20 s |  19/22 |           3 | None                            |   35,588 |                19,277 |                  1,288 |
| 3   | intake-9       |  20 s |  16/22 |           6 | None                            |   47,798 |                16,053 |                  1,165 |
| 4   | intake-9       |  20 s |  19/22 |           3 | None                            |   29,963 |                19,164 |                  1,299 |
| 5   | intake-9       |  20 s |  18/22 |           4 | None                            |   39,180 |                18,280 |                  1,113 |
| 6   | intake-9       |  60 s |  20/22 |           2 | None                            |   45,839 |                20,110 |                  1,173 |
| 7   | intake-9       |  60 s |  22/22 |           0 | None                            |   58,111 |                22,236 |                  1,597 |

- In run 1 the draft returned an unstated answer for “Entre 30 e 40” and treated a phone withdrawal as a rejection. The final wording addresses both, and neither recurred where the case was available.
- Run 7 is the first complete run and the new baseline. No regression comparison was possible because the suite changed. Unavailable cases have no usage and provide no evidence. Runs 1–6 were incomplete.
- Provider availability remains a risk. One case in run 7 took longer than the 10-second runtime default.

## Phase 14 implementation checks, 2026-12-24

- T096 is complete. The Gemini free tier limit of 500 requests a day interrupted the first evaluation runs. Later runs with a new key completed on Gemini 3.1 Flash Lite and 3.5 Flash Lite.
- T096 changed the prompt to `intake-10`, moved the current message after the earlier exchanges in the request and described the evidence field in the schema. The evidence check is unchanged. The evaluator now accepts unresolved fields and recent exchanges. Scripted outputs verify that evidence quoted from an earlier message is reported as an invalid extraction.
- T097 (SC-001, SC-002, SC-004) compares lead values and disputes before and after each turn. “Sim, 50 uniformes mesmo” confirmed the pending summary, while a different value alongside a yes required a fresh review. Restating one of two disputed cities resolved the dispute. Restating 19 after declining stayed silent, and 18, 20 or an unclear quantity after a minimum change resumed intake. A rejection that restates details now asks what to correct.
- The new behavior tests failed before the fixes in the expected places. Python 3.12 then passed `make format` and `make check` with 271 offline tests. Extraction and storage were simulated. `make setup`, the PostgreSQL integration suite and the live HTTP restart smoke test were not repeated because dependencies, storage and migrations did not change.

### Live Gemini evaluation (SC-006)

`make eval` used the 25-case suite (`5fee63641feb`). Runs 1 to 6 used Gemini 3.1 Flash Lite. The draft of `intake-10` used schema prefix `78a49704611d` at 20 seconds and six attempts per case. The final version uses `3906d39ec674` and ran at 60 seconds and 12.

| Run | Prompt          | Passed | Unavailable | Discrepancies                  | Total ms | Reported input tokens | Reported output tokens |
| --- | --------------- | -----: | ----------: | ------------------------------ | -------: | --------------------: | ---------------------: |
| 1   | intake-10 draft |  15/25 |           9 | clarify-unknown                |   53,769 |                19,164 |                    976 |
| 2   | intake-10 draft |  15/25 |           9 | clarify-unknown                |   68,430 |                18,986 |                    862 |
| 3   | intake-10 draft |  20/25 |           4 | minimum-range                  |   35,493 |                24,659 |                  1,570 |
| 4   | intake-10 draft |  22/25 |           1 | minimum-range, clarify-unknown |   31,475 |                28,312 |                  1,556 |
| 5   | intake-10       |   0/25 |          25 | None                           |  260,921 |                     0 |                      0 |
| 6   | intake-10       |   0/25 |          25 | None                           |  264,898 |                     0 |                      0 |

- Runs 1 to 6 were incomplete. Runs 5 and 6 hit the daily quota and provide no evidence. A seventh run was stopped for the same reason.
- Separate probes ran 13 of the 25 cases four times each with the final prompt. All 47 returned results matched, including both draft discrepancies, and five were unavailable.
- In a probe outside the suite, “Preciso perguntar pro meu sócio” in reply to a clarification was returned once as a product question. Three other attempts were unavailable.

The final version then ran three times per model with the same settings (60 seconds, 12 attempts).

| Model          | Run | Passed | Complete | Discrepancies  | Unavailable       | Total ms | Reported input tokens | Reported output tokens |
| -------------- | --- | -----: | -------- | -------------- | ----------------- | -------: | --------------------: | ---------------------: |
| 3.1 Flash Lite | 1   |  24/25 | Yes      | reject-summary | None              |   49,444 |                31,491 |                  1,794 |
| 3.1 Flash Lite | 2   |  25/25 | Yes      | None           | None              |   28,973 |                31,491 |                  1,682 |
| 3.1 Flash Lite | 3   |  24/25 | No       | None           | clarify-ambiguous |   50,669 |                30,171 |                  1,512 |
| 3.5 Flash Lite | 1   |  24/25 | Yes      | reject-summary | None              |   50,880 |                31,491 |                  1,710 |
| 3.5 Flash Lite | 2   |  23/25 | No       | reject-summary | minimum-yes-limit |   41,637 |                30,199 |                  1,500 |
| 3.5 Flash Lite | 3   |  25/25 | Yes      | None           | None              |   22,478 |                31,491 |                  1,708 |

- Each model has a new baseline from its complete 25/25 run. The evaluator listed the two unavailable cases as regressions, but they returned no result to compare. No returned result regressed a case except `reject-summary` on 3.5 run 2, which had also failed in run 1.
- In `reject-summary` the model returned `reject_summary` without `answer: "no"`. Intake accepts either signal as a rejection, so the customer sees the same reply. The prompt was not changed for it. In six more probes per model, 3.5 omitted the answer every time and 3.1 never did in five returned results.
- Eleven phrases outside the suite ran four times per model with one attempt each. On 3.1, 38 of 43 returned results matched: “Preciso perguntar pro meu sócio” was returned as a product question all four times and “Isso aí, pode mandar” once was not read as an approval. On 3.5, 39 of 40 matched. The remaining result omitted a restated quantity but kept the approval, which has the same effect.
- With one attempt, 3.1 failed 1 of 44 calls (504) and 3.5 failed 4 of 44 (503, high demand). Median latency was 0.67 and 0.90 seconds.

## Final convergence, 2026-12-25

`/speckit-converge` on commit `14d7e4b` found nothing to append. It checked 10 functional requirements, 7 success criteria, 18 acceptance scenarios, 4 edge cases, the plan decisions, 9 constitution principles and all 97 tasks.

- `make check` passed with 271 offline tests. Extraction and storage were simulated.
- Seventeen short synthetic conversations ran against live Gemini with in-memory storage and simulated callers. Unavailable calls interrupted some in the first run. The 10 affected conversations were repeated in full, and all 17 reached the expected outcome.
- `make eval`, `make integration` and the live HTTP restart smoke test were not repeated. Integration last passed in phase 13, before the phase 14 intake changes, and should run before closeout.

Accepted limitations:

- With `require_exact_quantity` enabled, unclear replies to the exact-count question repeat it without a limit. The setting is off by default and will be retired in a later spec.
- An unclear reply to the sales offer, or a revised count still below the minimum without an answer, receives no reply. A later spec will repeat the offer with a limit.

## Closeout review, 2026-12-26

This prototype uses provisional business rules. Gemini served only for development validation. Pilot approval and deployment remain separate.

- `make check` passed on Python 3.12.4. Ruff and BasedPyright were clean and all 271 offline tests passed with simulated extraction and storage.
- For SC-006, phase 14 run 3 on `gemini-3.5-flash-lite` with `intake-10` passed 25/25 cases, including the seven original examples. This baseline had no discrepancies or unavailable cases. Earlier runs varied on `reject-summary` as documented above. The model, prompt and cases are unchanged. No Gemini calls, live HTTP restart check or new regression comparison were made at closeout.

### PostgreSQL over SSH

The integration suite uses real PostgreSQL in `intake_test` with scripted extraction. The first attempt failed all five tests when the SSH tunnel destination refused connections. Later the container was healthy and accepted connections on its loopback port. Two subsequent runs passed 4/5 each. Only `test_serialized` failed, first on duplicate submissions and then on two distinct concurrent messages. The second failure exposed the exception hidden by `Unavailable` — `psycopg.errors.LockNotAvailable` (SQLSTATE `55P03`), “canceling statement due to lock timeout”.

The fixture allows one second for the lock. Reported message times over SSH were about 0.7–1 second, leaving little margin while another transaction holds the lock. Timing is a likely contributor. Only the lock timeout was confirmed. A separate 5/5 run on the same code was reported on 2026-12-26.

The final `make integration` run passed all five tests in 32.16 seconds with the original one-second wait and no code changes. The earlier failures show that this test can still time out intermittently.

## Lessons learned

1. Define rule priority, a state table, when each fact or approval expires, and field meanings before writing tasks. Analysis found four high-severity interaction problems despite 100% task coverage.
2. Keep the business rules readable. Test boundaries, invalid responses, timeouts and sequences of actions for duplicate requests and stale approvals.
3. Ask whether a finding has occurred and whether another question or a handoff would suffice. Limit convergence rounds by simplifying a spec rule on its second problem. Eight rounds added 48 tasks to the original 49.
4. Tests enforce the rules supplied to them. Review interactions, maybe run short real conversations early, and simplify rules first because tests cannot identify unnecessary complexity.
5. Pace live evaluations and record failure causes. Back-to-back calls exceeded the per-minute limit, and “unavailable” concealed the reason.

## Evaluation pacing follow-up, 2026-12-26

The reported free-tier limits were 15 requests per minute and 500 per day per model. With optional `EVAL_REQUESTS_PER_MINUTE=12`, one live `make eval` run on `gemini-3.5-flash-lite` with `intake-10` completed all 25 cases in 121.21 seconds. The shortest gap between attempt starts was 5.00009 seconds. All 25 requests returned without retries or provider failures.

The command failed with 24/25 passing. Compared with the previous complete baseline, only `reject-summary` regressed on the `answer` signal. This discrepancy also occurred in phase 14. The prompt and evaluation expectations were unchanged.

`make check` passed with 281 offline tests. Simulated failures covered overload, quota, timeout, stopping on daily quota exhaustion and pacing retries with 1, 2, 4 and 8 seconds of backoff plus jitter. Storage and migrations were unchanged, so PostgreSQL integration tests were not repeated.

## Later work

- **Integration tests.** Raise the lock wait in `integration/conftest.py` from one to two seconds to match the application default. Surface the original exception in test failures.
- **New application spec.** Retire `require_exact_quantity`. After an unclear sales response, confirm the details and repeat the offer a limited number of times. Support loading a custom policy, simplify adding fields and below-minimum actions, and keep saved conversations readable across settings changes.
- **Workflow first.** Require risk-based tests in the constitution and trial Hypothesis state-machine tests.
