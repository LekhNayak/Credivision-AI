# Task: Turborepo for local development

**Status:** done on 2026-12-26, waiting for review. See `docs/progress/turborepo.md`.
**Who:** one agent on Sonnet 5.6, in its own worktree. The lead reviews and merges.
**Approved:** by the owner on 2026-12-26 (SC-13).

## The owner's prompt, word for word

> Set up Turborepo in this repository so I can start all required local services with one command and use them simultaneously on their own ports. Implement and verify the setup.
>
> 1. Inspect the repo first. Identify each service, its existing dev command, port, environment files, and which other services call it. Use the repo's existing package manager and lockfile. Keep the existing directory layout.
>
> 2. Add Turbo at the workspace root. Give every local service a workspace package with a unique name and a `dev` script that runs its existing startup command. If a service is Python or another non-Node runtime, add a minimal `package.json` wrapper. For Python, reuse the existing environment and dependency tooling. If setup is currently manual, add a separate setup command that installs dependencies into a per-service environment and works on Windows, macOS, and Linux.
>
> 3. Configure `dev` in `turbo.json` with `persistent: true` and `cache: false`. Enable the Turbo terminal UI so I can switch between service logs. Keep the services' existing environment-loading behavior and pass through any shell variables they need. Add a root `dev` script that runs `turbo run dev`. Add filtered scripts for useful subsets, such as `dev:web`, using the actual workspace package names. Run the dev tasks concurrently and keep dependency installation as a separate command.
>
> 4. Give each service a distinct, predictable port. Reuse existing ports where possible. Check that frontend API URLs, backend service URLs, proxies, and CORS settings agree with those ports. Set `PORT` per service where needed, since a shared shell-level `PORT` can make multiple services try to bind to the same port. Update example env files with the local values.
>
> 5. Verify the task graph with `turbo run dev --dry=json` using the repo's package manager. Then actually start the full stack with the root dev command. Confirm the services respond on their expected ports at the same time, check at least one request between services, and confirm Ctrl+C stops the processes. If credentials or external dependencies block any check, report exactly what you verified and what remains blocked.
>
> 6. Update the README with the install, setup, and launch commands, a service-to-port table, and any filtered dev commands. In your final response, give me the exact command to run and the local URLs.

## What the lead adds for this repo

Check each point against the code. The code wins if it has changed.

| Service | Folder | Starts with today | Port | Called by |
|---|---|---|---|---|
| Web | `apps/web` | `pnpm dev` | 3100 | The browser |
| API | `apps/api` | `make dev-api` (uvicorn) | 8100 | Web proxy, voice agent, LiveKit webhooks |
| Worker | `apps/api` (same code as the API) | `make dev-worker` (arq) | None | Nobody. It polls PostgreSQL |
| Ledger service | `apps/ledger-service` | `make dev-ledger` (`pnpm dev`) | 8200 | Worker and API, only when `LEDGER_BACKEND=fabric` |
| Voice agent | `apps/voice-agent` | `make dev-voice` (`python -m agent.main start`) | Check: LiveKit agents open a small health port | LiveKit. It calls the API |
| PostgreSQL, Redis | Docker Compose | `docker compose up -d --wait` | 15432, 16379 | API, worker |
| LiveKit, egress | Docker Compose, `video` profile | `make video-up` | 7880 to 7882 | Web, voice agent |
| Fabric network | `infra/fabric` | `make fabric-up`, `make fabric-deploy` | Its own | Ledger service |

- **Package manager:** pnpm 11 with one root lockfile. Python uses `uv` with one environment per service. `make setup` already installs everything on a clean clone, so reuse it.
- **One log per process:** the API and the worker share a folder but need separate Turbo packages, so that their logs are separate. A folder can hold only one package.
- **The core must start with no keys and no Fabric.** The default command starts web, API and worker. The ledger service and the voice agent must not crash the rest when Fabric, LiveKit or Gnani isn't set up. Give them filtered scripts, and say plainly in their logs why they're idle.
- **Docker services** aren't Turbo tasks. The root `dev` command must make sure PostgreSQL and Redis are up first.
- **`.env.example` holds names only** (SEC-07, tested by `test_env_example.py`). "Update example env files with the local values" therefore means documenting the default ports and URLs in its comments. `scripts/setup_env.py` writes the real local values.
- **Turbo's strict environment mode** hides shell variables from tasks. Each service reads the root `.env` in its own way, so check every one.
- **`/internal` must stay unreachable** from the web proxy (SEC-08). There is no CORS today, because the browser only talks to port 3100. Keep it that way.
- **Keep `make dev` working** by letting it call the new command, so that there is one way to start things.
- **Windows 11 first**, with about 1.8 GB of free memory. Check Ctrl+C in a real terminal, and check afterwards that no `node`, `python` or `uv` process from this repo is left and that ports 3100, 8100 and 8200 are free. Never touch the owner's other containers.
- **No README exists yet.** Create a short one with the sections the prompt asks for. Phase 8 extends it.
