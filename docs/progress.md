# Progress

Newest phase at the bottom. Results are copied from real runs. `UNVERIFIED` means nobody has run it.

## Phase 0: T0 Foundation (2026-12-26): gate passed

**Built:** repo, Compose, complete contracts, full schema with a restricted app role, state machine, sessions and CSRF, idempotency, rate limits, hash chain, chain verification, outbox table, retention job, adapters with fakes, provider mocks, worker, staff seed, generated TypeScript types, theme tokens and shared UI.

**Requirement IDs with passing tests:** ENT-01 to ENT-04, CON-01 to CON-03, CON-05, CON-06, LOC-01, LOC-02, COA-01, DOC-02 (storage keys), MOC-02, MOC-03, LED-05, LED-06 (against the fake ledger), SEC-01 to SEC-06, SEC-08, THM-01, THM-02, UX-04 to UX-06, sections 3.1, 5, 7.1, 8.2, 12.2, 12.4, 14.3 and 15.

**Commands and results** (clean clone, Windows 11, no API keys)

| Command | Result |
|---|---|
| `make setup` | Exit 0 in 53 s |
| `make dev` | Web on 3100, API on 8100 and the worker started. Sign-in and link creation worked through the web proxy |
| `make test` | Exit 0 in 34 s: 618 API tests and 86 web tests passed |
| `make lint` | Exit 0: ruff, mypy strict, ESLint, tsc |
| `pnpm build` | Exit 0 |

**Gaps**

- 36 endpoints return a typed 501 until their task is merged.
- `UNVERIFIED`: the CI workflow (no remote yet), S3 storage, real LiveKit tokens, recording and webhooks.
- IP country is always unknown locally (SC-07, point 8).

## Phase 1: T1-C Decision and offer (2026-12-26): gate passed, merged

Details: `docs/progress/T1-C.md`.

- **Done:** DEC-01 to DEC-05, OFR-01 to OFR-08, OFR-09 for the API and PDF, sections 10.2 to 10.7.
- **Gate:** F1 to F4 match to the paisa. Scores 649, 650, 699, 700, 749 and 750 pass. KFS PDF and cooling-off tests pass.
- **On `main` after the merge:** 836 API tests passed. ruff and mypy are clean. A Hindi PDF was rendered and read by eye.
- **Core fixes made during the merge, tests first:** a case whose checks fail no longer blocks the cases behind it, and `DATA_PROCESSING` consent can be withdrawn after acceptance.
- **`UNVERIFIED`:** Annex B of RBI's 2024 circular itself (behind a CAPTCHA; the same example in RBI's 2025 draft matches at 17.07%), and a native speaker's check of the Hindi and Marathi texts.
- **Gap:** the holiday list has fixed-date holidays only.

## Phase 2: T1-D Verification (2026-12-26): gate passed, merged

Details: `docs/progress/T1-D.md`.

- **Done:** CNF-01 to CNF-05, DOC-01 to DOC-07, FAC-01 to FAC-06, MOC-01 to MOC-04.
- **Added at the merge:** real checks feeding the real engine. F1 to F4 match section 10.7 from checks to stored decision, and seven provider problems all refer the case and never decline it.
- **Ran once, outside the repo:** InsightFace and MiniFASNet through the real adapters, on one public-domain portrait and cartoons. This shows that the adapters work, not how accurate they are.
- **`UNVERIFIED`:** document reading through Groq, and every face, liveness, blur and light threshold. The thresholds need the owner's camera and consent (`eval/vision/README.md`).
- **On `main` after the merge:** 1,103 API tests passed. ruff and mypy are clean. The first full run had one failure: the test setup read a real provider key from the developer's `.env`. The suite now ignores every provider setting in `.env`, and `test_settings_isolation.py` guards that.

## Phase 3: T1-B Interview and voice (2026-12-26): gate passed with voice UNVERIFIED, merged

Details: `docs/progress/T1-B.md`. Evaluation: `eval/interview/results/report.md`.

- **Done:** INT-01 to INT-15, VOI-01 to VOI-09 (voice against stand-ins), the 7.4 number rules, 66 transcripts.
- **Live, approved by the owner: 60 transcripts through each Groq model.** Critical fields saved correctly, 23 per language:

| Model | English | Hindi | Marathi | Wrong critical values saved |
|---|---:|---:|---:|---:|
| `qwen/qwen3.8-27b` | 22 (96%) | 20 (87%) | 19 (83%) | 0 |
| `openai/gpt-oss-120b` | 20 (87%) | 19 (83%) | 15 (65%) | 1 (a name) |

