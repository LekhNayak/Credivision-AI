# Credivision AI

Apply for an education loan by talking instead of filling in forms. An AI assistant interviews the applicant in English, Hindi or Marathi, by chat or video. Fixed rules decide, and people complete the identity check.

> **Demo only.** This is a personal project, not a lending service. All data is fictional, and no real money, KYC or credit report is involved. It makes no claim to be RBI compliant.

## How it works

```mermaid
flowchart LR
    A[Applicant opens a secure link] --> B[AI interview]
    B --> C[Confirms every answer]
    C --> D[Documents and selfie]
    D --> E[Co-applicant consents]
    E --> F[Simulated checks and fixed rules]
    F --> G[Officer's KYC call]
    G --> H[Independent auditor]
    H --> I[Offer and simulated loan]
```

- **The AI only extracts answers.** Python checks every value against the applicant's own words, and the applicant confirms it. The AI never sets eligibility, amounts, rates or verdicts.
- **Rules decide, with reasons.** The policy is one versioned file, and each decision stores its inputs. The numbers are invented for this demo.
- **Two people check each case.** The auditor can't be the officer who ran the call.
- **Tampering shows.** Every step joins a hash chain, and key events are anchored on a Hyperledger Fabric network that needs both organisations to sign.

| Part | Built with |
|---|---|
| Web | Next.js, TypeScript, Tailwind CSS |
| API and worker | Python, FastAPI, SQLAlchemy, PostgreSQL, Redis |
| Interview | Groq (Qwen), Gnani speech, LiveKit |
| Ledger | Hyperledger Fabric, Go chaincode, a Node.js gateway service |

Without keys, the app runs on built-in stand-ins for the AI, video, face checks and ledger, and labels what is simulated.

## Requirements

- Node.js 22.18 or newer and pnpm 11
- [uv](https://docs.astral.sh/uv/) (it installs Python for you)
- Docker with Compose
- `make` is optional. It only offers shortcuts to the pnpm commands.

## Install and set up

With Docker running, in the repository root:

```sh
pnpm install --frozen-lockfile
pnpm setup:all
```

`setup:all` creates `.env` with random development secrets (it never changes a value that is already set), installs the Python environments (`apps/api/.venv`, `apps/voice-agent/.venv`) and the Node packages, starts PostgreSQL and Redis, migrates the database and creates the demo staff.

## Start

```sh
pnpm dev
```

This starts PostgreSQL and Redis, then the web app, API and worker. No keys and no Fabric network are needed. Open http://localhost:3100. Press Ctrl+C to stop; the two containers keep running (`make down` or `docker compose down` stops them).

The demo staff are `admin@demo.example`, `officer@demo.example`, `officer2@demo.example` and `auditor@demo.example`. Their password is `SEED_STAFF_PASSWORD` in `.env`.

## Services and ports

| Service | Folder | Port | Started by |
|---|---|---|---|
| Web app | `apps/web` | 3100 (http://localhost:3100) | `dev` |
| API | `apps/api` | 8100 (http://127.0.0.1:8100/health/ready) | `dev` |
| Worker | `apps/worker`, runs the code in `apps/api` | none | `dev` |
| Ledger service | `apps/ledger-service` | 8200 | `dev:ledger`, `dev:all` |
| Voice agent | `apps/voice-agent` | 8081 (LiveKit's health port) | `dev:voice`, `dev:all` |
| PostgreSQL | Docker | 15432 | `dev`, `dev:api`, `dev:worker`, `dev:all` |
| Redis | Docker | 16379 | the same |

Every service listens on this machine only. The browser only talks to port 3100: the web app forwards `/api/v1/*` to the API, and never `/internal`.

## Commands

| Command | Starts |
|---|---|
| `pnpm dev` | Web, API and worker |
| `pnpm dev:web` | Web only |
| `pnpm dev:api` | API only |
| `pnpm dev:worker` | Worker only |
| `pnpm dev:ledger` | Ledger service. Needs `make fabric-up` and `make fabric-deploy` |
| `pnpm dev:voice` | Voice agent. Needs `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` and `GNANI_API_KEY` in `.env` |
| `pnpm dev:all` | All five |

`make dev`, `make dev-api` and so on run the same scripts.

## Reading the logs

Each service has its own log in Turborepo's terminal UI.

| Key | Does |
|---|---|
| Up / Down or `k` / `j` | Pick a service |
| `u` / `d`, Shift+`u` / Shift+`d` | Scroll, page |
| `t` / `b` | Top, bottom |
| `h` | Selected log full screen |
| `/` | Search the service list (Esc clears) |
| `m` | All keys |
| Ctrl+C | Stop everything |

In the list, a cross marks a service that stopped. The others keep running.

## Troubleshooting

- **The voice agent shows a cross: "Voice can't start. Set ..."** Put the named keys in `.env`, or ignore it: the chat interview works without them. The `node_modules missing` warning under it is harmless; do not run an install for it.
- **A change to the API or worker code does nothing** until you stop and start `pnpm dev`. The web app updates by itself. (Automatic reload is off for the API: on Windows its restart signal stopped the whole service.)
- **The ledger service says "No Fabric identity"** and waits. Run `make fabric-up` and `make fabric-deploy`, then start it again.
- **The voice log stays empty for a while** after the first start. Python is still loading its libraries; allow up to a minute.
- **Ctrl+C takes about 25 seconds** when the voice agent cannot reach its LiveKit server. It is finishing its own shutdown.
- **Turborepo collects anonymous usage data.** To turn that off for your user account, run `pnpm turbo telemetry disable`.
- **Running `turbo` yourself on Windows:** add `--ui=tui`, as the pnpm scripts do. Without it, Turborepo's launcher also reads the keyboard, and the terminal may not return after Ctrl+C.

## Try the demo

[docs/runbook.md](docs/runbook.md) has a ten-minute walkthrough with four ready-made cases, and explains how to turn on the real services.

## Tests

```sh
make check                      # lint, types and every test. No keys needed
cd apps/web && pnpm e2e         # the end-to-end journeys, while pnpm dev is running
```

## What is proven, and what isn't

- **Proven:** all ten end-to-end journeys, a real recorded KYC call on a local LiveKit server, and both organisations signing on a real local Fabric network.
- **Spoken interviews:** complete ones with real LiveKit, Gnani and Groq: English and Hindi with a person, Marathi with a computer voice.
- **Extraction accuracy:** 66 fictional transcripts through Qwen gave 100% in English and Hindi and 84% in Marathi for critical answers. The target is 95%. A rule added after that run should bring Marathi to 96%, which a new run still has to show. Each figure rests on about 25 answers. See the [report](eval/interview/results/report.md).
- **Not met:** the assistant should reply within 2.5 seconds. On one laptop it typically took 2.3 to 3.5.
- **Not proven yet:** a person speaking Marathi, face and liveness accuracy, and the Hindi and Marathi wording.

## Documents

| File | What it holds |
|---|---|
| [credivision_ai_SDD.md](credivision_ai_SDD.md) | The specification |
| [docs/spec-changes.md](docs/spec-changes.md) | Every change to it, with the reason |
| [docs/progress.md](docs/progress.md) | What was built, tested and left open |
| [docs/security-review.md](docs/security-review.md) | Security findings and known limits |
| [docs/runbook.md](docs/runbook.md) | Demo, real services and troubleshooting |
