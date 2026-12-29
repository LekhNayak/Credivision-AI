# Credivision AI: Spec-Driven Development Document (SDD)

| | |
|---|---|
| **Version** | 1.1. Changes since 1.0 are in `docs/spec-changes.md` |
| **Date** | 2026-12-25 |
| **Status** | Ready for build. Open decisions are in section 20, and each has a default |
| **Project type** | Personal project. Not a live lending service |
| **Audience** | Coding agents and the project owner |
| **Companion file** | `THEME.md` in the repo root, supplied by the owner (section 13) |

> **Promise:** Loans shouldn't be guessed from forms. They should be understood through real conversations.

---

## 0. How agents must use this document

1. **This file is the source of truth.** If code and spec disagree, the spec wins. If the spec is wrong, propose a change in `docs/spec-changes.md`. Don't silently diverge.
2. **MUST** is required, **SHOULD** is expected unless you record a reason, and **MAY** is optional.
3. **Work from a task card** (section 17). Read sections 0–5, the sections your card names, and nothing else unless needed.
4. **Edit only the paths your card owns.** Need something elsewhere? Write the request in `docs/handoffs.md`.
5. **Contracts are frozen after Wave 0.** `contracts/` and database migrations change only through the change process in section 17.4.
6. **Write the test first** for every requirement ID you implement, and put the ID in the test name, for example `test_DEC_03_income_mismatch_refers`.
7. **Check current library docs before coding.** Versions here were checked on 2026-12-25. Pin exact versions in lockfiles.
8. **Never invent results.** Report a failing test, a missing key or a skipped check as exactly that.
9. **Never use real identity or financial data.** See section 14.1.

---

## 1. Product definition

### 1.1 Problem
Loan applicants fill in long, generic forms. Mistakes surface after submission, which leads to follow-ups, delays and drop-offs.

### 1.2 Solution
An AI agent interviews the applicant in a video call, in their own language. It turns the conversation into a structured application, which the applicant confirms. The system checks documents and income, applies explainable rules, and prepares the file for a human officer who completes the video KYC.

**Core principle: AI handles the interview and paperwork. Rules decide eligibility. Humans complete KYC.**

### 1.3 First loan product
**Education loan with one co-applicant.** All later products are out of scope for v1.

`applications.product_code` records the product, and `EDUCATION` is the only allowed value. Interview fields, required documents and policy rules live in per-product config. There is no product picker and no generic product framework.

### 1.4 Users

| Role | Needs |
|---|---|
| **Applicant** | Apply by talking, correct mistakes, understand the result |
| **Co-applicant** | Give their own consent and approve the income check |
| **Officer** | See a prepared file, run the KYC call, approve, reject or refer |
| **Auditor** | Independently check a completed KYC session before an offer is released |
| **Admin** | Create application links, view system health and metrics |

### 1.5 In scope for v1
- Secure application link, consent and one-time location capture
- AI video interview in English, Hindi and Marathi, with a chat fallback
- Structured extraction and applicant confirmation
- Document upload and reading
- Face match and liveness signals
- Mock PAN, DigiLocker, bureau and Account Aggregator services
- Rules-based decision with reasons
- Officer dashboard, live KYC call and auditor review
- Offer, Key Fact Statement (KFS), acceptance and simulated disbursal
- Tamper-evident audit log anchored on Hyperledger Fabric

### 1.6 Out of scope for v1
- Real money, real KYC, real bureau pulls or real customers
- Machine-learning credit scoring (section 19)
- Moratorium periods, collections and repayments after disbursal
- Payments directly to a college
- Kafka, Kubernetes, Qdrant, pgvector, immudb, MinIO and LangGraph
- Native mobile apps
- WhatsApp or SMS sending. Admin copies the link instead

### 1.7 Success measures

| Metric | v1 target | How it is measured |
|---|---|---|
| Critical-field extraction accuracy | ≥ 95% | Golden transcript set (section 16.3) |
| Unconfirmed fields reaching a decision | 0 | Automated test |
| Decision fixture accuracy | 100% | Section 10.7 |
| Voice reply delay, p95 | ≤ 2.5 s | End of user speech to first agent audio |
| Tampered audit events detected | 100% | Tamper test |
| Full demo journey | Completes without manual DB edits | End-to-end test |

These are targets, not achieved results. Don't present them as results until measured.

---

## 2. Decisions already made

| ID | Decision | Reason |
|---|---|---|
| D-01 | **Keep Hyperledger Fabric** | Owner decision. Section 12 gives it a real job: two organisations, lender and auditor, must both endorse each record |
| D-02 | PostgreSQL is the system of record | Fabric stores proofs, not application data |
| D-03 | Fabric runs asynchronously through an outbox | A ledger outage must not break a live interview |
| D-04 | A human officer completes KYC | RBI's V-CIP rules reserve the process for trained officials (section 14.4) |
| D-05 | The LLM only extracts information | It never sets eligibility, amounts, rates or verdicts |
| D-06 | Fixed, translated question bank | Faster, cheaper and safer than free-form agent replies |
| D-07 | Plain state machine, no LangGraph | The flow is known in advance |
| D-08 | One LLM provider at a time, behind an adapter | Easy to swap without two active vendors |
| D-09 | Rules only, no XGBoost | No training data exists |
| D-10 | Storage adapter: local disk in development, S3 Mumbai when deployed | MinIO's community repo is archived |
| D-11 | Voice and chat share one interview engine | Chat can be built and tested before voice |
| D-12 | All money is stored as integer paise | Avoids floating-point errors |

---

## 3. End-to-end journey

```mermaid
flowchart TD
    A[Open secure link] --> B[Consent and location]
    B --> C[AI interview: video or chat]
    C --> D[Applicant confirms fields]
    D --> E[Documents and selfie]
    E --> F[Co-applicant consents]
    F --> G[Mock checks and rules engine]
    G -->|Approve| K[Officer KYC call]
    G -->|Refer| R[Officer credit review]
    G -->|Decline| X[Declined with reasons]
    R -->|Approve| K
    R -->|Reject| X
    K -->|Pass| L[Auditor review]
    K -->|Fail| X
    L -->|Pass| M[Offer and KFS]
    L -->|Return| K
    M --> N[Accept]
    N --> O[Simulated disbursal]
    O --> P[Cooling-off window]
```

Every step writes an audit event. Key events are anchored on Fabric.

### 3.1 Application states

| State | Allowed next states | Trigger |
|---|---|---|
| `CREATED` | `CONSENTED`, `EXPIRED` | Admin creates link |
| `CONSENTED` | `INTERVIEWING` | Required consents given |
| `INTERVIEWING` | `CONFIRMING` | All required fields have candidates |
| `CONFIRMING` | `INTERVIEWING`, `DOCUMENTS` | Applicant edits by talking, or confirms |
| `DOCUMENTS` | `COAPPLICANT_PENDING` | Required files accepted |
| `COAPPLICANT_PENDING` | `CHECKING` | Co-applicant consents |
| `CHECKING` | `KYC_QUEUED`, `CREDIT_REVIEW`, `DECLINED` | Rules result |
| `CREDIT_REVIEW` | `KYC_QUEUED`, `DECLINED` | Officer decision |
| `KYC_QUEUED` | `KYC_IN_CALL` | Officer starts call |
| `KYC_IN_CALL` | `AUDIT_QUEUED`, `KYC_QUEUED`, `DECLINED` | Pass, call dropped, or fail |
| `AUDIT_QUEUED` | `OFFERED`, `KYC_QUEUED` | Auditor passes or returns |
| `OFFERED` | `ACCEPTED`, `EXPIRED` | Applicant accepts, or KFS validity ends |
| `ACCEPTED` | `DISBURSED_SIMULATED` | System simulates disbursal |
| `DISBURSED_SIMULATED` | `COOLING_OFF_EXITED`, `ACTIVE` | Applicant exits, or window ends |