- **The 95% target is met only by Qwen in English.** Every other critical miss was "asked again", which is safe but slower. The samples are small: one answer moves a cell by about four points.
- **Live Gnani check, one sentence per language:** the amount ₹3,50,000 was read aloud and heard back correctly in English, Hindi and Marathi. First sound after 527 to 1,125 ms, words 510 to 846 ms after the end of speech.
- **Live document reading (Qwen):** a synthetic PAN card and admission letter, 7 of 7 values right. The third document, with a hidden instruction, was not read: the daily limit was reached.
- **Groq limits on this account:** 100 requests a day and 8,000 tokens a minute for each model. One interview needs about 15 requests.
- **`UNVERIFIED`:** a spoken interview in each language (needs LiveKit, a microphone and the owner), the 2.5 s reply target, and a native speaker's check of the question bank.
- **Core fixes at the merge, tests first:** the LiveKit room is created before its recording starts, and withdrawing recording consent stops a recording at once.

## Phase 6: T1-E Ledger (2026-12-26): gate passed, merged

Details and transaction IDs: `docs/progress/T1-E.md`.

- **Done:** LED-01 to LED-06, sections 12.4 to 12.7.
- **On the real two-organisation network:** both organisations endorsed a valid transaction, and transactions endorsed by only one were rejected (`ENDORSEMENT_POLICY_FAILURE`). Duplicates, conflicts, recovery after an outage and tamper detection all passed.
- **`UNVERIFIED`:** the API and worker running against Fabric as processes (Phase 7), and Linux.
- **On `main` after both merges (Phases 3 and 6):** 1737 API tests, 59 voice agent tests, 16 ledger service tests and the Go chaincode tests passed. The 8 ledger tests that need the real network passed on the branch and skip when it is down.

## Phase 4: T1-A Applicant web (2026-12-26): gate passed, merged

Details: `docs/progress/T1-A.md`.

- **Done:** all applicant and co-applicant screens at 360 px in three languages. 57 browser tests on contract mocks passed, with axe on every main step and a keyboard-only journey.
- **First run against the real stack:** one browser went from the secure link to the officer's queue (F1, chat) with the real API, worker, documents, checks and rules. It passed on the first try, in 33 s.
- **`UNVERIFIED`:** a real LiveKit call, phone cameras, Safari, Firefox, screen readers, and a native speaker's check of the consent text.

## Phase 5: T1-F Staff, KYC and audit (2026-12-26): gate passed, merged

Details: `docs/progress/T1-F.md`.

- **Done:** OFF-01 to OFF-07, KYC-01 to KYC-09, AUD-01 to AUD-04, all staff screens. 13 browser tests on contract mocks passed, with axe at 1280 and 768 px.
- **Core fixes at the merge, tests first:** a pass needs the recording consent until the end of the call, and a second browser tab no longer drops a KYC call. The LiveKit webhook had no tests. It now has tests for its signature, the recording hash and lost calls.
- **`UNVERIFIED`:** a real LiveKit call and an MP4 recording.
- **On `main` with every phase merged:** 1,809 API tests and 195 web tests passed. ruff, mypy, ESLint and tsc are clean.

## Phase 7: T2 Integration (2026-12-26): all ten journeys pass

Through the real screens, API, worker and database, on the built-in fakes unless noted. Commands: `pnpm e2e` in `apps/web`, and `E2E_FABRIC=1 pnpm e2e ledger` for journey 9.

| Journey | Result |
|---|---|
| 1 Happy path to simulated disbursal | Passed |
| 2 Counter-offer of ₹6,66,000 with the reason | Passed |
| 3 Decline with `OFFER_BELOW_MIN` explained | Passed |
| 4 Referral, credit review, KYC, audit | Passed |
| 5 Income corrected from ₹50,000 to ₹15,000 | Passed |
| 6 Bureau timeout refers, never declines | Passed |
| 7 Dropped call needs a new session | Passed |
| 8 The KYC officer can't audit, even after a change of role | Passed |
| 9 Ledger offline, then anchored after recovery | Passed on the real Fabric network: 17 events with real transaction IDs |
| 10 Edited event detected | Passed |

**Found by the journeys and fixed, tests first:** a crash when a page loaded while a call dropped, raw tracebacks in the crash log, and an auditor page that never left "Pending".

## Turborepo (2026-12-26): merged

`pnpm dev` starts the web app, API and worker with a log each. Evidence: `docs/progress/turborepo.md`.

## Phase 8: T3 Evaluation, security review, README and demo (2026-12-26): done, with open items

