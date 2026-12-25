"""A bad adapter setting stops the process at start-up, not on the first request (SDD 4.3)."""

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import worker
from app.core.config import get_settings
from app.main import app
from app.providers.registry import get_providers


@pytest.fixture
def broken(monkeypatch):
    get_providers.cache_clear()
    monkeypatch.setattr(get_settings(), "ledger_backend", "fabric")
    yield
    get_providers.cache_clear()


def test_LED_01_the_api_refuses_to_start_without_ledger_settings(broken):
    with pytest.raises(ValueError, match="LEDGER_SERVICE"), TestClient(app):
        pass


def test_LED_01_the_worker_refuses_to_start_without_ledger_settings(broken):
    with pytest.raises(ValueError, match="LEDGER_SERVICE"):
        asyncio.run(worker.WorkerSettings.on_startup({}))


def test_section_4_3_the_api_starts_with_the_fakes():
    with TestClient(app, base_url="https://testserver") as client:
        assert client.get("/health/live").status_code == 200
