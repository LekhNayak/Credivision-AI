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

## Verification (T1-D) → T1-A, T1-C, T1-F, T2

**T1-A: upload answers.** `POST /me/documents` returns 201 with `status: REJECTED` and one of these `reject_code` values. Each needs a translated, actionable message:

| Code | What to tell the applicant |
|---|---|
| `UNSUPPORTED_TYPE` | Use a JPEG, PNG or PDF. For a selfie, a photo |
| `UNREADABLE` | The file is damaged, blank or too small. Send it again |
| `TOO_MANY_PAGES` | Send 10 pages or fewer |
| `PASSWORD_PROTECTED` | Remove the password and send it again |
| `ACTIVE_CONTENT` | This PDF contains scripts or attachments. Send a scan or a photo |
| `BLURRED` | Hold the camera steady and try again |
| `POOR_LIGHT` | Move somewhere brighter |
| `NO_FACE` (selfie) | Keep your face inside the frame |
| `MULTIPLE_FACES` (selfie) | Only you should be in the picture |

- Request errors: `FILE_TOO_LARGE` (413, over 10 MB), `RATE_LIMITED` (429, over 10 uploads a minute), `CONSENT_REQUIRED` (403), `INVALID_TRANSITION` (409).
- `POST /me/documents/submit` and `POST /me/income-link`: `CONTACT_REQUIRED` (409) and `DOCUMENTS_REQUIRED` (409, with `details.missing`).
- `POST /me/fields/confirm`: 422 with `details.invalid` (missing or bad values) or `details.missing` (critical fields not confirmed at their current version).
- A selfie may bring up to 8 extra `frames`, about 5 MB in total.
- **Officer-assisted route (FAC-05):** if a selfie keeps failing, offer "continue with an officer". Withdraw the `FACE_CHECK` consent, then upload again. The models are skipped and the case is flagged for an officer.

**T1-C:** `CheckResults.pan` also covers the PAN cards. A card whose name, date of birth or PAN disagrees counts as a PAN problem, because section 10.2 words `DOCUMENT_MISMATCH` as admission and fee details. Anything except `OK` in `pan` or `documents` needs an officer, including `UNAVAILABLE`.

**T1-F:**
- `documents.extracted_json` holds `reader` plus `name`, `dob`, `pan_last4`, `pan_enc`, `institution`, `course`, `fee_paise`. `pan_enc` is ciphertext (SEC-03): leave it out of `CaseDocument.extracted`.
- `checks.result_json` always has `simulated`. Face rows also have `calibrated`, and `result`, `score` and `model_version`, or a `reason` when nothing ran. Show `result` for liveness: `LIKELY_SPOOF` has status `REVIEW`, because it is only a signal.
- A retry adds new rows. Show the newest row per `type` and `subject_role`.
- For KYC captures, reuse `app.verification.files.clean_file`, `app.verification.faces.match_faces` and `check_liveness`.

**T2:** the generator in `docs/progress/T1-D.md` makes the files for the journeys. Stored copies have no embedded facts, so always upload the original generated file.

## From T1-B

The three changes T1-B asked for in core code (create the LiveKit room before recording, stop a recording when consent is withdrawn, `make dev-voice`) were made at the merge.

**For T1-A (web)**

- `POST /me/interviews` starts, resumes and switches. A switch returns a new `id`, so always use the one in the reply. Repeating the same `Idempotency-Key` gives 409 `ALREADY_PROCESSED`, because the reply holds a room token. Then call `GET /me/interviews/current`.
- 403 `CONSENT_REQUIRED` with `details.purpose = VIDEO_RECORDING`, or 503 `PROVIDER_UNAVAILABLE`: offer chat. With `AI_INTERVIEW`: offer `POST /me/fields/manual-entry`.
- `reply_key` families: `ask.*`, `clarify.*`, `readback.*` (show Yes and No buttons that send those words), `ask.change`, `error.extraction` (offer manual entry), `handoff`, `stopped`, `closing`. Show `reply_text` as it is.
- 409 `INTERVIEW_ENDED`: load the application again.
- Turns are limited to 30 a minute per session.
- Video: read the agent participant's `cv_status` attribute: `ready`, `listening`, `speaking`, `unavailable` (offer chat), `ended` (load the application again). Offer chat too if no agent joins within 10 s of connecting.
- Captions: text streams on topic `lk.transcription`. The applicant's arrive twice with the same `lk.segment_id`, so key them by it.
- `PUT /me/language` changes chat at the next reply. In a call, the agent's voice changes after the applicant's next sentence.

**For T1-D (confirmation)**

