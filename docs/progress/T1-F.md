# T1-F: Staff, KYC and audit

## Done

OFF-01 to OFF-07, KYC-01, KYC-03 to KYC-09, AUD-01 to AUD-04, the server side of KYC-02, the officer side of FAC-03, SEC-01 and SEC-05 for staff routes, and the staff screens for UX-01 to UX-03. `retry_ledger` is left for T1-E.

## Commands and results

- `uv run pytest -n 2` (full suite): 1767 passed. An earlier run cut off by a 590 s shell limit showed one failure at the cut, which this full run did not repeat.
- `uv run ruff check`, `uv run mypy app`: clean.
- `uv run ruff format --check`: reports `migrations/env.py` only (frozen, not changed here).
- `pnpm lint`, `pnpm typecheck`: clean. `pnpm test`: 109 passed.
- `pnpm --dir apps/web exec playwright test -c e2e/staff.config.ts` (production build, port 3120): 13 passed, including axe on every staff screen at 1280 and 768 px.

## Choices worth knowing

- Only the officer who started a KYC session can capture, pass or fail it (`NOT_SESSION_OFFICER`). Any officer who holds the claim can mark it dropped, so a call can't get stuck.
- Room tokens go only to that officer, and to the applicant through `POST /me/kyc/join`.
- A video server failure never blocks an outcome. A recording that can't start blocks the applicant's join (503).

## Gaps and UNVERIFIED

- UNVERIFIED: nothing ran against a real LiveKit server. The video code in `components/staff/video.tsx`, frame capture from a live track and real MP4 recordings are untested.
- The browser tests use contract mocks. The web app was not run against the real API.
- The webhook gives `on_room_event` no disconnect reason. A second applicant tab taking over the same identity reads as "left" and drops the call.
- The questions and phrase words in Hindi and Marathi have not been reviewed by a native speaker.
- "Retry failed ledger items" answers 501 until T1-E fills `retry_ledger`.
