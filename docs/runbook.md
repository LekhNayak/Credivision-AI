# Runbook

Setup and ports are in the [README](../README.md). Everything here runs on one machine, with fictional data only.

## Demo in about ten minutes

No keys are needed. The interview then uses fixed rules instead of an AI model, and the officer's call is simulated and labelled.

1. Start: `pnpm dev`. Open http://localhost:3100/staff/login. The password for every demo user is `SEED_STAFF_PASSWORD` in `.env`.
2. Make the documents. From `apps/api`:

   ```bash
   uv run python -m app.verification.synthetic --name "Asha Rao" --dob 2004-05-14 --pan ABCZE1234F --institution "Sahyadri Institute of Technology" --course "M.Tech Computer Science" --fee 800000 --out ../../.data/demo/applicant
   uv run python -m app.verification.synthetic --name "Ravi Rao" --dob 1972-03-09 --pan ABCZR5678K --out ../../.data/demo/coapplicant
   ```

   Always upload these original files. A photo or screenshot of one goes to an officer instead.
3. **Admin** (`admin@demo.example`): choose a scenario, create the application and copy the link. It is shown once.
4. **Applicant:** open the link in a private window. Give consent, choose chat, and answer with the values below. Confirm each important answer, send the contact details and the three files, then copy the co-applicant's link.
5. **Co-applicant:** open that link in another private window. Consent, contact, PAN card, approve the income link.
6. **Officer** (`officer@demo.example`): open the case, claim it, open the KYC call and start it. The applicant shares a location and joins. Upload `selfie.png` and `pan-card.png` as captures, tick the checklist and pass.
7. **Auditor** (`auditor@demo.example`): check the recording and the ledger status, then pass.
8. **Applicant:** read the offer, "I understand", "I accept", and watch the simulated disbursal.

| Question | F1 (approve) | F2 (lower offer) | F3 (decline) | F4 (referral) |
|---|---|---|---|---|
| Loan amount | 5 lakh | 10 lakh | 3 lakh | 4 lakh |
| Course cost | 8 lakh | 12 lakh | 4 lakh | 6 lakh |
| Time to repay | 5 years | 5 years | 3 years | 4 years |
| Co-applicant's monthly income | 60 thousand | 50 thousand | 20 thousand | 80 thousand |
| Existing monthly payments | 5 thousand | 10 thousand | 9 thousand | 0 |
| Result | ₹5,00,000 | ₹6,66,000 with the reason | Declined with the reason | Credit review first |

Make the admission letter with the same course cost (`--fee`): 800000, 1200000, 400000 or 600000. The two must match exactly, or the case goes to an officer. If you are outside India, set `DEMO_LOCATION_OVERRIDE=true` in `.env` and restart. A badge then shows that the location is not checked.

## Turn on the real services

Change `.env`, then restart `pnpm dev`.

| Service | Settings | Notes |
|---|---|---|
| AI extraction and document reading | `LLM_PROVIDER=groq`, `GROQ_API_KEY`, `GROQ_MODEL` | Sends the typed or spoken answers to Groq. The owner's free plan allows 100 requests a day for each model, and one interview uses about 15. It also allows 8,000 tokens a minute, and a document costs up to 3,000, so an upload may wait up to 22 s |
| Video and recording | `LIVEKIT_URL=ws://localhost:7880`, and any `LIVEKIT_API_KEY` and `LIVEKIT_API_SECRET` (32 characters or more) | Then `make video-up`. The recorder needs about 1.5 GB of free memory and up to a minute to start |
| Voice interview | The LiveKit settings and `GNANI_API_KEY` | Then `pnpm dev:voice` in another terminal |
| Fabric ledger | `LEDGER_BACKEND=fabric` | First `make fabric-up` and `make fabric-deploy` (about 5 to 10 minutes the first time), then `pnpm dev:ledger` in another terminal |
| Face and liveness models | `FACE_BACKEND=insightface`, `LIVENESS_BACKEND=minifasnet` | Run `uv sync --extra vision` in `apps/api` first. Not calibrated. The pretrained models are for non-commercial use |

After `make fabric-down` and `make fabric-up`, restart the ledger service: the certificates are new.

## Test commands

| Command | Covers |
|---|---|
| `make check` | Lint, types and every unit, contract and integration test. No keys |
| `pnpm e2e` in `apps/web` | The end-to-end journeys. Needs `pnpm dev` running |
| `E2E_FABRIC=1 pnpm e2e ledger` | Journey 9. Needs Fabric and `LEDGER_BACKEND=fabric`, with the ledger service stopped |
| `E2E_LIVEKIT=1 pnpm e2e video` | A real call with a recording. Needs the LiveKit settings and `make video-up` |
| `pnpm e2e:applicant`, `pnpm e2e:staff` in `apps/web` | Every screen on a mock API, with accessibility checks |

## Routine tasks

| Task | How |
|---|---|
| Delete expired data now | From `apps/api`: `uv run python -m app.manage purge`. The worker also does it every day at 02:30 |
| Retry failed ledger events | Admin page, "Retry failed ledger items" |
| Replace a lost link | Admin page. The old link and its sessions stop working |
| Check an application's history | Audit page, "Verify again" |
| Start again with an empty database | `make reset`, then `make setup`. This deletes the demo database |

## When something is wrong

| What you see | Cause and fix |
|---|---|
| The audit page says "This call has no recording" | The recorder failed or the call was too short. Return the case for a new call |
| The officer sees "The recording hasn't started yet" for over a minute | Too little free memory for the recorder. Close other programs, or use simulated calls |
| "Too many attempts" on sign-in | 20 tries a minute, and 10 in five minutes for one email. Wait |
| The ledger status stays "Pending" | The ledger service is off, or events are waiting: each takes about two seconds on Fabric |
| With Groq on, a case that should pass goes to credit review for its PAN card or documents | Groq could not read a file, because it was too busy or gave an unusable answer. This is by design: an unread document is never guessed. The officer can approve it |
| A case stays in "We are checking the details" | Look for `checks failed` in the worker's log. Other cases continue |
| Port errors on Windows | Windows reserves blocks of ports: `netsh interface ipv4 show excludedportrange protocol=tcp` |
