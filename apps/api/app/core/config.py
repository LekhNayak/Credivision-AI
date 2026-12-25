"""Settings from the environment (SDD 15.3). Names are listed in .env.example."""

import base64
from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_ignore_empty=True, extra="ignore"
    )

    app_env: Literal["development", "test", "production"] = "development"
    app_base_url: str = "http://localhost:3100"
    database_url: SecretStr
    database_admin_url: SecretStr | None = None
    redis_url: str
    redis_prefix: str = "cv:"

    session_secret: SecretStr
    field_encryption_key: SecretStr
    ledger_hmac_key: SecretStr
    internal_service_token: SecretStr

    livekit_url: str | None = None
    livekit_api_key: str | None = None
    livekit_api_secret: SecretStr | None = None

    llm_provider: Literal["fake", "groq"] = "fake"
    groq_api_key: SecretStr | None = None
    groq_model: str = "openai/gpt-oss-120b"

    storage_backend: Literal["local", "s3"] = "local"
    storage_local_path: Path = REPO_ROOT / ".data" / "storage"
    s3_bucket: str | None = None
    s3_region: str = "ap-south-1"

    ledger_backend: Literal["fake", "fabric"] = "fake"
    ledger_service_url: str | None = None
    ledger_service_token: SecretStr | None = None

    face_backend: Literal["fake", "insightface"] = "fake"
    liveness_backend: Literal["fake", "minifasnet"] = "fake"

    demo_location_override: bool = False
    policy_version: str = "edu-demo-1.0"

    @field_validator("field_encryption_key")
    @classmethod
    def _key_is_256_bits(cls, value: SecretStr) -> SecretStr:
        if len(base64.b64decode(value.get_secret_value(), validate=True)) != 32:
            raise ValueError("FIELD_ENCRYPTION_KEY must be 32 bytes in base64")
        return value

    @field_validator("session_secret", "ledger_hmac_key", "internal_service_token")
    @classmethod
    def _secret_is_long(cls, value: SecretStr) -> SecretStr:
        if len(value.get_secret_value()) < 32:
            raise ValueError("Secrets must have at least 32 characters")
        return value


@cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