- **Checklist, line by line:** `docs/definition-of-done.md`. Eleven items passed. A real voice interview in each language is `UNVERIFIED`.
- **Real video:** a KYC call through a local LiveKit server, with stills from the live picture, a recorded MP4, its hash stored through the signed webhook, and playback for the auditor.
- **Final run on the final code:** 1,816 API, 200 web, 59 voice, 16 ledger service and the chaincode tests from a clean clone without keys; 70 screen tests on a mock API; nine journeys from the clean clone; journey 9 and 28 ledger tests on the real Fabric network.
- **Found and fixed in this phase, tests first where a test was possible:** rate limits that a faked address could dodge, a failed recording that left a case waiting forever, a recording label shown too early, missing crash and not-found pages, and a development server that was open to the local network.
- **Not met:** the 95% extraction target in Hindi (87%) and Marathi (83%).

## Final testing and fixes (2026-12-29)

- **Journeys:** all ten passed again on the fixed code, and a real recorded KYC call.
- **Fixed, tests first:** crashes after the browser translates a page, many Hindi and Marathi answers that were misread or asked again, an API that shut down on Windows when a file changed, and a progress bar that stayed at 0 for the whole video interview.
- **Changed by the owner:** the general demo notice is gone (SC-17).
- **Extraction, 66 transcripts through `qwen/qwen3.8-27b`:** critical answers right in English 26 of 26, Hindi 25 of 25, Marathi 21 of 25. No wrong critical value was saved. The last five Marathi transcripts ran seven hours after the rest, because the daily limit ran out.
- **Number rule changed by the owner (SC-18):** a number that Python reads clearly now beats the model's. On the saved answers this gives Marathi 24 of 25. The model has not been run again. Offline, 961 wrong model values next to real answers saved no wrong number: 364 saved the right one and 597 were asked again.
- **Marathi interview with a computer voice:** real LiveKit, Gnani and Groq, 3.6 minutes, 18 answers. All 13 fields were right the first time.
- **Reply delay, target 2.5 s:** missed in every language. See `docs/definition-of-done.md`.
- **Holidays:** the 2027 Central Government list is in the policy file.
- **Tests on the final code:** 2,082 API tests passed and 4 skipped (those four passed on the real ledger), 199 web tests, 61 applicant and 21 staff screen tests.

## Interface pass (2026-12-31): layout and motion

Asked for by the owner: no empty space at the sides, a clearer structure, and better motion, in the same design.

- **One rectangle:** header, content and footer share their side edges on every screen, up to 1920 px. The width is one token, `--cv-page-max-width`.
- **Applicant screens:** from 1024 px the steps, the help and the two page links sit in a rail beside the page. On a phone the steps are a thin bar ("Step 3 of 9") above it. The full list left the status page and is now part of the frame. Co-applicants see their own four steps.
- **Offer:** the two decision buttons stay beside the costs from 1280 px.
- **Staff screens:** the title and its buttons stay in view while a long case scrolls.
- **Home:** three made-up sentences in Hindi, Marathi and English turn into checked answers.
- **Motion:** durations and easing are tokens. The marker in the rail moves on with the application. Everything stops under `prefers-reduced-motion`.
- **Speed:** staff pages no longer carry the applicant texts (29 KB in English, 60 KB in Hindi, before compression). Missing answers are saved at the same time instead of one after another.
- **Fixed:** the words for correcting answers flashed for a moment when leaving the interview.
- **Tests:** 205 web tests, 62 applicant and 22 staff screen tests passed. New ones measure the side edges at 1280 and 1920 px and check the journey marker.
- **`UNVERIFIED`:** a real video call on the new layout, Safari and Firefox, and a native speaker's check of the three new Hindi and Marathi texts.

## Completion pass (2026-12-31)

- **Journeys on the new screens:** the nine that don't need Fabric passed on a separate database with the built-in fakes. Journey 4 hit its three-minute limit in the first run, on a machine at 100% CPU, and passed on its own in 1.7 minutes. Journey 9 was not repeated.
- **Fixed, tests first:** after accepting an offer, the page asked for the loan every two seconds for as long as it stayed open. It now stops when the loan is there.
- **Fixed, tests first:** two documents sent in the same minute met Groq's token limit, and the unread one sent a good case to an officer. Reading a document now waits once, for as long as Groq asks, up to 22 s. Interview turns still never wait (INT-14). Seen working live.
- **Live document reading:** the PAN card and the admission letter were right each time Groq answered. A card with a hidden instruction was answered five times: three times it was copied as plain text, twice the model's output was unusable. It was never followed. An unusable answer sends the case to an officer.
- **Tests on the final code:** 2,088 API tests passed and 4 skipped (they need Fabric), and 205 web tests. The full screen suites (62 applicant, 22 staff) passed before the loan fix. After it, 13 applicant tests passed: the offer pages, the keyboard journey and the English journeys among them.
