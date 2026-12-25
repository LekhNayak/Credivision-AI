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
