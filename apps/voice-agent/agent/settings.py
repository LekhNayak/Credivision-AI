"""Settings from the environment (SDD 15.3). Voice does not start without its keys."""

import logging
from pathlib import Path
from typing import get_args

from livekit.plugins.gnani import models
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)
REPO_ROOT = Path(__file__).resolve().parents[3]
VOICES = {
    "timbre-v3.0": get_args(models.GnaniTTSV30Voices),
    "timbre-v2.5": get_args(models.GnaniTTSV25Voices),
}
NEEDED = (
    "livekit_url",
    "livekit_api_key",
    "livekit_api_secret",
    "gnani_api_key",
    "internal_service_token",
)


class SetupError(Exception):
    """The message says what to fix."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_ignore_empty=True, extra="ignore"
    )

    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: SecretStr = SecretStr("")
    gnani_api_key: SecretStr = SecretStr("")
    gnani_stt_model: str = "prisma-v3.0"
    gnani_tts_model: str = "timbre-v3.0"
    gnani_tts_voice: str = "Sunaina"
    internal_service_token: SecretStr = SecretStr("")
    api_internal_url: str = "http://localhost:8100"


def load_settings(needed: tuple[str, ...] = NEEDED) -> Settings:
    settings = Settings()
    empty = ("", SecretStr(""))
    if missing := [name.upper() for name in needed if getattr(settings, name) in empty]:
        raise SetupError(
            f"Voice can't start. Set {', '.join(missing)} in .env. The chat interview works "
            "without them."
        )
    if settings.gnani_stt_model not in models.STT_MODELS:
        known = ", ".join(models.STT_MODELS)
        raise SetupError(f"GNANI_STT_MODEL={settings.gnani_stt_model} is not one of {known}.")
    voices = VOICES.get(settings.gnani_tts_model)
    if voices is None:
        known = ", ".join(VOICES)
        raise SetupError(f"GNANI_TTS_MODEL={settings.gnani_tts_model} is not one of {known}.")
    if settings.gnani_tts_voice not in voices:
        raise SetupError(
            f"GNANI_TTS_VOICE={settings.gnani_tts_voice} is not a {settings.gnani_tts_model} "
            f"voice. Choose one of: {', '.join(voices)}."
        )
    if settings.gnani_tts_model == "timbre-v2.5":
        log.warning(
            "timbre-v2.5 voices each suit one language. %s will sound wrong in the others. "
            "Use timbre-v3.0 for all three.",
            settings.gnani_tts_voice,
        )
    return settings