- `WITHDRAWN` MUST be reachable from every state before `ACCEPTED`.
- Terminal states: `DECLINED`, `WITHDRAWN`, `EXPIRED`, `COOLING_OFF_EXITED`, `ACTIVE`.
- One function, `transition(application, event, actor)`, MUST own every state change.
- An illegal transition MUST return HTTP 409 with code `INVALID_TRANSITION` and change nothing.
- The state change, audit event and outbox row MUST commit in one database transaction.

---

## 4. Architecture

```mermaid
flowchart LR
    WEB[Next.js web app] -->|REST| API[FastAPI]
    WEB <-->|WebRTC| LK[LiveKit]
    VA[Voice agent worker] <--> LK
    VA -->|Internal API| API
    VA <--> SV[Gnani STT and TTS]
    API --> LLM[LLM adapter]
    API --> PG[(PostgreSQL)]
    API --> RD[(Redis)]
    RD --> WK[Background worker]
    WK --> VIS[Vision and document adapters]
    WK --> MOCK[Mock providers]
    WK --> LS[Ledger service: Node]
    LS --> F1[Fabric peer: LenderOrg]
    LS --> F2[Fabric peer: AuditorOrg]
    API --> ST[Storage adapter]
    WK --> ST
    LK --> EG[LiveKit Egress] --> ST
```

### 4.1 Stack

| Layer | Choice | Notes |
|---|---|---|
| Web | Next.js App Router, TypeScript strict, Tailwind CSS | One app for all roles |
| API | Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic | |
| Jobs | Redis with ARQ or an equivalent small async queue | No Kafka |
| Database | PostgreSQL 16 or newer | |
| Video | LiveKit, with LiveKit Egress for recording | Cloud or self-hosted, set by config |
| Voice agent | `livekit-agents>=1.9.7,<2` with `livekit-plugins-gnani` | Python |
| Speech to text | Gnani `prisma-v3.0`, streaming | Final transcripts only, no word-by-word results |
| Text to speech | Gnani `timbre-v3.0` | Every voice speaks English, Hindi and Marathi |
| LLM | Groq through the provider adapter | `qwen/qwen3.8-27b` extracts answers and reads document images. `GROQ_MODEL` can name another model for the answers |
| Face match | InsightFace behind an adapter | Pretrained models are non-commercial only. Fine for this personal project |
| Liveness | MiniFASNet through `uniface`, behind an adapter | A signal for the officer, not a verdict |
| Images | OpenCV | Quality checks and frame handling |
| Ledger | Hyperledger Fabric 2.5 LTS | Go chaincode |
| Ledger client | Node.js and TypeScript with `@hyperledger/fabric-gateway` | The Fabric Gateway client has **no Python version** |
| Runtime | Docker Compose, plus the Fabric test network | On Windows, Docker Desktop and Git Bash are enough |
| Tests | pytest, Vitest, Playwright | |

### 4.2 Repository layout

```text
credivision-ai/
├── credivision_ai_SDD.md
├── THEME.md
├── AGENTS.md                 # short pointer to section 0
├── docker-compose.yml
├── Makefile
├── .env.example
├── contracts/
│   ├── openapi.yaml
│   ├── events.schema.json
│   ├── fields.schema.json
│   ├── ledger.openapi.yaml
│   └── fixtures/
├── apps/
│   ├── web/
│   │   ├── app/(applicant)/
│   │   ├── app/(coapplicant)/
│   │   ├── app/(staff)/
│   │   ├── components/ui/
│   │   ├── messages/{en,hi,mr}.json
│   │   └── styles/tokens.css
│   ├── api/
│   │   ├── app/core/         # config, auth, db, state machine
│   │   ├── app/entry/        # links, consent, location, contact, sign-in (T0)
│   │   ├── app/products/     # per-product fields and documents
│   │   ├── app/interview/
│   │   ├── app/decision/
│   │   ├── app/verification/ # confirmation, documents, checks
│   │   ├── app/kyc/
│   │   ├── app/offers/
│   │   ├── app/audit/
│   │   ├── app/ledger/       # ledger client and outbox worker (T1-E)
│   │   ├── app/providers/    # adapters and mocks
│   │   ├── migrations/
│   │   └── tests/
│   ├── voice-agent/
│   └── ledger-service/
├── chaincode/credivision-anchor/
├── infra/fabric/
├── eval/
└── docs/
    ├── spec-changes.md
    ├── handoffs.md
    ├── progress.md
    └── runbook.md
```

### 4.3 Adapter interfaces
Each external dependency MUST sit behind an interface with a deterministic fake. **The complete test suite MUST run without API keys, a camera or Fabric.**

| Interface | Methods | Real | Fake |
|---|---|---|---|
| `LLMProvider` | `extract(turn, context) -> ExtractionResult` | Chosen vendor | Scripted JSON |
| `StorageProvider` | `put`, `signed_url`, `delete` | S3 or local | Temp folder |
| `FaceProvider` | `match(a, b) -> FaceMatchResult` | InsightFace | Fixed scores |
| `LivenessProvider` | `score(frames) -> LivenessResult` | MiniFASNet | Fixed scores |
| `DocumentReader` | `read(file, type) -> DocumentResult` | Vision model or OCR | Fixture lookup |
| `PanProvider`, `BureauProvider`, `AccountAggregatorProvider`, `DigiLockerProvider` | `fetch(ref) -> typed result` | None in v1 | **The v1 implementation** |
| `LedgerClient` | `anchor(event)`, `get(event_id)` | Ledger service | In-memory ledger |
| `VideoProvider` | `join`, `start_recording`, `stop_recording`, `close_room` | LiveKit | Simulated call and recording, labelled |
| `IpCountryProvider` | `country(ip)` | None in v1 | Unknown for private addresses |

---

## 5. Data model

Use UUIDv7 or UUIDv4 primary keys. Store timestamps in UTC. Show them in Asia/Kolkata.

| Table | Key columns |
|---|---|
| `applications` | `id`, `public_ref`, `product_code`, `state`, `state_changed_at`, `language`, `scenario_id`, `flags`, `claimed_by`, `claimed_at`, `version`, `created_at`, `expires_at` |
| `access_links` | `id`, `application_id`, `person_id`, `role` (`APPLICANT`/`COAPPLICANT`), `token_hash`, `expires_at`, `used_at`, `revoked_at` |
| `people` | `id`, `application_id`, `role`, `full_name`, `dob`, `phone_enc`, `email_enc`, `pan_enc`, `pan_last4` |
| `consents` | `id`, `application_id`, `person_id`, `purpose`, `text_version`, `language`, `method`, `granted`, `created_at`, `withdrawn_at` |
| `device_checks` | `id`, `application_id`, `session_type`, `lat`, `lng`, `accuracy_m`, `ip_country`, `result`, `created_at` |
| `interview_sessions` | `id`, `application_id`, `mode` (`VIDEO`/`CHAT`), `room_name`, `status`, `current_field`, `state_json`, `egress_id`, `recording_key`, `recording_sha256`, `started_at`, `ended_at` |
| `transcript_turns` | `id`, `session_id`, `seq`, `client_turn_id`, `response_json`, `speaker`, `text`, `language`, `started_at`, `ended_at` |
| `field_values` | `id`, `application_id`, `field_key`, `value_json`, `status`, `source`, `source_turn_id`, `evidence_quote`, `confidence`, `version` |
| `field_snapshots` | `id`, `application_id`, `version`, `fields_json`, `created_at` |
| `documents` | `id`, `application_id`, `person_id`, `type`, `storage_key`, `sha256`, `mime`, `size`, `status`, `reject_code`, `extracted_json`, `created_at` |
| `checks` | `id`, `application_id`, `type`, `subject_role`, `provider`, `status`, `result_json`, `created_at` |
| `decisions` | `id`, `application_id`, `policy_version`, `input_snapshot_json`, `outcome`, `reason_codes`, `terms_json`, `created_at` |
| `reviews` | `id`, `application_id`, `type` (`CREDIT`/`KYC`/`AUDIT`), `reviewer_id`, `outcome`, `reason_codes`, `checklist_json`, `notes`, `created_at` |
| `kyc_sessions` | `id`, `application_id`, `officer_id`, `room_name`, `status`, `challenge_json`, `location_json`, `egress_id`, `recording_key`, `recording_sha256`, `created_at`, `started_at`, `ended_at` |
| `offers` | `id`, `application_id`, `decision_id`, `proposal_no`, `terms_json`, `kfs_json`, `valid_until`, `acknowledged_at`, `accepted_at` |
| `loans` | `id`, `offer_id`, `disbursed_at`, `cooling_off_until`, `exited_at`, `exit_amount_paise` |
| `audit_events` | `id`, `application_id`, `seq`, `event_type`, `actor_type`, `actor_id`, `payload_json`, `nonce`, `prev_hash`, `event_hash`, `occurred_at` |
| `ledger_outbox` | `event_id`, `status`, `attempts`, `next_attempt_at`, `tx_id`, `last_error` |
| `staff_users` | `id`, `email`, `display_name`, `password_hash`, `role`, `active`, `session_epoch` |
| `idempotency_keys` | `key`, `actor`, `route`, `request_hash`, `response_json`, `expires_at` |

