"""Fixtures. Each checkout and each xdist worker gets its own database and Redis prefix."""

import hashlib
import os
import sys
import tempfile
import threading
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path

import psycopg
import pytest
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import create_engine, event, make_url, text
from sqlalchemy.orm import Session

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(Path(__file__).parent))

from app.core.config import Settings, get_settings  # noqa: E402

# Only local infrastructure and generated secrets come from .env. Real provider keys never do.
LOCAL = (
    "DATABASE_URL",
    "DATABASE_ADMIN_URL",
    "REDIS_URL",
    "SESSION_SECRET",
    "FIELD_ENCRYPTION_KEY",
    "LEDGER_HMAC_KEY",
    "INTERNAL_SERVICE_TOKEN",
)
for _name in {field.upper() for field in Settings.model_fields} - set(LOCAL):
    os.environ.pop(_name, None)
for _name, _value in dotenv_values(ROOT / ".env").items():
    if _name in LOCAL and _value:
        os.environ.setdefault(_name, _value)
Settings.model_config["env_file"] = None
FAKES = {
    "APP_ENV": "test",
    "LLM_PROVIDER": "fake",
    "STORAGE_BACKEND": "local",
    "LEDGER_BACKEND": "fake",
    "FACE_BACKEND": "fake",
    "LIVENESS_BACKEND": "fake",
    "DEMO_LOCATION_OVERRIDE": "false",
    "POLICY_VERSION": "edu-demo-1.0",
    "APP_BASE_URL": "https://testserver",
}
os.environ.update(FAKES)

CHECKOUT = hashlib.sha256(str(ROOT).lower().encode()).hexdigest()[:8]
TEMPLATE = f"cv_test_{CHECKOUT}_template"
WORKER = os.environ.get("PYTEST_XDIST_WORKER", "main")
DATABASE = f"cv_test_{CHECKOUT}_{WORKER}"
os.environ["REDIS_PREFIX"] = f"cvtest:{CHECKOUT}:{WORKER}:"
os.environ["STORAGE_LOCAL_PATH"] = str(Path(tempfile.gettempdir()) / f"cv-test-{CHECKOUT}-{WORKER}")

_ADMIN = make_url(get_settings().database_admin_url.get_secret_value())
_APP = make_url(get_settings().database_url.get_secret_value())
os.environ["DATABASE_URL"] = _APP.set(database=DATABASE).render_as_string(hide_password=False)
get_settings.cache_clear()

from app import manage  # noqa: E402
from app.core.auth import hash_password  # noqa: E402
from app.core.db import engine, session_factory  # noqa: E402
from app.core.enums import StaffRole  # noqa: E402
from app.core.models import StaffUser  # noqa: E402
from app.core.redis import prefixed, redis_client  # noqa: E402
from app.main import app  # noqa: E402
from app.providers.registry import Providers, get_providers  # noqa: E402

PASSWORD = "demo-password-1"
_PASSWORD_HASH = hash_password(PASSWORD)


def _admin_exec(statement: str, name: str, **names: str) -> None:
    with psycopg.connect(
        host=_ADMIN.host,
        port=_ADMIN.port,
        user=_ADMIN.username,
        password=str(_ADMIN.password),
        dbname="postgres",
        autocommit=True,
    ) as conn:
        parts = {k: sql.Identifier(v) for k, v in {"name": name, **names}.items()}
        conn.execute(sql.SQL(statement).format(**parts))


def pytest_configure(config: pytest.Config) -> None:
    if hasattr(config, "workerinput") or config.option.collectonly:
        return
    # Two runs in one checkout would share databases and break each other's tests.
    guard = psycopg.connect(
        host=_ADMIN.host,
        port=_ADMIN.port,
        user=_ADMIN.username,
        password=str(_ADMIN.password),
        dbname="postgres",
        autocommit=True,
    )
    locked = guard.execute("SELECT pg_try_advisory_lock(%s)", (int(CHECKOUT, 16),)).fetchone()
    if not locked or not locked[0]:
        pytest.exit("Another test run is using this checkout. Wait for it to finish.", 3)
    config.add_cleanup(guard.close)  # closing the connection releases the lock
    manage.init_db(TEMPLATE, recreate=True)


@pytest.fixture(scope="session", autouse=True)
def _database() -> Iterator[None]:
    _admin_exec("DROP DATABASE IF EXISTS {name} WITH (FORCE)", DATABASE)
    _admin_exec("CREATE DATABASE {name} TEMPLATE {template}", DATABASE, template=TEMPLATE)
    # Throwaway database: skip waiting for the disk.
    _admin_exec("ALTER DATABASE {name} SET synchronous_commit = off", DATABASE)
    event.listen(engine(), "checkout", lambda *_: _touched.set())
    yield
    engine().dispose()
    _admin_exec("DROP DATABASE IF EXISTS {name} WITH (FORCE)", DATABASE)


@pytest.fixture(scope="session")
def admin_engine(_database: None):
    """The privileged role. Only for cleaning up and for the tamper test (LED-06)."""
    admin = create_engine(_ADMIN.set(database=DATABASE))
    yield admin
    admin.dispose()


_touched = threading.Event()


@pytest.fixture(autouse=True)
def _clean(admin_engine) -> Iterator[None]:
    yield
    if not _touched.is_set():  # a pure test: nothing to clean
        return
    _touched.clear()
    with admin_engine.begin() as conn:
        conn.execute(text("TRUNCATE applications, staff_users, idempotency_keys CASCADE"))
    if keys := list(redis_client().scan_iter(prefixed("*"))):
        redis_client().delete(*keys)
    get_providers.cache_clear()


@pytest.fixture
def db() -> Iterator[Session]:
    """A session that commits when the test asks it to."""
    with session_factory()() as session:
        yield session


@pytest.fixture
def providers() -> Providers:
    """The adapters in use. Replace a field to change one, for example providers.face."""
    return get_providers()


class Client(TestClient):
    """Sends the CSRF and idempotency headers a browser client would send."""

    def __init__(self, role: str = "applicant") -> None:
        super().__init__(app, base_url="https://testserver", raise_server_exceptions=False)
        self.role = role

    def request(self, method, url, **kw):  # type: ignore[no-untyped-def]
        headers = {"Idempotency-Key": uuid.uuid4().hex, **(kw.pop("headers", None) or {})}
        if self.role != "staff":
            headers.setdefault("X-Session-Role", self.role.upper())
        if token := self.cookies.get(f"cv_{self.role}_csrf"):
            headers.setdefault("X-CSRF-Token", token)
        path = (
            url
            if str(url).startswith(("/api", "/internal", "/health", "http"))
            else f"/api/v1{url}"
        )
        return super().request(method, path, headers=headers, **kw)


@pytest.fixture
def client() -> Client:
    return Client()


@pytest.fixture
def staff(db: Session) -> Callable[..., Client]:
    """staff("OFFICER") returns a signed-in client. Use another email for a second person."""

    def sign_in(role: str, email: str | None = None) -> Client:
        email = email or f"{role.lower()}@demo.example"
        if db.query(StaffUser).filter_by(email=email).first() is None:
            db.add(
                StaffUser(
                    email=email,
                    display_name=email.split("@")[0].title(),
                    role=StaffRole(role),
                    password_hash=_PASSWORD_HASH,
                )
            )
            db.commit()
        signed_in = Client("staff")
        response = signed_in.post("/staff/login", json={"email": email, "password": PASSWORD})
        assert response.status_code == 200, response.text
        return signed_in

    return sign_in
