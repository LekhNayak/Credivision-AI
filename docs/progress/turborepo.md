# Turborepo for local development

**Status:** done on 2026-12-26. Card: `docs/tasks/turborepo.md`. Tested on Windows 11 only.

## What changed

- `turbo` 2.11.17, pinned. It needs no install script, so `allowBuilds` is unchanged.
- `turbo.json`: one `dev` task (`persistent`, `cache: false`), `ui: tui`, `envMode: loose`.
- Workspace packages `@credivision/api`, `@credivision/worker` (wrapper in `apps/worker`, runs in `apps/api`) and `@credivision/voice-agent`, next to `web` and `ledger-service`. No code moved, no application code changed.
- Root scripts `setup:all`, `dev`, `dev:web|api|worker|ledger|voice|all`. The `make` targets call them.
- `README.md` (new), `.env.example` comments, `.gitignore` (`.turbo/`, and `apps/web/AGENTS.md`, which `next dev` writes).

## Decisions

- **Loose environment mode.** The services read `.env` themselves and accept any shell variable as an override, as they did under `make`. A strict allow list would have to repeat every name and would drift. Nothing is cached, so strictness buys nothing here.
- **No per-service `PORT`.** Web and API take their port as a flag, the ledger service from `LEDGER_SERVICE_URL`, and the voice agent listens on 8081. None reads `PORT`; all runs below had `PORT=9999` in the shell.
- **`--continue` on `dev` and `dev:all`**, so one service that exits leaves the others up.
- **`--ui=tui` on every script.** On Windows, Turbo's Node launcher takes over Ctrl+C and reads stdin unless that flag is on the command line; it does not look at `turbo.json`. The launcher then read the same keyboard as the terminal UI, and `pnpm dev:ledger` stayed alive 60 s after Ctrl+C in 2 runs (`turbo.exe` gone, the launcher left with no children). With the flag, 8 runs in a row exited within 1 s.
- **Telemetry:** Turbo has only a user-wide setting, so `setup:all` leaves it alone. The README says how to turn it off. (It was turned off on the owner's machine during this task.)

## Task graph

`pnpm turbo run dev --dry=json` (turbo 2.11.17, envMode loose), every task `persistent: true`, `cache: false`:

```text
@credivision/api#dev                 apps/api               uv run uvicorn app.main:app --port 8100 --reload --no-access-log
@credivision/ledger-service#dev      apps/ledger-service    node --watch src/main.ts
@credivision/voice-agent#dev         apps/voice-agent       uv run python -m agent.main start
@credivision/web#dev                 apps/web               next dev --port 3100
@credivision/worker#dev              apps/worker            uv run --directory ../api arq app.worker.WorkerSettings
```

`pnpm dev` filters this to api, web and worker.

## Full stack, `pnpm dev`

Run in a ConPTY console (pywinpty), from `cmd` and from Windows PowerShell 5.1, with `PORT=9999` and `REDIS_PREFIX=turbo-check:` set in the shell. PowerShell run:

```text
--- probes (all services up together, shell PORT=9999)
web  /               200
api  /health/ready   200 b'{"status":"ok","checks":{"database":true,"redis":true}}'
web -> api login     200
web -> api bad pass  401 b'{"error":{"code":"UNAUTHENTICATED","message":"The email or password is wrong.","request_id":"req_6b9e0732c23449d8","details":{}}}'
web  /internal/x     404
web  /api/v1/../internal 404
worker polling: 19 Redis commands on turbo-check:queue in 5 s, e.g.
  1798240914.251742 [0 172.24.0.1:53374] "ZRANGEBYSCORE" "turbo-check:queue" "-inf" "1798240914250" "LIMIT" "0" "100"
  1798240914.758647 [0 172.24.0.1:53374] "ZRANGEBYSCORE" "turbo-check:queue" "-inf" "1798240914757" "LIMIT" "0" "100"
listeners (port, pid): [(3100, 23132), (8100, 25056)]

```

The `turbo-check:` queue name shows that the worker is polling and that a shell variable reaches it.

## Terminal UI

```text
===== after Down arrow x1 =====
Tasks (/ - Search)         │  @credivision/web#dev > cache bypass, force executing e172643872e0c7c0
 »  @credivision/worker#dev│ cache bypass, force executing e172643872e0c7c0
 »  @credivision/api#dev   │ $ next dev --port 3100
 »  @credivision/web#dev   │ ▲ Next.js 16.5.3 (Turbopack)
                           │ - Local:         http://localhost:3100
                           │ - Network:       http://192.168.0.168:3100
                           │ ✓ Ready in 10.1s
                           │ ✓ Running next.config.ts took 402ms
                           │ ○ Compiling / ...
                           │  GET / 200 in 1897ms (next.js: 1156ms, application-code: 741ms)
                           │  GET / 200 in 163ms (next.js: 4ms, application-code: 159ms)
                           │  GET /internal/interview-sessions/x 404 in 378ms (next.js: 249ms, application-code: 129ms)
↑ ↓ - Select               │
```

The `m` key lists the bindings:

```text
                           │ INFO:     Wait┌ Keybinds ───────────────────────────────────────────────────┐
                           │ INFO:     Appl│                                                             │
                           │ {"level": "INF│ l       - Toggle log panel                                  │uest_id": "req_a75c8920af1a4025", "method":
                           │ "GET", "route"│ m       - Toggle this help popup                            │
                           │ {"level": "INF│ ↑ or k  - Select previous task                              │uest_id": "req_c5a65732b77a4fd7", "method":
                           │ "GET", "route"│ ↓ or j  - Select next task                                  │
                           │ {"level": "INF│ h       - Show selected task logs full-screen (toggle)      │uest_id": "req_ed7d325d6ef54865", "method":
                           │ "POST", "route│ s       - Stream all task logs (toggle)                     │
                           │ {"level": "INF│ Shift+h - Toggle task list                                  │uest_id": "req_71dc538c0b7d4fd3", "method":
                           │ "POST", "route│ p       - Toggle pinned task selection                      │
                           │ {"level": "INF│ /       - Filter tasks to search term                       │uest_id": "req_eb953dbda92547db", "method":
                           │ "GET", "route"│ ESC     - Clear filter                                      │
                           │               │ i       - Interact with task                                │
                           │               │ Ctrl+z  - Stop interacting with task                        │
                           │               │ c       - Copy logs selection (Only when logs are selected) │
                           │               │ u       - Scroll logs up                                    │
                           │               │ d       - Scroll logs down                                  │
                           │               │ Shift+u - Page logs up                                      │
                           │               │ Shift+d - Page logs down                                    │
                           │               │ Shift+c - Clear logs                                        │
                           │               │ t       - Jump to top of logs                               │
                           │               │ b       - Jump to bottom of logs                            │
                           │               └─────────────────────────────────────────────────────────────┘
↑ ↓ - Select               │
m - More binds             │    i - Interact   u/d - Scroll logs   U/D - Page logs   t/b - Jump to top/bottom
```

## Ctrl+C

A real Ctrl+C event through the console. (The first attempt sent nothing, because the test harness had Ctrl+C disabled; `ping -t` showed it. The driver now clears that flag.)

```text
cmd:
all children gone after 3.0 s
children still alive: []
processes from this worktree: []
listeners after: []
INFO:     Shutting down
INFO:     Application shutdown complete.

PowerShell:
all children gone after 4.1 s
PS C:\Users\Nayak\Desktop\Resume Projects\Credivision AI\.worktrees\turbo>
children still alive: []
processes from this worktree: []
listeners after: []
```

No process from the worktree was left and ports 3100, 8100 and 8200 were free. `make dev-ledger` was checked the same way.

## Without Fabric, LiveKit or Gnani

`pnpm dev:ledger` stays running and idle:

```text
                                   │ $ node --watch src/main.ts
                                   │ No Fabric identity in C:\Users\Nayak\Desktop\Resume Projects\Credivision AI\.worktrees\turbo\infra\fabric\fabric-
                                   │ samples\test-network\organizations\peerOrganizations\org1.example.com. Run "make fabric-up" and "make fabric-depl
                                   │ oy" first.
                                   │ Failed running 'src/main.ts'. Waiting for file changes before restarting...
```

`pnpm dev:voice` exits with one reason:

```text
$ uv run python -m agent.main start
Voice can't start. Set LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET, GNANI_API_KEY in .env. The chat interview w
orks without them.
[ELIFECYCLE] Command failed with exit code 1.
[WARN]  Local package.json exists, but node_modules missing, did you mean to install?

ERROR: command (C:\Users\Nayak\Desktop\Resume Projects\Credivision AI\.worktrees\turbo\apps\voice-agent) C:\nvm4w\no
dejs\pnpm.cmd run dev exited (1)
└─ @credivision/voice-agent#dev ──
```

`pnpm dev:all` keeps the rest up (voice marked with a cross, web and API listening):

```text
listeners (port, pid): [(3100, 6332), (8100, 22232)]
 »  @credivision/api#dev
 »  @credivision/web#dev
 »  @credivision/worker#dev
 »  @credivision/ledger-service#dev
 ⨯  @credivision/voice-agent#dev
```

With dummy LiveKit and Gnani keys the voice agent listened on port 8081 although `PORT=9999` was set, and Ctrl+C took 24.8 s while it retried its unreachable server.

## Other checks

- `pnpm setup:all`: ran to the end, seeded the four staff users; the two Docker containers were not recreated.
- `pnpm install --frozen-lockfile` in a fresh clone of the branch: passed (530 packages, turbo 2.11.17).
- `make check` (on the three commits above): exit 0. Lint and types clean; API 1809 passed, 4 skipped; web 195 passed; voice 59 passed; ledger and chaincode suites passed.

## Not verified

- macOS and Linux. The scripts use only `&&` and tools that run there, and CI calls `make setup`, which now calls `pnpm setup:all`; CI has not run.
- The ledger service against a running Fabric network, and the voice agent against real LiveKit and Gnani.
- The terminal UI in an actual Windows Terminal window: it was captured through a pseudo-terminal.

## For the owner

- The `.env` in this worktree names `LLM_MODEL`, `LLM_API_KEY` and `GNANI_VOICE`, which this code does not read (it reads `GROQ_MODEL`, `GROQ_API_KEY` and `GNANI_TTS_VOICE`), and they are empty here.