- `field_values` rows from the interview: `CANDIDATE` has a value and a quote. `MANUAL` has `{"value": null}` and must be typed.
- The interview needs state `CONSENTED`, `INTERVIEWING` or `CONFIRMING`. Going back to talk from `CONFIRMING` reopens it.

**For T1-F (officer)**

- "Talk to a human" sets `Flag.HUMAN_REQUESTED`, the session status `HANDED_OFF` and the event `INTERVIEW_HANDED_OFF`. The application state stays `INTERVIEWING`.
- The voice worker rejects every room whose name doesn't start with `interview-`, so no AI joins KYC rooms.

## From T1-E: ledger

**For T2 (integration)**
- **Turn Fabric on:** `make fabric-up`, `make fabric-deploy`, start the ledger service (`cd apps/ledger-service && pnpm dev`), set `LEDGER_BACKEND=fabric` in `.env`, then restart the API and the worker. The service reads `LEDGER_SERVICE_URL` and `LEDGER_SERVICE_TOKEN` from the same `.env`.
- **Restart the ledger service after `fabric-down` and `fabric-up`.** The network then has new certificates, and the service reads them only at start.
- **Anchors go out one at a time**, and each one takes about 2.2 seconds, because the test network's orderer waits two seconds for each block. A case with 15 anchored events needs about 35 seconds.
- `dispatch(db, providers)` opens its own short transactions, so commit test rows before calling it. It does nothing while another call runs in the same process.
- Fabric lives inside one checkout (`infra/fabric/fabric-samples/`, ignored by git), but its container names are shared by the whole machine. Run it from one checkout at a time. Moving that folder to another checkout while the network is down saves the 170 MB download.

The core changes T1-E asked for (`make dev-ledger`, the two `FABRIC_*` names, adapters checked at start-up, the extra rule in SDD 12.5) were made at the merge.

## Applicant web (T1-A) → T0, T1-B, T1-F, T2

**What the API doesn't provide.** The screens work around each of these, so none blocks the merge.

| Missing | What the applicant sees today | Possible change |
|---|---|---|
| Whether the interview location was already read | The browser tab remembers it. A new device or tab asks again | A date on `ApplicationView` |
| Whether the last officer call was dropped | "A new call is needed" shows until the page is reloaded, then the normal waiting screen | `DROPPED` in `KycReadiness.blocked_reason` |
| Why the KYC location failed | After a reload the page can't tell "outside India" from "no location". The advice after a new attempt is exact | Two blocked reasons |
| The co-applicant's language | Kept in that browser only, because `PUT /me/language` is for applicants | Allow both roles |
| Captions in the officer's call | None. `lk.transcription` exists only in interview rooms | Outside v1, unless the owner wants it |

**T1-B**
- "Talk to a person" sends a normal turn with fixed words from `interview.personWords`. All three were checked against `phrases.intent`. In a video call it goes through the same `POST /me/interviews/{id}/turns`.
- After a language switch in a video call, the page leaves the room and joins again with a new token. The worker's `participant_connected` handler then greets in the new language.
- Chat is offered when `cv_status` is `unavailable`, when the agent leaves, when the room is lost, or 10 s after joining without any `cv_status`.

**T1-F**
- `POST /me/kyc/join` is called after the location check and the camera preview, once `kyc.can_join` is true. Without `simulated`, the page joins with camera and microphone.
- The page never rejoins a call that was cut. If the officer doesn't end the session as `DROPPED`, the applicant stays on "The call has ended".
- An applicant who refused `VIDEO_RECORDING` still reaches the officer's call. `recording: false` hides the recording indicator.
- `messages/messages.d.ts` makes unknown text keys a compile error in the whole web app.

**T2.** `e2e/applicant-mock.ts` is a typed stand-in for the API. `e2e/applicant.config.ts` starts its own server on port 3110.

## From T1-F (staff)

**For T1-A (applicant KYC page).** `POST /me/kyc/join` answers 409 `KYC_NOT_READY` with `details.reason` (`LOCATION_NEEDED` or `LOCATION_REVIEW`), 409 `APPLICANT_CONSENT_MISSING` with `details.purposes`, 409 `INVALID_TRANSITION` before the officer starts, and 503 if recording can't start. Save a `KYC` device check after the officer starts, then join. A repeated `Idempotency-Key` gives `ALREADY_PROCESSED`, so use a new one to rejoin. A dropped call returns to `KYC_QUEUED`.

**For T1-E.** `GET /staff/metrics` and the admin page already show the outbox counts. The retry button calls `POST /staff/ledger/retry`.

The core changes T1-F asked for (a second tab no longer drops a KYC call, separate commands for each browser test set) were made at the merge.