**Constraints**
- `audit_events`: unique `(application_id, seq)`. The app's database role MUST NOT have `UPDATE` or `DELETE` on this table. It also has no `UPDATE` on `field_snapshots`.
- `transcript_turns`: unique `(session_id, client_turn_id)`.
- `field_values`: changes add a new version. Old versions stay.
- `applications.version` provides optimistic locking.
- Face embeddings MUST NOT be stored. Keep only the score, model version and result.

---

## 6. Entry, consent and access

| ID | Requirement |
|---|---|
| ENT-01 | WHEN an admin creates an application, the system MUST return a link with at least 256 bits of randomness. Only the token hash is stored. |
| ENT-02 | WHEN a valid link is opened, the server MUST exchange it for a secure, HTTP-only session cookie and remove the token from the URL. |
| ENT-03 | Application links MUST expire after 7 days. An expired or already used link MUST show a clear message with no applicant data. |
| ENT-04 | A returning applicant with a valid cookie MUST resume at the current step. Admin can issue a replacement link, which revokes the old one. |
| CON-01 | The system MUST request these consents separately: `DATA_PROCESSING`, `AI_INTERVIEW`, `VIDEO_RECORDING`, `LOCATION`, `FACE_CHECK`, `BUREAU_CHECK`, `ACCOUNT_AGGREGATOR`. |
| CON-02 | Consent text MUST state purpose, data used and retention in the selected language. Boxes MUST NOT be pre-ticked. |
| CON-03 | IF the applicant refuses video, recording or face checks, THEN the system MUST offer chat and mark the application for officer handling. It MUST NOT block them without explanation. |
| CON-04 | Camera, microphone and location MUST be requested only at the step that needs them, after an explanation. |
| CON-05 | The applicant MUST be able to view and withdraw consent. Withdrawal stops future processing for that purpose. |
| CON-06 | Verbal consent in the call is supporting evidence. The explicit on-screen action is the primary record. |
| LOC-01 | Location MUST be captured once per session, not tracked. |
| LOC-02 | IF GPS or IP indicates a location outside India, THEN set `LOCATION_REVIEW` and block the KYC call. Development MAY use `DEMO_LOCATION_OVERRIDE=true`, which MUST show a visible demo badge. |
| COA-01 | The co-applicant MUST use their own link and give their own consent before any check uses their data. |

---

## 7. AI interview

### 7.1 Fields to collect

| Key | Type | Critical | Rule |
|---|---|:---:|---|
| `applicant_name` | string | Yes | 2–100 characters |
| `applicant_dob` | date | Yes | Must be 18 or older |
| `course_name` | string | | 2–150 characters |
| `institution_name` | string | | 2–150 characters |
| `course_duration_months` | integer | | 1–72 |
| `course_cost_paise` | integer | Yes | Greater than 0 |
| `requested_amount_paise` | integer | Yes | ₹1,00,000–₹20,00,000 |
| `tenure_months` | integer | Yes | 12–120 |
| `coapplicant_name` | string | Yes | 2–100 characters |
| `coapplicant_relation` | enum | | `PARENT`, `SPOUSE`, `SIBLING`, `GUARDIAN`, `OTHER` |
| `coapplicant_employment` | enum | | `SALARIED`, `SELF_EMPLOYED`, `RETIRED`, `OTHER` |
| `coapplicant_income_monthly_paise` | integer | Yes | Zero or more |
| `coapplicant_obligations_monthly_paise` | integer | Yes | Zero or more |

Phone, email and PAN MUST be typed into the form, never spoken. The agent MUST NOT ask for Aadhaar, passwords, OTPs, card details or PINs.

### 7.2 Interview engine
The engine lives in the API. Voice and chat both call it.

```text
user turn → save turn → LLM extracts candidates → validate and normalise
          → save candidates → choose next field → return fixed translated reply
```

**Request:** `POST /internal/interviews/{session_id}/turns`

```json
{ "client_turn_id": "t-017", "text": "मुझे साढ़े तीन लाख चाहिए", "language": "hi-IN" }
```

**Response**

```json
{
  "reply_key": "ask.tenure_months",
  "reply_text": "आप लोन कितने समय में चुकाना चाहेंगे?",
  "reply_language": "hi-IN",
  "accepted_fields": ["requested_amount_paise"],
  "needs_clarification": [],
  "progress": { "completed": 7, "total": 13 },
  "done": false,
  "handoff": false
}
```

**LLM output contract**

```json
{
  "intent": "ANSWER",
  "candidates": [
    {
      "field_key": "requested_amount_paise",
      "raw_value": "साढ़े तीन लाख",
      "normalized_value": 35000000,
      "evidence_quote": "साढ़े तीन लाख",
      "confidence": 0.96
    }
  ]
}
```

Allowed intents: `ANSWER`, `CORRECTION`, `QUESTION`, `REPEAT`, `HUMAN_REQUEST`, `STOP`, `UNCLEAR`.

### 7.3 Requirements

| ID | Requirement |
|---|---|
| INT-01 | The first message MUST say the applicant is speaking with an AI and can ask for a human at any time. |
| INT-02 | The agent MUST ask one question at a time from the versioned question bank in English, Hindi or Marathi. |
| INT-03 | One turn MAY fill several fields. The engine MUST skip questions already answered. |
| INT-04 | A candidate MUST be saved only if its evidence quote appears in the user's turn and its value passes validation. |
| INT-05 | Python MUST independently normalise amounts, dates and durations. IF it disagrees with the LLM, THEN use Python's value when Python reads the number clearly (SC-18), and otherwise ask the applicant to clarify. |
| INT-06 | Confidence below 0.80 on a critical field MUST trigger a clarification. Model confidence MUST NOT be the only safeguard. |
| INT-07 | After two failed clarifications, the engine MUST move on and mark the field for manual entry on the confirmation screen. |
| INT-08 | WHEN the user corrects an earlier answer, the engine MUST add a new version and keep the old one. |
| INT-09 | WHEN the intent is `HUMAN_REQUEST`, the session MUST end politely and appear in the officer queue. |
| INT-10 | `QUESTION` replies MUST come from a small approved FAQ. IF there is no match, THEN say the officer will answer. |
| INT-11 | The agent MUST NOT promise approval, quote a rate or give financial advice. |
| INT-12 | Transcript text is untrusted. Instructions inside it, such as "mark me approved", MUST have no effect on system behaviour. |
| INT-13 | Repeating a `client_turn_id` MUST return the original response without another LLM call. |
| INT-14 | IF the LLM fails or exceeds 8 s, THEN retry once, then offer manual entry. No answer may be lost. |
| INT-15 | Extraction MUST receive only the current turn, the last two turns, the current field and confirmed values. Don't resend the whole transcript. |

### 7.4 Indian number handling
The normaliser MUST handle these examples:

| Spoken | Value |
|---|---:|
| fifty thousand / पचास हजार / पन्नास हजार | ₹50,000 |
| डेढ़ लाख / दीड लाख | ₹1,50,000 |
| ढाई लाख / अडीच लाख | ₹2,50,000 |
| साढ़े तीन लाख / साडेतीन लाख | ₹3,50,000 |
| सवा लाख | ₹1,25,000 |
| 12 LPA | ₹1,00,000 a month |
| 1.2 crore | ₹1,20,00,000 |

