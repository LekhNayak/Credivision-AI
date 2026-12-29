# Spec changes

Process: SDD section 17.4. Newest decisions go at the bottom. Status is one of
`OWNER-APPROVED`, `AGENT-APPROVED` (small fix, allowed by the owner) or `ASK OWNER`.

## SC-01: Product scope and `product_code` (OWNER-APPROVED, 2026-12-26)

- v1 supports only an education loan with one co-applicant.
- `applications.product_code` is added. `EDUCATION` is the only allowed value, enforced by the API and by a database check.
- Interview fields and required documents live in `apps/api/app/products/education.yaml`. Policy rules live in `apps/api/app/decision/policies/edu-demo-1.0.yaml`, which names its product.
- No other products, product picker or generic framework.
- SDD: 1.3, 4.2, 5. Affects: all cards.

## SC-02: File names (AGENT-APPROVED)

The owner's files are `credivision_ai_SDD.md` and `THEME.md`. The repo keeps those names. The SDD layout now matches, because CI file systems are case-sensitive.

## SC-03: Paths nobody owned (AGENT-APPROVED)

Sections 6 and 8.1 had no backend owner, and the ledger client had no home. New folders:

| Path | Owner | Contents |
|---|---|---|
| `apps/api/app/entry/` | T0 | Links, sessions, consent, device checks, contact, withdrawal, staff sign-in, admin links |
| `apps/api/app/ledger/` | T1-E | Real `LedgerClient` and the outbox worker |
| `apps/api/app/products/` | T0 | Per-product config and field validation |
| `apps/api/app/verification/` | T1-D | Also owns confirmation (CNF-01 to CNF-05) and check orchestration |

## SC-04: Columns and tables added to section 5 (AGENT-APPROVED)

| Addition | Why |
|---|---|
| `applications.flags`, `scenario_id`, `claimed_by`, `claimed_at`, `state_changed_at` | LOCATION_REVIEW and officer handling, MOC-02, OFF-06, OFF-01 |
| `access_links.person_id`, `revoked_at` | ENT-04 replacement links |
| `interview_sessions.state_json`, `transcript_turns.seq`, `response_json` | INT-07 clarification counts, ordering, INT-13 replay |
| `field_snapshots` table | CNF-05 needs an immutable snapshot. The app role cannot `UPDATE` it |
| `documents.reject_code`, `created_at`; `checks.subject_role`; `reviews.reason_codes` | DOC-04, two people per case, OFF-04 |
| `kyc_sessions.egress_id`, `location_json`, `created_at`, `started_at`, `ended_at` | KYC-07, KYC-08 |
| `offers.decision_id`, `created_at` | Traceable terms |
| `staff_users.display_name`, `session_epoch` | AUD-02 officer identity; sign-out invalidates sessions |

## SC-05: Endpoints missing from section 15.2 (AGENT-APPROVED)

Each one is needed by a requirement already in the SDD.

| Endpoint | Needed by |
|---|---|
| `GET /me/consents` | CON-05 view consent |
| `PUT /me/language` | VOI-05 switch language |
| `GET /me/interviews/current` | ENT-04, VOI-06 resume |
| `POST /me/fields/manual-entry` | CON-03, INT-14 manual route |
| `GET /me/offer/kfs.pdf` | OFR-05 |
| `GET /files/{token}` | SEC-05 signed links for local storage |
| `GET /staff/me` | Role-aware staff screens |
| `GET /staff/applications` | Admin needs a list to replace links |
| `POST /staff/applications/{id}/release` | OFF-06 |
| `POST /staff/applications/{id}/checks/retry` | Section 10.2: officer requests a retry |
| `POST /staff/applications/{id}/reveal` | OFF-07 |
| `GET /staff/documents/{id}/url` | OFF-02, SEC-05 |
| `GET /staff/kyc-sessions/{id}`, `GET .../recording`, `POST .../captures` | AUD-02, KYC-04 |
| `GET /internal/interviews/{id}` | VOI-06, VOI-07 repeat the last question |

`/internal/*` and `/health/*` sit at the server root, outside `/api/v1`. The web proxy forwards only `/api/v1`, so internal routes are never public (SEC-08).

## SC-06: Environment variables added to section 15.3 (AGENT-APPROVED)

| Name | Why |
|---|---|
| `DATABASE_ADMIN_URL` | Migrations and LED-06 need a privileged role. The app role cannot change audit rows |
| `API_INTERNAL_URL` | The web server proxies to the API |
| `LEDGER_SERVICE_TOKEN` | LED-01 internal authentication |

## SC-07: Clarified behaviour (AGENT-APPROVED)

These settle points the SDD left open. None changes a stated requirement.

