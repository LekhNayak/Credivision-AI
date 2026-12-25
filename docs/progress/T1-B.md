# Phase 3: T1-B Interview and voice (2026-12-26)

**Built:** number, date and option reader for English, Hindi and Marathi; question bank in three languages; interview engine shared by chat and voice; all interview endpoints; Groq extractor; a fake extractor that carries a full demo interview without a key; voice worker for LiveKit and Gnani; 66 evaluation transcripts with a runner and report.

**Requirement IDs with passing tests**

| Area | IDs |
|---|---|
| Interview | INT-01 to INT-15, section 7.1, 7.2 and 7.4, journey 5 (correction) at API level |
| Voice, without live services | VOI-01 to VOI-09 |
| Consent and state | CON-01, CON-03, CON-05 (interview and recording), section 3.1 |
| Security | SEC-01, SEC-04, SEC-06, SEC-08, SEC-09, D-04, D-05 |
| Evaluation | Section 16.3, OD-01 |

**Commands and results** (Windows 11, no keys in this worktree)

| Command | Result |
|---|---|
| `make lint-api lint-voice` | Exit 0: ruff and strict mypy |
| `cd apps/api && uv run pytest -n 2` | 1,225 passed in 217 s. The run before it had 1 failure: a timing test too tight for a busy machine, rewritten with a wider margin |
| `cd apps/voice-agent && uv run pytest` | 59 passed |
| `uv run python ../../eval/interview/run.py` (from `apps/api`) | Report written. Python number reader 97 of 97, false values saved 0 of 371. No AI model was measured |
| Voice worker with a real local LiveKit 1.14.1 server, and stand-ins for Gnani and the API | The agent joined by itself in under 1 s, spoke, heard two answers, sent captions and `cv_status`, and left 2 s after `ended`. It stayed out of a KYC room. One manual run, not part of the test suite |
| Five deliberate faults in the engine | All five made a test fail |

**What the checks changed**

- The first run of the evaluation read 96 of 97 numbers. It missed a yearly amount in Marathi. That is fixed, so the 97 of 97 above is a regression check, not an accuracy estimate.
- The same run showed that a fooled model could save an invented name when the quote was in another script. Names, courses and colleges must now sound like the quoted words.
- With LiveKit's default settings the worker refused every call on a busy laptop. It now accepts calls at any load, which suits one local machine only.

**UNVERIFIED: needs the owner's keys, a microphone, or both**

| What | One command |
|---|---|
| Extraction accuracy, GPT-OSS 120B | `cd apps/api && uv run python ../../eval/interview/run.py --provider groq --model openai/gpt-oss-120b` |
| Extraction accuracy, Qwen | `cd apps/api && uv run python ../../eval/interview/run.py --provider groq --model qwen/qwen3.8-27b` |
| Gnani speech, English | `cd apps/voice-agent && uv run python -m agent.check en-IN` |
| Gnani speech, Hindi | `cd apps/voice-agent && uv run python -m agent.check hi-IN` |
| Gnani speech, Marathi | `cd apps/voice-agent && uv run python -m agent.check mr-IN` |
| One spoken interview in each language | LiveKit keys, then `cd apps/voice-agent && uv run python -m agent.main start` and a video interview in the web app |

- Each evaluation makes 105 paid Groq calls, one for each turn. Rate limits are waited out. It rewrites `eval/interview/results/`; commit that folder afterwards, or `test_section_16_3_the_committed_report_is_current` fails.
- Each speech check speaks two sentences and transcribes them. The second has `₹3,50,000` in digits, because Gnani's docs don't say how amounts are read out.
- Also unmeasured: voice reply delay (target 2.5 s, p95) and critical-field accuracy (target 95%).
- A native speaker should read the Hindi and Marathi question bank.

**Gaps**

- Video interviews can't record on a real LiveKit server until `LiveKitVideo.start_recording` creates the room (see `docs/handoffs.md`). Until then they answer 503 and the web app offers chat.
- After `VIDEO_RECORDING` is withdrawn, the recording stops at the next turn, not at once.
- Private numbers are removed from typed text and from digits in transcripts. Digits spoken as words ("nine eight seven...") are not caught.
- The evaluation has 2 to 6 expected values for each critical field in each language. That is enough to spot a weak language, not to prove 95%.