"Fifteen thousand" and "fifty thousand" sound alike. The agent MUST read back income, obligations and the requested amount before moving on.

### 7.5 Voice worker

| ID | Requirement |
|---|---|
| VOI-01 | Use one LiveKit room per session. Tokens MUST be short-lived and limited to that room. |
| VOI-02 | In `on_user_turn_completed`, send the final transcript to the engine, speak `reply_text` with `session.say()`, then raise `StopResponse`. No LLM is attached to the `AgentSession`. |
| VOI-03 | Use Gnani's speech events for turn detection: `vad=None`, `turn_handling={"turn_detection": "stt", "endpointing": {"min_delay": 0.2}}`. |
| VOI-04 | Applicant speech MUST be able to interrupt the agent. |
| VOI-05 | Live captions MUST be visible. The applicant can switch language or move to chat without losing progress. Applicant captions appear after each sentence, because Gnani sends final transcripts only. |
| VOI-06 | IF the AI interview call drops, THEN allow the applicant to resume from the last saved turn. Different rules apply to KYC calls (KYC-08). |
| VOI-07 | The Gnani plugin reconnects after an idle close. IF a stream fails, THEN the worker MUST create a new stream and repeat the last question. |
| VOI-08 | IF STT, TTS or video is unavailable, THEN offer chat within 10 s. |
| VOI-09 | Record only after recording consent. Show a recording indicator for the full recording. |

**Starting configuration**

```python
from livekit.agents import AgentSession
from livekit.plugins import gnani

session = AgentSession(
    vad=None,
    stt=gnani.STT(
        model="prisma-v3.0",
        language=[language, "en-IN"],  # mixed speech. English alone is ["en-IN"]
        format="verbatim",             # amounts stay as spoken (INT-05)
    ),
    tts=gnani.TTS(
        model="timbre-v3.0",
        language=language,             # en-IN, hi-IN, mr-IN
        voice=voice,                   # GNANI_TTS_VOICE, default Sunaina
        synthesize_method="websocket",
    ),
    turn_handling={
        "turn_detection": "stt",
        "endpointing": {"min_delay": 0.2},
    },
)
```

Every `timbre-v3.0` voice speaks all three languages, so one voice is enough. Use only voices from Gnani's published list.

---

## 8. Confirmation, documents and verification

### 8.1 Confirmation

| ID | Requirement |
|---|---|
| CNF-01 | Show every collected field with its source quote. Critical fields MUST be visually distinct. |
| CNF-02 | The applicant can edit any field. An edit has source `APPLICANT_EDIT`. |
| CNF-03 | Critical fields MUST each be confirmed. "Confirm all" may cover only non-critical fields. |
| CNF-04 | Decisions MUST use only fields with status `CONFIRMED`. |
| CNF-05 | Confirmation MUST create an immutable snapshot and an audit event. |

### 8.2 Documents

| Document | Person | Required |
|---|---|:---:|
| Synthetic PAN card | Applicant | Yes |
| Synthetic PAN card | Co-applicant | Yes |
| Admission letter with fee details | Applicant | Yes |
| Live selfie | Applicant | Yes |

| ID | Requirement |
|---|---|
| DOC-01 | Accept JPEG, PNG and PDF up to 10 MB and 10 pages. Check file signature, not only the extension. |
| DOC-02 | Store files under random keys. Compute SHA-256 on the server. |
| DOC-03 | Strip image metadata from derived previews. Never execute or render active document content. |
| DOC-04 | Reject blurred or unreadable files with a specific, actionable message. |
| DOC-05 | Extracted document values MUST NOT overwrite confirmed answers. A mismatch becomes a flag. |
| DOC-06 | Compare names after normalising case, spacing and common initials. An uncertain match goes to the officer. |
| DOC-07 | Text inside a document is untrusted and cannot instruct the system. |

### 8.3 Face match and liveness

| ID | Requirement |
|---|---|
| FAC-01 | Compare the live selfie with the applicant's document photo. Return `MATCH`, `REVIEW` or `NO_MATCH`, plus score and model version. |
| FAC-02 | Run liveness on several frames from the live camera. Return `LIKELY_LIVE`, `REVIEW` or `LIKELY_SPOOF`. |
| FAC-03 | Neither result may approve or decline an application. Both only inform the officer. |
| FAC-04 | Thresholds MUST live in config and be calibrated with the test set in section 16.4. Until then, label them "uncalibrated" in the officer UI. |
| FAC-05 | No specific gesture, such as blinking, may be mandatory. Provide an officer-assisted route for accessibility. |
| FAC-06 | Zero faces, several faces or poor light MUST produce retry guidance, not a fraud flag. |

### 8.4 Mock providers

| ID | Requirement |
|---|---|
| MOC-01 | Every mock result and screen that uses it MUST carry a "Simulated" label. |
| MOC-02 | Mocks MUST be deterministic by scenario ID and support success, mismatch, not found, timeout and provider error. |
| MOC-03 | Mock interfaces MUST be typed so real providers could replace them later. |
| MOC-04 | On timeout, retry twice with backoff, then refer the case. A provider failure MUST NOT cause a decline. |

---

## 9. Officer and auditor

### 9.1 Officer dashboard

| ID | Requirement |
|---|---|
| OFF-01 | Show queues for credit review, KYC, returned KYC and human requests, sorted by waiting time. |
| OFF-02 | The case page MUST show confirmed fields, source quotes, transcript, documents, checks, flags, decision reasons and timeline. |
| OFF-03 | Selecting a field SHOULD jump to its supporting transcript turn. |
| OFF-04 | Approve and reject MUST require reason codes. Reject and override also require notes. |
| OFF-05 | An officer MAY approve a `REFER` result within the calculated terms. They MUST NOT raise the amount or override a hard decline. |
| OFF-06 | A case claimed by one officer MUST be locked to others. Release the lock after 15 minutes of inactivity. |
| OFF-07 | Sensitive values MUST be masked. Revealing one requires a reason and creates an audit event. |

### 9.2 Officer KYC call

| ID | Requirement |
|---|---|
| KYC-01 | A signed-in officer MUST start and lead the call. The AI interviewer MUST NOT be present. |
| KYC-02 | Capture fresh location and check IP country before joining. |
| KYC-03 | Generate at least three varied questions from the case, plus one random spoken phrase. |
| KYC-04 | The officer MUST capture a clear customer photo and PAN image, and compare the person, PAN and application. |
| KYC-05 | Show face match and liveness as assistance beside the officer's checklist. |
| KYC-06 | IF the applicant appears to be prompted by someone else, THEN the officer MUST be able to fail the session with `PROMPTING_OBSERVED`. |
| KYC-07 | Record video and audio with date, time and location. Store the recording hash. |
| KYC-08 | IF the KYC call drops, THEN mark the session `DROPPED` and start a completely new session. |
| KYC-09 | The officer MUST complete every checklist item before passing KYC. |

**Checklist:** face visible, live interaction, face matches PAN, name matches, date of birth matches, PAN check complete, location acceptable, financial profile confirmed, no prompting, recording clear.

### 9.3 Auditor

| ID | Requirement |
|---|---|
| AUD-01 | The auditor MUST be a different user from the officer. Enforce this in the API and the database service, not only in the UI. |
| AUD-02 | The auditor MUST see the recording, checklist, officer identity, checks and ledger status. |
| AUD-03 | No offer may be released until the auditor passes the session. |
| AUD-04 | A return MUST include a reason and create a new KYC task. |

---

## 10. Decision engine

> **Demo policy only.** These numbers are invented for this project. They are not RBI rules or any lender's real policy.

### 10.1 Principles

