"""Create .env with random development secrets. Never changes a value that is already set."""

import base64
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"


def defaults() -> dict[str, str]:
    admin, app = secrets.token_hex(16), secrets.token_hex(16)
    host = "127.0.0.1:15432/credivision"
    return {
        "APP_ENV": "development",
        "APP_BASE_URL": "http://localhost:3100",
        "API_INTERNAL_URL": "http://127.0.0.1:8100",
        "POSTGRES_ADMIN_PASSWORD": admin,
        "DATABASE_URL": f"postgresql+psycopg://credivision_app:{app}@{host}",
        "DATABASE_ADMIN_URL": f"postgresql+psycopg://postgres:{admin}@{host}",
        "REDIS_URL": "redis://127.0.0.1:16379/0",
        "SESSION_SECRET": secrets.token_urlsafe(48),
        "FIELD_ENCRYPTION_KEY": base64.b64encode(secrets.token_bytes(32)).decode(),
        "LEDGER_HMAC_KEY": secrets.token_urlsafe(48),
        "INTERNAL_SERVICE_TOKEN": secrets.token_urlsafe(48),
        "LEDGER_SERVICE_TOKEN": secrets.token_urlsafe(48),
        "LLM_PROVIDER": "fake",
        "STORAGE_BACKEND": "local",
        "S3_REGION": "ap-south-1",
        "LEDGER_BACKEND": "fake",
        "LEDGER_SERVICE_URL": "http://127.0.0.1:8200",
        "FACE_BACKEND": "fake",
        "LIVENESS_BACKEND": "fake",
        "DEMO_LOCATION_OVERRIDE": "false",
        "POLICY_VERSION": "edu-demo-1.0",
        "SEED_STAFF_PASSWORD": secrets.token_urlsafe(12),
    }


def read(path: Path) -> dict[str, str]:
    pairs = (
        line.split("=", 1)
        for line in path.read_text("utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    return {key.strip(): value.strip() for key, value in pairs}


def main() -> None:
    names = read(ROOT / ".env.example")
    current = read(ENV) if ENV.exists() else {}
    generated = defaults()
    # Database passwords belong together, so keep all three or make all three.
    if current.get("DATABASE_URL"):
        for key in ("POSTGRES_ADMIN_PASSWORD", "DATABASE_ADMIN_URL"):
            generated.pop(key)
    values = {name: current.get(name) or generated.get(name, "") for name in names}
    extra = {name: value for name, value in current.items() if name not in names}
    ENV.write_text(
        "".join(f"{k}={v}\n" for k, v in {**values, **extra}.items()), "utf-8", newline="\n"
    )
    print(f"{'Updated' if current else 'Created'} {ENV.name}")


if __name__ == "__main__":
    main()
