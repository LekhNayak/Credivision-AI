# Handoffs

Requests between tasks, notices about contract changes, and theme conflicts. Newest at the bottom.

## Theme conflicts with accessibility (THM-05)

`THEME.md` wins on style. WCAG 2.2 AA wins where they clash. Contrast was calculated, not judged by eye.

| `THEME.md` value | Problem | What the tokens use |
|---|---|---|
| Input borders `#E5E7EB` | 1.24:1 on white. Form controls need 3:1 | `#868E9C`, 3.3:1 |
| Focus border `#99A1AF`, or a 25 to 35% ink ring | 2.6:1 and 2.1:1. Focus needs 3:1 | A solid ink outline, 15.3:1 |
| Field labels in `#99A1AF` | 2.6:1. Labels carry meaning and need 4.5:1 | `#6A7282`, 4.8:1 |
| Muted text on the `#EAEAEA` hover fill in `#6A7282` | 4.0:1 | `#4A5565`, 6.3:1 |
| Labels at 11 px and badges at 10 px | Hard to read, above all in Devanagari | 12 px minimum on applicant screens |
| Hover scale and slow motion | No reduced-motion handling in the reference | All motion stops under `prefers-reduced-motion` |

`THEME.md` defines no monospace font. The SDD requires a `font-mono` token, so it uses the system stack, for hashes only.

## Provider change (SC-11) → T1-B, T1-D

Claude and Sarvam are out. Groq and Gnani are in. Use `app/providers/groq.py` for every Groq call: `complete_json(api_key, model, messages, OutputModel)` raises `LLMError` on any failure.

## From T1-C: decisions and offers

**For T1-F (staff)**
- Refuse `CREDIT_APPROVED` when `latest_decision(db, id)` has `terms_json` null or outcome `DECLINE`. Such a case can never get an offer: `issue_offer` raises 409 `NO_TERMS`, and the auditor's PASS would roll back.
- A retry calls `decide(db, application, checks)` in `CREDIT_REVIEW`. It stores a new decision and leaves the state alone.
- Call `issue_offer(db, application, actor)` after `transition(..., AUDIT_PASSED, ...)` in the same transaction.

**For T1-A (web).** New 409 codes: `OFFER_NOT_ACKNOWLEDGED`, `OFFER_EXPIRED`, `COOLING_OFF_ENDED`. After accepting, `loan` is null until the next worker tick, so poll. The offer's `explanation` codes start with `OFFER_`.

**For T0 (core), not changed by T1-C**
- `advance_checking` always takes the oldest waiting case. If the checks or the decision raise for that case, it is retried forever and blocks every case behind it. It needs a way to skip a failing case.
- `withdraw_consent` for `DATA_PROCESSING` returns 409 in `ACCEPTED` and `DISBURSED_SIMULATED`, because `WITHDRAWN` can't be reached from there, and the consent stays active. Decide what an applicant with a simulated loan should see.

## From T1-E: ledger

**For T2 (integration)**
- **Turn Fabric on:** `make fabric-up`, `make fabric-deploy`, start the ledger service (`cd apps/ledger-service && pnpm dev`), set `LEDGER_BACKEND=fabric` in `.env`, then restart the API and the worker. The service reads `LEDGER_SERVICE_URL` and `LEDGER_SERVICE_TOKEN` from the same `.env`.
- **Restart the ledger service after `fabric-down` and `fabric-up`.** The network then has new certificates, and the service reads them only at start.
- **Anchors go out one at a time**, and each one takes about 2.2 seconds, because the test network's orderer waits two seconds for each block. A case with 15 anchored events needs about 35 seconds.
- `dispatch(db, providers)` opens its own short transactions, so commit test rows before calling it. It does nothing while another call runs in the same process.
- Fabric lives inside one checkout (`infra/fabric/fabric-samples/`, ignored by git), but its container names are shared by the whole machine. Run it from one checkout at a time. Moving that folder to another checkout while the network is down saves the 170 MB download.

**For T0 (root files and core), not changed by T1-E**
- `Makefile`: please add `dev-ledger: cd apps/ledger-service && pnpm dev`.
- `.env.example`: two optional names, `FABRIC_ORG_PATH` and `FABRIC_PEER_ENDPOINT`. The defaults point at the local test network.
- With `LEDGER_BACKEND=fabric` and no URL or token, `_ledger` raises a clear error, but `app/main.py` and `app/worker.py` build the adapters only on first use. Call `get_providers()` once at start-up in both, so that a bad setting stops the process.
- SDD 12.5: please record one extra rule. `AnchorEvent` also refuses a second event for a sequence number that this application has already anchored. Without it, someone with database access could replace an event, give it a new ID and have the replacement anchored as if it were real.
- SDD 4.1 says to use WSL2 on Windows. The Fabric network ran with Git Bash and Docker Desktop, without a WSL distribution.