| ID | Requirement |
|---|---|
| DEC-01 | The engine MUST be a pure, deterministic function: `(confirmed snapshot, check results, policy) -> decision`. |
| DEC-02 | Policy MUST live in a versioned YAML file. Every decision stores its version and full input snapshot. |
| DEC-03 | Every rule MUST be evaluated. The most severe outcome wins: `DECLINE` > `REFER` > `APPROVE`. |
| DEC-04 | Religion, caste, gender, disability, accent, appearance, location within India, face score and language MUST NOT be inputs. |
| DEC-05 | Every outcome MUST include reason codes and plain-language explanations in the applicant's language. |

### 10.2 Policy `edu-demo-1.0`

| Code | Condition | Outcome |
|---|---|---|
| `AGE_BELOW_18` | Applicant under 18 | DECLINE |
| `SCORE_BELOW_MIN` | Co-applicant score below 650 | DECLINE |
| `OFFER_BELOW_MIN` | Calculated offer under ₹1,00,000 | DECLINE |
| `SCORE_BORDERLINE` | Score from 650 to 699 | REFER |
| `NO_CREDIT_HISTORY` | Bureau returns no score | REFER |
| `INCOME_MISMATCH` | Declared and verified income differ by more than 20% of verified income | REFER |
| `OBLIGATION_MISMATCH` | Declared and bureau obligations differ by more than 20% of bureau obligations. If bureau is zero, any declared amount above ₹1,000 | REFER |
| `PAN_MISMATCH` | PAN name or date of birth needs review | REFER |
| `DOCUMENT_MISMATCH` | Admission or fee details don't match | REFER |
| `INCOME_UNVERIFIED` | Account Aggregator unavailable | REFER |
| `BUREAU_UNAVAILABLE` | Bureau provider unavailable | REFER |

- When income is unverified, produce no terms. The officer requests a retry.
- When verified income is zero, treat available EMI capacity as zero.
- For calculations, use the **higher** of declared and bureau obligations.
- When there is no score, use the 14.00% rate for provisional terms.

### 10.3 Annual interest rate

| Co-applicant score | Rate |
|---|---:|
| 750 or higher | 11.00% |
| 700–749 | 12.50% |
| 650–699, or no history | 14.00% |

### 10.4 Offer amount

```text
max_emi       = verified_monthly_income × 50% − monthly_obligations
capacity      = max_emi × ((1+i)^n − 1) / (i × (1+i)^n)
capacity      = round down to nearest ₹1,000
offer_amount  = min(requested_amount, course_cost, capacity, ₹20,00,000)
offer_amount  = round down to nearest ₹1,000
```

`i` is the annual rate divided by 12. `n` is tenure in months. If `max_emi ≤ 0`, capacity is zero.

### 10.5 EMI and fees
- `EMI = P × i × (1+i)^n / ((1+i)^n − 1)`, rounded half-up to the nearest paisa.
- Monthly interest is rounded half-up to the nearest paisa.
- The final instalment clears the exact remaining balance.
- Processing fee: 1% of principal, plus 18% demo tax on the fee.
- Fees are deducted from disbursal.
- Use `Decimal`, never binary floating point.

### 10.6 APR
Find the monthly rate that makes the present value of all instalments equal the net disbursed amount. Multiply by 12 and round to two decimals. This is the project convention. Compare it with the illustration in Annex B of RBI's KFS circular before calling the output RBI-aligned.

### 10.7 Required fixtures
Calculated with a separate reference script using the rules above. Assume declared and verified values match and all other checks pass.

| | F1 | F2 | F3 | F4 |
|---|---:|---:|---:|---:|
| Requested | ₹5,00,000 | ₹10,00,000 | ₹3,00,000 | ₹4,00,000 |
| Course cost | ₹8,00,000 | ₹12,00,000 | ₹4,00,000 | ₹6,00,000 |
| Monthly income | ₹60,000 | ₹50,000 | ₹20,000 | ₹80,000 |
| Obligations | ₹5,000 | ₹10,000 | ₹9,000 | ₹0 |
| Score | 780 | 720 | 760 | 680 |
| Tenure | 60 | 60 | 36 | 48 |
| **Outcome** | **APPROVE** | **APPROVE** | **DECLINE** | **REFER** |
| Capacity | ₹11,49,000 | ₹6,66,000 | ₹30,000 | ₹14,63,000 |
| Offer | ₹5,00,000 | ₹6,66,000 | None | ₹4,00,000 |
| Rate | 11.00% | 12.50% | – | 14.00% |
| EMI | ₹10,871.21 | ₹14,983.63 | – | ₹10,930.59 |
| Final instalment | ₹10,871.31 | ₹14,983.42 | – | ₹10,930.64 |
| Total interest | ₹1,52,272.70 | ₹2,33,017.59 | – | ₹1,24,668.37 |
| Fee + tax | ₹5,900.00 | ₹7,858.80 | – | ₹4,720.00 |
| Net disbursed | ₹4,94,100.00 | ₹6,58,141.20 | – | ₹3,95,280.00 |
| APR | 11.52% | 13.03% | – | 14.65% |

F3 MUST return `OFFER_BELOW_MIN`. F4 MUST return `SCORE_BORDERLINE`. F2 is approved for less than requested, and the UI MUST explain why.

---

## 11. Offer and Key Fact Statement

| ID | Requirement |
|---|---|
| OFR-01 | The KFS MUST show: unique proposal number, amount, tenure, rate, EMI, fees, APR, total interest, total payable, net disbursal, repayment schedule, cooling-off terms and a grievance contact. |
| OFR-02 | Show it in the applicant's language. Require separate actions for "I understand" and "I accept". |
| OFR-03 | KFS validity MUST be at least three working days. Default to three, using a configurable holiday list. |
| OFR-04 | Terms MUST NOT change during validity. A new offer needs a new proposal number. |
| OFR-05 | Generate a downloadable PDF marked **"DEMO: NOT A LOAN OFFER"**. |
| OFR-06 | Acceptance MUST be idempotent and create only one simulated loan. |
| OFR-07 | The cooling-off window is configurable, with a minimum of one day and a default of three. |
| OFR-08 | Cooling-off exit amount: principal plus proportionate APR for days used, on a 365-day basis. The disclosed processing fee may be retained. No penalty. |
| OFR-09 | The UI MUST always describe disbursal as simulated. |

---

## 12. Audit log and Hyperledger Fabric

### 12.1 Why Fabric is here
A normal audit table is controlled by one organisation. Here, Fabric models **two independent organisations**. `LenderOrg` can't create an accepted ledger record without `AuditorOrg` endorsing it. If someone changes PostgreSQL later, its records no longer match the ledger.

**Limits:** Fabric proves that a recorded hash hasn't changed. It doesn't prove that the original data was true. In local development one person controls both organisations, so this demonstrates the design rather than real independence.

### 12.2 Local hash chain

```text
event_hash = SHA256( bytes(prev_hash) || canonical_json(event) )
first prev_hash = 64 zeros
```

The hashed event contains exactly `application_id`, `event_type`, `nonce`, `occurred_at`, `payload` and `seq`. Use RFC 8785 canonical JSON in UTF-8. The payload MUST contain no floating-point numbers. `nonce` is 16 random bytes in lowercase hex. `occurred_at` is UTC with milliseconds and `Z`.

**Test vector**

```json
{"application_id":"app_demo","event_type":"CONSENT_GRANTED","nonce":"00000000000000000000000000000000","occurred_at":"2026-01-01T00:00:00.000Z","payload":{"purpose":"VIDEO_RECORDING"},"seq":1}
{"application_id":"app_demo","event_type":"FIELDS_CONFIRMED","nonce":"11111111111111111111111111111111","occurred_at":"2026-01-01T00:05:00.000Z","payload":{"version":1},"seq":2}
```

Expected hashes:

```text
1: 19e06bf29f22fc924a5b7371c8b13b37626012b8191ce14cee05f87ce1bf2bb6
2: 55ab8f4e62012de000deb7e0c9b9ec3a9718acdbda324bb22672eacab9bd27f5
```

### 12.3 Events anchored on Fabric
`CONSENT_GRANTED`, `CONSENT_WITHDRAWN`, `FIELDS_CONFIRMED`, `DOCUMENT_ACCEPTED`, `DECISION_MADE`, `CREDIT_REVIEWED`, `KYC_COMPLETED`, `AUDIT_COMPLETED`, `OFFER_ISSUED`, `OFFER_ACCEPTED`, `COOLING_OFF_EXITED`.

