"""The Gnani and LiveKit configuration of SDD 7.5, in one place."""

import logging

from livekit.agents import AgentSession, APIConnectOptions
from livekit.agents.voice.agent_session import SessionConnectOptions
from livekit.plugins import gnani
from livekit.plugins.gnani.stt import GNANI_STT_BASE_URL
from livekit.plugins.gnani.tts import GNANI_TTS_BASE_URL

from agent.contract import Language
from agent.settings import Settings

# One quick retry for speech output, so a failure surfaces within the 10 s of VOI-08.
QUICK = APIConnectOptions(max_retry=1, retry_interval=1.0, timeout=4.0)


def spoken_languages(language: Language, model: str) -> list[str]:
    """People mix English into Hindi and Marathi. Only prisma-v3.0 can listen for both."""
    if language == Language.en_IN or model != "prisma-v3.0":
        return [language.value]
    return [language.value, Language.en_IN.value]


def make_stt(
    settings: Settings, language: Language, base_url: str = GNANI_STT_BASE_URL
) -> gnani.STT:
    # No names, answers or contact details go into Gnani's context options.
    return gnani.STT(
        model=settings.gnani_stt_model,  # type: ignore[arg-type]  # checked in load_settings
        language=spoken_languages(language, settings.gnani_stt_model),
        format="verbatim",  # amounts stay as spoken, so Python can check them (INT-05)
        api_key=settings.gnani_api_key.get_secret_value(),
        base_url=base_url,
    )


def make_tts(
    settings: Settings, language: Language, base_url: str = GNANI_TTS_BASE_URL
) -> gnani.TTS:
    return gnani.TTS(
        model=settings.gnani_tts_model,
        language=language.value,
        voice=settings.gnani_tts_voice,
        synthesize_method="websocket",
        api_key=settings.gnani_api_key.get_secret_value(),
        base_url=base_url,
    )


def make_session(stt: gnani.STT, tts: gnani.TTS) -> AgentSession[None]:
    """No LLM is attached (VOI-02). Gnani's own speech events end a turn (VOI-03)."""
    return AgentSession(
        vad=None,
        stt=stt,
        tts=tts,
        turn_handling={
            "turn_detection": "stt",
            "endpointing": {"min_delay": 0.2},
            "preemptive_generation": {"enabled": False},
        },
        conn_options=SessionConnectOptions(tts_conn_options=QUICK),
        user_away_timeout=None,
    )


def drop_private_fields(record: logging.LogRecord) -> bool:
    """SEC-04: LiveKit marks transcripts in its log records with lk.pii."""
    for name in [name for name in vars(record) if name.startswith("lk.pii")]:
        delattr(record, name)
    return True