1. **Who gives which consent.** Applicant: `DATA_PROCESSING`, `AI_INTERVIEW`, `VIDEO_RECORDING`, `LOCATION`, `FACE_CHECK`. Co-applicant: `DATA_PROCESSING`, `BUREAU_CHECK`, `ACCOUNT_AGGREGATOR`. The policy uses only the co-applicant's bureau and income data, so the applicant is not asked for it.
2. **Required consent.** Only `DATA_PROCESSING` is required to continue. Refusing AI, video, recording, location or face checks marks the case for an officer. Refusing bureau or income checks counts as "unavailable", which refers the case.
3. **When `CHECKING` starts.** After the co-applicant has consented, given contact details, uploaded a PAN card and answered the income link.
4. **Mock scenarios.** An admin picks a scenario when creating the application. Mocks read only that ID, so results are repeatable.
5. **Two sessions in one browser.** Applicant, co-applicant and staff use separate cookies. `X-Session-Role` says which `/me` cookie to use. The cookie still does the authentication.
6. **`Idempotency-Key`** is not required for sign-in, sign-out, link exchange, internal routes or webhooks.
7. **Decline after a retry.** A retried check may produce a hard decline. The officer can then only reject.
8. **IP country.** v1 is local only, so real IP lookup has no provider. The adapter returns "unknown" for private addresses, and the officer sees that.

## SC-08: Only fictional PANs are accepted (AGENT-APPROVED)

Section 14.1 forbids real PANs. The fourth letter of a real PAN is a holder type and is never `Z`. The API therefore accepts only `AAAZA9999A` shapes, for example `ABCZE1234F`, so a real PAN can't be stored by mistake.

## SC-09: Two more adapters in section 4.3 (AGENT-APPROVED)

- `VideoProvider`: LiveKit is an external dependency, and the suite must run without it. With no `LIVEKIT_URL`, calls and recordings are simulated and labelled.
- `IpCountryProvider`: used by LOC-02 and KYC-02. See SC-07, point 8.

## SC-10: Ports (AGENT-APPROVED)

Web 3100, API 8100, ledger service 8200, PostgreSQL 15432, Redis 16379. These avoid other local projects and the port ranges Windows reserves.

## SC-11: Groq for the LLM, Gnani for voice (OWNER-APPROVED, 2026-12-26)

The owner replaced Claude with Groq (Qwen or GPT-OSS 120B) and Sarvam with Gnani. Facts below come from the Groq and Gnani docs and the plugin's source, read on 2026-12-26. Nothing has been run against either live service yet.

| Part | Now | Why |
|---|---|---|
| Answer extraction | Groq `openai/gpt-oss-120b` | A Groq production model with strict JSON schema output |
| Reading documents | Groq `qwen/qwen3.8-27b` | It accepts images; GPT-OSS does not. It is not on Groq's production list, so Groq may withdraw it at short notice |
| Speech to text | Gnani `prisma-v3.0`, streaming, format `verbatim` | Hindi, Marathi, English and mixed speech. `verbatim` keeps amounts as spoken, so Python still checks them itself (INT-05) |
| Text to speech | Gnani `timbre-v3.0`, voice `Sunaina` | One documented voice that Gnani recommends for all three languages. `GNANI_TTS_VOICE` changes it |
| Plugin | `livekit-plugins-gnani`, published by LiveKit | Same version as `livekit-agents` |

- `GROQ_MODEL` switches extraction to `qwen/qwen3.8-27b`. The evaluation set (16.3) should pick the winner once there is a key.
- **VOI-03 stays:** the plugin sends start and end of speech, so no separate voice detector is needed.
- **VOI-05:** Gnani sends final transcripts only. Captions of the applicant appear after each sentence, not word by word.
- **VOI-07 is reworded:** the plugin reconnects by itself after an idle close. A failed stream still needs a new stream and a repeated question.
- Environment: `SARVAM_API_KEY` and `SARVAM_SPEAKER_*` are replaced by `GNANI_API_KEY`, `GNANI_STT_MODEL`, `GNANI_TTS_MODEL` and `GNANI_TTS_VOICE`. `LLM_API_KEY` and `LLM_MODEL` become `GROQ_API_KEY` and `GROQ_MODEL`. `LLM_PROVIDER` is `fake` or `groq`.
- SDD: 4, 4.1, 7.5, 15.3, 17.5, 20, 21. Affects: T1-B, T1-D, T3.
- One Groq key is used. Groq counts rate limits per organisation, so extra keys from the same organisation add no quota, and the app does not rotate keys.
- Checked live on 2026-12-26 without sending any audio or text: Groq accepts the key and offers both models. Gnani accepts the key and opens `prisma-v3.0` streams for `hi-IN`, `mr-IN` and `en-IN`. Its raw socket refuses `hi-IN,en-IN` in `language_code`; the LiveKit plugin sends `indic-auto` with candidate languages instead, so the list in 7.5 is correct.
- **Owner decisions, 2026-12-26:** voice `Sunaina` on `timbre-v3.0`. Paid live tests are approved once T1-B and T1-D are merged, for exactly this: the 60 fictional transcripts through both Groq models, a few synthetic documents through Qwen, and one short Gnani speech test per language. Anything more needs a new approval.