Other events stay in the local chain. Their integrity is covered because each later anchored hash depends on every earlier hash.

### 12.4 Ledger record

```json
{
  "eventId": "uuid",
  "appRef": "HMAC-SHA256 of application_id",
  "seq": 12,
  "eventType": "DECISION_MADE",
  "eventHash": "64 hex characters",
  "prevHash": "64 hex characters",
  "occurredAt": "UTC timestamp",
  "schemaVersion": 1
}
```

Names, phone numbers, PANs, amounts, transcripts, file hashes without a nonce and any other personal data MUST NOT go on-chain.

### 12.5 Chaincode

| Function | Behaviour |
|---|---|
| `AnchorEvent(recordJSON)` | Validates and stores. Same ID with identical content returns the existing record. Same ID with different content fails. A second event for a sequence number that this application already anchored also fails |
| `GetAnchor(eventId)` | Returns one record |
| `ListByApplication(appRef)` | Returns records ordered by `seq`, using a composite key |

There MUST be no update or delete function. Use only deterministic inputs. Never use the peer's current time or random numbers.

### 12.6 Ledger service

| Endpoint | Purpose |
|---|---|
| `POST /anchors` | Submit a record and wait for commit status |
| `GET /anchors/{eventId}` | Read a record |
| `GET /health` | Report gateway and channel status |

| ID | Requirement |
|---|---|
| LED-01 | The service MUST use the Fabric Gateway client, internal authentication and no public port. |
| LED-02 | The endorsement policy MUST be `AND('Org1MSP.peer','Org2MSP.peer')`. In the test network, Org1 represents LenderOrg and Org2 represents AuditorOrg. |
| LED-03 | The outbox worker MUST retry with exponential backoff and jitter. Mark an item `FAILED` after 10 attempts and allow an admin retry. |
| LED-04 | The core journey MUST continue when Fabric is offline. The UI shows `PENDING`, `ANCHORED` or `FAILED`, never a false success. |
| LED-05 | `GET /applications/{id}/audit/verify` MUST recompute the chain and compare anchored hashes with Fabric. Return `VERIFIED`, `PENDING`, `UNAVAILABLE` or `TAMPERED`, with the first bad sequence. |
| LED-06 | A test MUST alter one database event with a privileged role and prove that verification returns `TAMPERED`. |

### 12.7 Local network commands
Run from `fabric-samples/test-network`:

```bash
./network.sh down
./network.sh up createChannel -ca -c credichannel
./network.sh deployCC -c credichannel -ccn credivision-anchor \
  -ccp <absolute-path>/chaincode/credivision-anchor -ccl go \
  -ccep "AND('Org1MSP.peer','Org2MSP.peer')"
```

Pin the Fabric version during setup and wrap these commands in `make fabric-up`, `make fabric-deploy` and `make fabric-down`. The test network is for development, not production.

---

## 13. Frontend and `theme.md`

### 13.1 Theme contract
The owner will add `theme.md`. **It is the only source for visual style.** This SDD controls behaviour, content and accessibility.

| ID | Requirement |
|---|---|
| THM-01 | Map `theme.md` values to semantic CSS variables in `apps/web/styles/tokens.css`. Tailwind reads those variables. |
| THM-02 | Components MUST NOT contain raw hex colours, font names, shadows or arbitrary radii. Add a lint check. |
| THM-03 | Until `theme.md` arrives, use plain neutral placeholders. Don't invent a brand style. |
| THM-04 | A theme change MUST require edits only to the token file and shared UI components. |
| THM-05 | IF `theme.md` conflicts with accessibility, THEN keep the accessible result and record the conflict in `docs/handoffs.md`. |

**Required tokens**

```text
color: bg, surface, surface-raised, text, text-muted, border, primary,
       on-primary, accent, focus, success, warning, danger, info
type:  font-display, font-body, font-mono, size scale, weight scale
shape: radius-sm, radius-md, radius-lg, border-width
space: spacing scale, content-max-width
depth: shadow-sm, shadow-md
motion: duration-fast, duration-normal, easing-standard
```

### 13.2 Screens

| Route | Screen |
|---|---|
| `/a/[token]` | Token exchange, then redirect |
| `/apply/consent` | Language, consent and permissions |
| `/apply/interview` | Video or chat interview, captions, progress, human help |
| `/apply/confirm` | Review and edit fields |
| `/apply/documents` | Upload and selfie |
| `/apply/status` | Current step and next action |
| `/apply/kyc` | Officer call |
| `/apply/offer` | Offer, KFS and acceptance |
| `/co/[token]` | Co-applicant token exchange |
| `/co/consent` | Co-applicant consent and simulated income link |
| `/staff/login` | Staff sign-in |
| `/staff/queue` | Officer queues |
| `/staff/cases/[id]` | Case review |
| `/staff/cases/[id]/kyc` | KYC call and checklist |
| `/staff/audit` | Auditor queue |
| `/staff/audit/[id]` | Audit review and chain verification |
| `/staff/admin` | Create links, health and metrics |

### 13.3 UX requirements

| ID | Requirement |
|---|---|
| UX-01 | Applicant screens are mobile-first from 360 px. Staff screens are optimised for 1280 px and remain usable at 768 px. |
| UX-02 | Every screen MUST define loading, empty, error, offline and success states. |
| UX-03 | Meet WCAG 2.2 AA: keyboard use, visible focus, labels, captions, contrast and reduced motion. |
| UX-04 | All applicant text MUST come from language files. English, Hindi and Marathi keys MUST match in CI. |
| UX-05 | Format money in Indian style, such as ₹5,00,000. |
| UX-06 | Never use colour alone to communicate status. |
| UX-07 | Removed by the owner (SC-17). Simulated services, checks and results MUST keep their "Simulated" labels. |
| UX-08 | Declined applicants MUST see clear reasons and a contact route, without score-gaming advice. |

---

## 14. Security, privacy and compliance

### 14.1 Data rule for this project
**Use only fictional names, contacts, PANs, documents and financial data.** Don't use Aadhaar numbers at all. Your own face and voice may be used for testing, with consent, and should be deleted afterwards. Test images of other people need their permission or a suitable dataset licence.

### 14.2 Security requirements

| ID | Requirement |
|---|---|
| SEC-01 | Enforce role and ownership checks on the server for every record and file. |
| SEC-02 | Staff passwords use Argon2id. Sessions use secure, HTTP-only, SameSite cookies with CSRF protection. |
| SEC-03 | Encrypt PAN, phone and email at field level with AES-256-GCM and a key from the environment. Use TLS outside local development. |
| SEC-04 | Logs and traces MUST NOT contain tokens, PAN, phone, email, transcripts, document content or raw model prompts. |
| SEC-05 | File links MUST be signed and expire within 5 minutes. Buckets are private. |
| SEC-06 | Rate-limit link exchange, login, uploads and interview turns. |
| SEC-07 | Secrets live in untracked environment files. `.env.example` contains names only. |
| SEC-08 | Internal service routes require a service token and MUST NOT be exposed publicly. |
| SEC-09 | LLM requests MUST exclude phone, email, PAN and face images. Document reading MUST use synthetic documents only. |
| SEC-10 | Run dependency and secret scans before v1 is marked complete. |

### 14.3 Retention defaults

| Data | Default |
|---|---|
| Selfie frames used for scoring | Delete after scoring, except the selected selfie |
| Recordings and documents | 30 days |
| Transcripts and application data | 90 days |
| Face embeddings | Never stored |
| Fabric hashes | Permanent, with no personal data |

An admin deletion job MUST remove files and personal data. It keeps the non-personal audit record. The hash chain MUST stay verifiable, so audit payloads MUST contain references and codes, not personal data.

### 14.4 Regulatory design notes
This is engineering guidance, not legal advice. The project imitates selected controls and **MUST NOT claim to be RBI compliant**.

