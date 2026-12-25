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

## From T1-B

**Needed in code T1-B doesn't own**

| Where | Need | Why |
|---|---|---|
| `apps/api/app/providers/video.py`, `LiveKitVideo.start_recording` | Create the room first: `await client.room.create_room(api.CreateRoomRequest(name=room_name))` | LiveKit refuses to record a room that doesn't exist yet (`LoadRoom` in its `egress.go`). Recording starts before anyone joins, so with a real server every video interview would answer 503 and fall back to chat. KYC calls have the same problem |
| `apps/api/app/entry/consent.py`, `withdraw_consent` | Stop a running interview recording when `VIDEO_RECORDING` is withdrawn | T1-B stops it at the next turn. If the applicant stays silent, it runs until the call ends |
| `Makefile` | `dev-voice: cd apps/voice-agent && uv run python -m agent.main start`, and `cd apps/voice-agent && uv run datamodel-codegen` in `types` | The worker has no make target. `tests/test_contract.py` in the voice agent already fails if its types are out of date |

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
