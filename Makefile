# Needs: Docker, uv, Node 22+ with pnpm, and make. Run `make` for the list.
# Recipes use only commands that work in both sh and Windows cmd.

.DEFAULT_GOAL := help
API := cd apps/api &&
WEB := cd apps/web &&

# Parts that arrive with later tasks join in once their folder exists.
HAS_VOICE := $(if $(wildcard apps/voice-agent/pyproject.toml),yes)
HAS_LEDGER := $(if $(wildcard apps/ledger-service/package.json),yes)
HAS_CHAINCODE := $(if $(wildcard chaincode/credivision-anchor/go.mod),yes)

TESTS := test-api test-web $(if $(HAS_VOICE),test-voice) $(if $(HAS_LEDGER),test-ledger) $(if $(HAS_CHAINCODE),test-chaincode)
LINTS := lint-api lint-web $(if $(HAS_VOICE),lint-voice) $(if $(HAS_LEDGER),lint-ledger)

.PHONY: help setup up down reset dev dev-api dev-worker dev-web dev-voice dev-ledger test check lint types \
	test-api test-web test-voice test-ledger test-chaincode lint-api lint-web lint-voice lint-ledger \
	video-up fabric-up fabric-deploy fabric-down

help:
	@echo setup          First run: .env, dependencies, database, demo staff
	@echo dev            API, worker and web app on http://localhost:3100
	@echo dev-voice      Voice interviewer. Needs LiveKit and Gnani keys
	@echo dev-ledger     Ledger service. Needs fabric-up and fabric-deploy first
	@echo test           Every test suite, in parallel. Needs no API keys
	@echo check          Lint, types and tests
	@echo types          Rebuild the OpenAPI file and the generated clients
	@echo video-up       Local LiveKit server and recorder
	@echo fabric-up / fabric-deploy / fabric-down    Local two-organisation ledger
	@echo down / reset   Stop the containers / stop them and delete the demo database

setup:
	uv run --no-project python scripts/setup_env.py
	uv sync --project apps/api
	pnpm install --frozen-lockfile
	$(if $(HAS_VOICE),uv sync --project apps/voice-agent)
	docker compose up -d --wait
	$(API) uv run python -m app.manage init-db
	$(API) uv run python -m app.manage seed

up:
	docker compose up -d --wait

down:
	docker compose --profile video down

reset:
	docker compose --profile video down --volumes

dev: up
	$(MAKE) -j3 dev-api dev-worker dev-web

dev-api:
	$(API) uv run uvicorn app.main:app --port 8100 --reload --no-access-log --no-proxy-headers

dev-worker:
	$(API) uv run arq app.worker.WorkerSettings

dev-web:
	$(WEB) pnpm dev

dev-voice:
	cd apps/voice-agent && uv run python -m agent.main start

dev-ledger:
	cd apps/ledger-service && pnpm dev

test: up
	$(MAKE) -j3 $(TESTS)

lint:
	$(MAKE) -j3 $(LINTS)

check: lint test

types:
	$(API) uv run python -m app.manage export-openapi
	$(WEB) pnpm types
	cd apps/voice-agent && uv run datamodel-codegen

test-api:
	$(API) uv run pytest -n 4

test-web:
	$(WEB) pnpm test

test-voice:
	cd apps/voice-agent && uv run pytest

test-ledger:
	cd apps/ledger-service && pnpm test

test-chaincode:
	cd chaincode/credivision-anchor && go vet ./... && go test ./...

lint-api:
	$(API) uv run ruff check app tests && uv run ruff format --check app tests && uv run mypy app

lint-web:
	$(WEB) pnpm lint && pnpm typecheck

lint-voice:
	cd apps/voice-agent && uv run ruff check . && uv run ruff format --check . && uv run mypy .

lint-ledger:
	cd apps/ledger-service && pnpm lint

video-up:
	docker compose --profile video up -d --wait

fabric-up:
	uv run --no-project python infra/fabric/fabric.py up

fabric-deploy:
	uv run --no-project python infra/fabric/fabric.py deploy

fabric-down:
	uv run --no-project python infra/fabric/fabric.py down
