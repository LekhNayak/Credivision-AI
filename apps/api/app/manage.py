"""Command line tasks: python -m app.manage <command>."""

import argparse
import os
import secrets
import sys
from pathlib import Path

import psycopg
import yaml
from alembic import command
from alembic.config import Config
from psycopg import sql
from sqlalchemy import make_url, select

from app.core.auth import hash_password
from app.core.config import REPO_ROOT, get_settings
from app.core.db import session_factory
from app.core.enums import StaffRole
from app.core.models import StaffUser

API_ROOT = Path(__file__).resolve().parents[1]
STAFF = (
    ("admin@demo.example", "Admin (demo)", StaffRole.ADMIN),
    ("officer@demo.example", "Officer Iyer (demo)", StaffRole.OFFICER),
    ("officer2@demo.example", "Officer Khan (demo)", StaffRole.OFFICER),
    ("auditor@demo.example", "Auditor Das (demo)", StaffRole.AUDITOR),
)


def _alembic(database: str) -> Config:
    config = Config()
    config.set_main_option("script_location", str(API_ROOT / "migrations"))
    config.attributes["database"] = database
    return config


def init_db(database: str | None = None, *, recreate: bool = False) -> None:
    """Create the app role and the database if they are missing, then migrate."""
    settings = get_settings()
    if settings.database_admin_url is None:
        sys.exit("DATABASE_ADMIN_URL is not set. Run make setup.")
    admin = make_url(settings.database_admin_url.get_secret_value())
    app = make_url(settings.database_url.get_secret_value())
    name = database or str(app.database)
    with psycopg.connect(
        host=admin.host,
        port=admin.port,
        user=admin.username,
        password=str(admin.password),
        dbname="postgres",
        autocommit=True,
    ) as conn:
        role = sql.Identifier(str(app.username))
        exists = conn.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = %s", (app.username,)
        ).fetchone()
        conn.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(
                sql.SQL("ALTER" if exists else "CREATE"), role, sql.Literal(str(app.password))
            )
        )
        if recreate:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )
        if not conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone():
            conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    command.upgrade(_alembic(name), "head")


def make_migration(message: str) -> None:
    command.revision(
        _alembic(str(make_url(get_settings().database_url.get_secret_value()).database)),
        message,
        autogenerate=True,
    )


def seed() -> None:
    """Demo staff. Safe to run again: existing users keep their passwords."""
    password = _seed_password()
    with session_factory().begin() as db:
        for email, name, role in STAFF:
            if db.scalar(select(StaffUser).where(StaffUser.email == email)) is None:
                db.add(
                    StaffUser(
                        email=email,
                        display_name=name,
                        role=role,
                        password_hash=hash_password(password),
                    )
                )
    print("Seeded staff:", ", ".join(email for email, _, _ in STAFF))


def _seed_password() -> str:
    if value := os.environ.get("SEED_STAFF_PASSWORD"):
        return value
    env = REPO_ROOT / ".env"
    if env.exists():
        for line in env.read_text("utf-8").splitlines():
            if line.startswith("SEED_STAFF_PASSWORD=") and line.split("=", 1)[1]:
                return line.split("=", 1)[1]
    value = secrets.token_urlsafe(12)
    print(f"SEED_STAFF_PASSWORD is not set. Using: {value}")
    return value


def openapi_yaml() -> str:
    from app.main import app

    return yaml.safe_dump(app.openapi(), sort_keys=False, allow_unicode=True, width=100)


def export_openapi() -> None:
    path = REPO_ROOT / "contracts" / "openapi.yaml"
    path.write_text(openapi_yaml(), "utf-8", newline="\n")
    print(f"Wrote {path.relative_to(REPO_ROOT)}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.manage")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init-db")
    commands.add_parser("seed")
    commands.add_parser("export-openapi")
    commands.add_parser("purge", help="Delete data that is past its retention period")
    revision = commands.add_parser("make-migration")
    revision.add_argument("message")
    args = parser.parse_args()
    if args.command == "init-db":
        init_db()
    elif args.command == "seed":
        seed()
    elif args.command == "export-openapi":
        export_openapi()
    elif args.command == "make-migration":
        make_migration(args.message)
    elif args.command == "purge":
        from app.core.retention import purge_expired
        from app.providers.registry import get_providers

        with session_factory().begin() as db:
            print(purge_expired(db, get_providers()))


if __name__ == "__main__":
    main()