## SC-12: Offer and loan details the SDD left open (AGENT-APPROVED)

1. **Days used** in OFR-08 are India calendar dates. The disbursal day counts and the exit day doesn't, so leaving on the same day costs only the principal.
2. **Deadlines:** offers and cooling-off windows end at 23:59:59 India time. Working days are Monday to Friday, without the policy's holidays.
3. **Lower offers** give one of four reasons: capacity, course cost, product maximum, or rounding down to a whole thousand.
4. **The KFS PDF** uses the applicant's current language.
5. **The loan row** is created when the worker simulates disbursal, about two seconds after acceptance.
6. **Withdrawing `DATA_PROCESSING` after acceptance** ends the consent. The simulated loan stays on record, because section 3.1 allows withdrawal only before `ACCEPTED`.

## SC-13: Turborepo for local development (OWNER-APPROVED, 2026-12-26)

The owner asked for one command that starts every local service on its own port, with switchable logs. Turborepo is added for local development only. Nothing about deployment, ports or the directory layout changes. The full request and the plan are in `docs/tasks/turborepo.md`. It starts after Phases 1 to 6 are merged and before Phase 7.

## SC-14: Reveal reasons are codes (AGENT-APPROVED)

OFF-07 asks for a reason and an audit event when an officer reveals a masked value. The contract took free text. Section 14.3 says audit payloads hold references and codes only, and free text could carry personal data into a permanent record. `POST /staff/applications/{id}/reveal` now takes `CONTACT_APPLICANT`, `VERIFY_IDENTITY`, `RESOLVE_MISMATCH` or `APPLICANT_REQUEST`. Affects: T1-F.

## SC-15: One anchored event per sequence number (AGENT-APPROVED)

The chaincode also refuses a second event for a sequence number that an application has already anchored. Without this, someone with database access could replace an event, give it a new ID and have the replacement anchored as if it were real. `FABRIC_ORG_PATH` and `FABRIC_PEER_ENDPOINT` are added as optional settings. SDD: 4.1, 12.5, 15.3.

## SC-16: Qwen extracts the answers (OWNER-APPROVED, 2026-12-26)

The evaluation ran the same 60 transcripts through both Groq models. `qwen/qwen3.8-27b` saved more critical fields correctly in every language (English 22 of 23, Hindi 20, Marathi 19) than `openai/gpt-oss-120b` (20, 19 and 15), and it saved no wrong critical value. The owner switched to it. It replaces the default in SC-11.

Trade-offs: it costs more per token, it shares its daily request limit with document reading, and it is not on Groq's production list. `GROQ_MODEL` switches back. SDD: 4.1, 20.

## SC-17: No demo notice on the screens (OWNER-APPROVED, 2026-12-29)

The owner asked to remove the "Demo: use fictional data only" bar from every page. UX-07 required it, so its three tests went with it: two for the bar itself, and one that checked it never covered the focused control. Nothing else is sticky. The "Simulated" labels on checks, calls, recordings, the ledger and the loan stay. The rule to use only fictional data (14.1) stays too. Before anyone but the owner can open the app, decide again whether visitors need to be told that this is not a real lender. SDD: 13.3, 18.

## SC-18: A number that Python reads clearly beats the LLM (OWNER-APPROVED, 2026-12-29)

INT-05 asked again whenever Python and the LLM read a number differently. In three of the four Marathi misses Python was right and the LLM was wrong. The owner decided that Python's value is used when the number is clear. While building it, "clear" was set to mean all of these:

- Every word in the quote is a number, currency, month, "month" or "year". A word Python doesn't know may be a misheard "half": it reads "सारे तीन लाख" as 3 lakh.
- The turn holds no "no" or "not", which may take a number back.
- For amounts, the two values are within a factor of two. A bigger gap is another meaning, such as a yearly income in answer to an earlier question.

Anything else is asked again, as before. The LLM still needs a confidence of 0.80 on critical fields (INT-06), and the applicant still confirms every critical field (CNF-03). The test that expected a question after 3 lakh against "साढ़े तीन लाख" now expects 3.5 lakh, and a new one covers values that are far apart.

This also fixed a mistake: the ₹1 rounding allowance applied to months too, so durations less than 100 months apart counted as equal, and Python's was saved without a question. SDD: 7.3.