| Source | Design effect |
|---|---|
| RBI NBFC KYC Directions, 2025, para 27 | Trained official, liveness, face match, India location, varied questions, recording, new session after a call drop, and concurrent audit |
| RBI Digital Lending Directions, 2025, paras 7–13 | Economic profile, explicit consent, KFS, cooling-off, limited device access, restrictions on biometric storage and India data storage |
| RBI KFS circular, 15 April 2024 | Unique proposal number, borrower's language, acknowledgement and minimum validity |

A real launch would need a regulated lender, legal review, security audit, approved KYC providers, India data-residency checks and commercial model licences.

---

## 15. API contracts

### 15.1 Conventions
- Base path: `/api/v1`. JSON uses `snake_case`. `/internal/*` and `/health/*` sit at the server root, so the web proxy never exposes them.
- `/me` endpoints read the applicant cookie. `X-Session-Role: COAPPLICANT` selects the co-applicant cookie.
- Money fields end in `_paise`. Rates end in `_bps`.
- State-changing POST requests require `Idempotency-Key`. Sign-in, sign-out, link exchange, internal routes and webhooks don't.
- Wave 0 turns this section into the complete `openapi.yaml`.

**Error shape**

```json
{
  "error": {
    "code": "INVALID_TRANSITION",
    "message": "This step is not available yet.",
    "request_id": "req_123",
    "details": {}
  }
}
```

Standard codes: `UNAUTHENTICATED` 401, `FORBIDDEN` 403, `NOT_FOUND` 404, `INVALID_TRANSITION` 409, `VERSION_CONFLICT` 409, `VALIDATION_ERROR` 422, `RATE_LIMITED` 429, `PROVIDER_UNAVAILABLE` 503.

### 15.2 Endpoints

| Method and path | Role |
|---|---|
| `POST /links/exchange` | Public with token |
| `GET /me/application` | Applicant |
| `POST /me/consents` / `POST /me/consents/{id}/withdraw` | Applicant, co-applicant |
| `POST /me/device-checks` | Applicant |
| `POST /me/interviews` | Applicant |
| `POST /me/interviews/{id}/turns` | Applicant, chat mode |
| `POST /me/interviews/{id}/end` | Applicant |
| `GET /me/fields` / `PATCH /me/fields/{key}` | Applicant |
| `POST /me/fields/confirm` | Applicant |
| `PUT /me/contact` | Applicant, co-applicant |
| `POST /me/documents` / `GET /me/documents` | Applicant, co-applicant |
| `POST /me/documents/submit` | Applicant |
| `POST /me/coapplicant-link` | Applicant |
| `POST /me/income-link` | Co-applicant, simulated |
| `POST /me/kyc/join` | Applicant |
| `GET /me/offer` | Applicant |
| `POST /me/offer/acknowledge` / `POST /me/offer/accept` | Applicant |
| `POST /me/loan/cooling-off-exit` | Applicant |
| `POST /me/withdraw` | Applicant |
| `POST /staff/login` / `POST /staff/logout` | Staff |
| `POST /staff/applications` | Admin |
| `POST /staff/applications/{id}/links` | Admin |
| `GET /staff/queues/{type}` | Officer, auditor |
| `GET /staff/applications/{id}` | Officer, auditor |
| `POST /staff/applications/{id}/claim` | Officer |
| `POST /staff/applications/{id}/credit-review` | Officer |
| `POST /staff/applications/{id}/kyc-sessions` | Officer |
| `POST /staff/kyc-sessions/{id}/complete` | Officer |
| `POST /staff/applications/{id}/audit-review` | Auditor |
| `GET /staff/applications/{id}/audit/verify` | Officer, auditor |
| `POST /staff/ledger/retry` | Admin |
| `GET /staff/metrics` | Admin |
| `POST /internal/interviews/{id}/turns` | Voice worker |
| `POST /webhooks/livekit` | LiveKit, signature verified |
| `GET /health/live` / `GET /health/ready` | Infrastructure |
| `GET /me/consents`, `PUT /me/language` | Applicant, co-applicant (language: applicant) |
| `GET /me/interviews/current`, `POST /me/fields/manual-entry` | Applicant |
| `GET /me/offer/kfs.pdf` | Applicant |
| `GET /files/{token}` | Signed link |
| `GET /staff/me` | Staff |
| `GET /staff/applications` | Admin |
| `POST /staff/applications/{id}/release`, `/checks/retry`, `/reveal` | Officer |
| `GET /staff/documents/{id}/url` | Officer, auditor |
| `GET /staff/kyc-sessions/{id}`, `GET /staff/kyc-sessions/{id}/recording` | Officer, auditor |
| `POST /staff/kyc-sessions/{id}/captures` | Officer |
| `GET /internal/interviews/{id}` | Voice worker |

### 15.3 Environment variables

```text
APP_ENV  APP_BASE_URL  API_INTERNAL_URL  DATABASE_URL  DATABASE_ADMIN_URL  REDIS_URL
POSTGRES_ADMIN_PASSWORD  SEED_STAFF_PASSWORD
SESSION_SECRET  FIELD_ENCRYPTION_KEY  LEDGER_HMAC_KEY  INTERNAL_SERVICE_TOKEN
LIVEKIT_URL  LIVEKIT_API_KEY  LIVEKIT_API_SECRET
GNANI_API_KEY  GNANI_STT_MODEL  GNANI_TTS_MODEL  GNANI_TTS_VOICE
LLM_PROVIDER=fake|groq  GROQ_API_KEY  GROQ_MODEL
STORAGE_BACKEND  STORAGE_LOCAL_PATH  S3_BUCKET  S3_REGION=ap-south-1
LEDGER_BACKEND=fake|fabric  LEDGER_SERVICE_URL  LEDGER_SERVICE_TOKEN
FABRIC_ORG_PATH  FABRIC_PEER_ENDPOINT
FACE_BACKEND=fake|insightface  LIVENESS_BACKEND=fake|minifasnet
DEMO_LOCATION_OVERRIDE=false  POLICY_VERSION=edu-demo-1.0
```

---

## 16. Test strategy

### 16.1 Required tests

| Level | Coverage |
|---|---|
| Unit | State transitions, number normaliser, rules, EMI, APR, hash chain |
| Contract | API responses match OpenAPI. Web and voice clients use generated types |
| Integration | PostgreSQL, Redis, outbox, storage and mocks |
| Voice | Engine tests from text, then a manual smoke test in each language |
| Ledger | Anchor, duplicate, conflicting duplicate, offline recovery and tamper |
| End-to-end | Playwright journeys below |
| Security | Cross-application access, role bypass, upload attacks and prompt injection |

### 16.2 End-to-end journeys
1. **Happy path:** F1 in chat mode, through acceptance and simulated disbursal.
2. **Counter-offer:** F2 receives ₹6,66,000 with an explanation.
3. **Decline:** F3 shows `OFFER_BELOW_MIN`.
4. **Referral:** F4 goes to credit review, KYC and audit.
5. **Correction:** income changes from ₹50,000 to ₹15,000 before confirmation.
6. **Provider failure:** bureau timeout results in referral, not decline.
7. **Dropped KYC call:** a new session is required.
8. **Separation of duties:** the KYC officer cannot audit the same case.
9. **Ledger offline:** the journey continues, then anchors after recovery.
10. **Tamper:** an edited event is detected.

### 16.3 Extraction evaluation
Create at least 60 fictional transcripts: 20 each in English, Hindi and Marathi. Include code-mixed speech, corrections, several fields in one answer, unclear amounts and prompt injection. Report accuracy per field and language. An overall average MUST NOT hide a weak language.

### 16.4 Face and liveness evaluation
Test consenting live faces, printed photos and phone-screen replays in different lighting. Record sample size, false accepts and false rejects. A small personal test MUST NOT be presented as proof of production accuracy.

---

## 17. Build plan for multiple agents

The build is ordered by dependency, not by calendar. Chat mode comes before voice, and fakes come before real services, so **there is a working product early**.

### 17.1 Waves

