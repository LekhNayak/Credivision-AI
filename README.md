# Credivision AI

A demo education-loan application with an AI interview. All data is fictional, and this is not a lending service.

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
- **The ledger service says "No Fabric identity"** and waits. Run `make fabric-up` and `make fabric-deploy`, then start it again.
- **The voice log stays empty for a while** after the first start. Python is still loading its libraries; allow up to a minute.
- **Ctrl+C takes about 25 seconds** when the voice agent cannot reach its LiveKit server. It is finishing its own shutdown.
- **Turborepo collects anonymous usage data.** To turn that off for your user account, run `pnpm turbo telemetry disable`.
- **Running `turbo` yourself on Windows:** add `--ui=tui`, as the pnpm scripts do. Without it, Turborepo's launcher also reads the keyboard, and the terminal may not return after Ctrl+C.
