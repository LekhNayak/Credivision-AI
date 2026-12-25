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