```mermaid
flowchart LR
    W0[Wave 0: foundation] --> A[A: Applicant web]
    W0 --> B[B: Interview and voice]
    W0 --> C[C: Decision and offer]
    W0 --> D[D: Verification]
    W0 --> E[E: Ledger]
    W0 --> F[F: Staff and KYC]
    A --> W2[Wave 2: integration]
    B --> W2
    C --> W2
    D --> W2
    E --> W2
    F --> W2
    W2 --> W3[Wave 3: evaluation and demo]
```

Run Wave 0 with **one agent**. Run Wave 1 with up to six agents, each on its own branch or git worktree.

### 17.2 Task cards

#### T0: Foundation
- **Read:** all sections.
- **Owns:** root files, `contracts/`, `apps/api/app/core/`, `apps/api/app/entry/`, `apps/api/app/products/`, `apps/api/app/audit/`, migrations, shared UI shell and CI.
- **Build:** repo, Compose, complete contracts, full schema, state machine, authentication, local hash chain, outbox table, adapter interfaces, all fakes, seed users and generated types.
- **Done when:** `make setup`, `make dev` and `make test` work from a clean clone without API keys. The hash vectors pass. Every section 15 endpoint exists or returns a typed 501.

#### T1-A: Applicant web
- **Read:** 6–8, 11, 13, 15.
- **Owns:** `apps/web/app/(applicant)/`, `apps/web/app/(coapplicant)/`, `apps/web/messages/`.
- **Done when:** the applicant journey works on contract mocks at 360 px in three languages. UX and theme checks pass.

#### T1-B: Interview and voice
- **Read:** 6, 7, 14, 15, 16.3.
- **Owns:** `apps/api/app/interview/`, `apps/voice-agent/`, `eval/interview/`.
- **Order:** normaliser → engine with fake LLM → real LLM → chat endpoint → voice.
- **Done when:** INT and VOI tests pass, the evaluation report exists, and a real voice session completes in each language. If keys are missing, report voice as unverified.

#### T1-C: Decision and offer
- **Read:** 3, 10, 11, 15.
- **Owns:** `apps/api/app/decision/`, `apps/api/app/offers/`, policy YAML.
- **Done when:** all four fixtures match to the paisa and boundary tests cover scores 649, 650, 699, 700, 749 and 750. KFS PDF and cooling-off tests pass.

#### T1-D: Verification
- **Read:** 8, 14, 16.4.
- **Owns:** `apps/api/app/verification/` (including CNF-01 to CNF-05), `apps/api/app/providers/`, `eval/vision/`.
- **Done when:** uploads, document reading, face, liveness and mock scenarios pass. Real models can be turned on by config.

#### T1-E: Ledger
- **Read:** 5, 12, 14.
- **Owns:** `chaincode/`, `apps/ledger-service/`, `infra/fabric/`, `apps/api/app/ledger/` (client and outbox worker).
- **Done when:** both organisations endorse a real local transaction. Duplicate, offline recovery and tamper tests pass.

#### T1-F: Staff, KYC and audit
- **Read:** 3, 6, 9, 13–15.
- **Owns:** `apps/web/app/(staff)/`, `apps/api/app/kyc/`.
- **Done when:** an officer can review and complete a call, a different auditor can pass it, and forbidden role combinations fail in API tests.

#### T2: Integration
- **Owner:** one integration agent. It may edit any path after Wave 1 branches merge.
- **Merge order:** C → D → B → A → F → E.
- **Done when:** all ten journeys pass, the core works with Fabric off, and anchoring works with Fabric on.

#### T3: Evaluation and demo
- **Build:** evaluation report, security review, runbook, seeded demo and README.
- **Done when:** section 18 is complete and someone can run the demo from the README alone.

### 17.3 Prompt to start an agent

```text
You are implementing task <TASK ID> of Credivision AI.

Read "credivision_ai_SDD.md" sections 0–5 and the sections listed on your
task card. Follow the contracts exactly. Edit only the paths your card owns.

1. List the requirement IDs you will implement.
2. Check current documentation for each library you use.
3. Write failing tests with the requirement IDs in their names.
4. Implement the smallest solution that passes.
5. Run lint, type checks and tests.
6. Add a short entry to docs/progress.md: completed IDs, commands run with
   results, known gaps, and anything not verified.

Do not change contracts, add infrastructure, use real personal data or claim
unverified work is complete. If blocked, write the exact need in
docs/handoffs.md and continue with other work on your card.
```

### 17.4 Contract change process
1. Add the reason, affected tasks and proposed diff to `docs/spec-changes.md`.
2. The owner or integration agent approves it.
3. Update this SDD, the contract, generated types and tests together.
4. Notify affected agents through `docs/handoffs.md`.

### 17.5 If time runs short
Cut in this order: Marathi voice, automated document reading, automated liveness model, metrics page, KFS PDF. Marathi chat stays available.

**Don't cut:** consent, confirmation, explainable rules, officer KYC, separate auditor, simulated labels, security checks or the Fabric proof.

If automated liveness is cut, show "Not run" and keep the officer's live-interaction check.

---

## 18. Definition of done

- [ ] All MUST requirements have passing tests or a recorded manual check
- [ ] All ten end-to-end journeys pass
- [ ] A clean clone starts using the README
- [ ] The suite runs without external keys
- [ ] One real voice interview is completed in each supported language
- [ ] Both Fabric organisations endorse records and tampering is detected
- [ ] No LLM output can directly change state, terms or verdicts
- [ ] No real personal data, secrets or raw sensitive logs are in the repo
- [ ] `theme.md` is applied through tokens only
- [ ] Applicant screens pass keyboard, contrast and 360 px checks
- [ ] Evaluation results are reported honestly, with sample sizes
- [ ] Simulated services are visibly labelled

---

## 19. Research after v1

| Topic | Question to answer | Start only when |
|---|---|---|
| More languages | Which languages meet the accuracy target? | Three core languages pass |
| ML risk score | Does a model beat the rules, fairly and explainably? | Suitable, licensed data exists |
| Policy Q&A with pgvector | Does the fixed FAQ miss useful questions? | FAQ logs show a gap |
| Deepfake detection | Does it catch attacks that liveness misses? | A lawful test set exists |
| Better network fallback | Is audio-only useful between video and chat? | Drop-off data exists |
| Other loan products | Which rules can be shared? | Education loan is stable |

---

## 20. Open decisions

Agents use the default until the owner changes it.

| ID | Decision | Default |
|---|---|---|
| OD-01 | LLM provider | Groq (owner decision, 2026-12-26). Qwen 3.8 27B by default, chosen on 2026-12-26 from the evaluation (16.3). `GROQ_MODEL` can name another model |
| OD-02 | LiveKit hosting | LiveKit Cloud for development if available, otherwise self-hosted |
| OD-03 | First loan product | Education loan |
| OD-04 | Launch languages | English, Hindi and Marathi |
| OD-05 | Visual theme | `THEME.md` has arrived and is applied through tokens |
| OD-06 | Deployment | Local only for v1 |

---

## 21. References

- [RBI NBFC KYC Directions, 2025](https://rbi.org.in/scripts/BS_ViewMasDirections.aspx?id=12943)
- [RBI Digital Lending Directions, 2025](https://www.rbi.org.in/Scripts/NotificationUser.aspx?Id=12848)
- [RBI Key Facts Statement circular](https://rbi.org.in/scripts/BS_CircularIndexDisplay.aspx?Id=12663)
- [Gnani and LiveKit guide](https://docs.gnani.ai/livekit/introduction)
- [Gnani voices](https://docs.gnani.ai/api/TTS/available-voices)
- [Groq structured outputs](https://console.groq.com/docs/structured-outputs)
- [Groq vision](https://console.groq.com/docs/vision)
- [LiveKit agent nodes](https://docs.livekit.io/agents/logic/nodes/)
- [Fabric Gateway](https://github.com/hyperledger/fabric/blob/main/docs/source/gateway.md)
- [Fabric test network](https://github.com/hyperledger/fabric/blob/main/docs/source/test_network.md)
- [InsightFace model licence](https://github.com/deepinsight/insightface)
- [MinIO repository status](https://github.com/minio/minio)