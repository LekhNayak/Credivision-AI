import logging

import pytest

from agent.settings import Settings, SetupError, load_settings

GOOD = {
    "LIVEKIT_URL": "ws://localhost:7880",
    "LIVEKIT_API_KEY": "key",
    "LIVEKIT_API_SECRET": "secret",
    "GNANI_API_KEY": "gnani",
    "INTERNAL_SERVICE_TOKEN": "token",
}


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    """Only what a test sets counts, whatever the developer's .env holds."""
    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for name in [*GOOD, "GNANI_STT_MODEL", "GNANI_TTS_MODEL", "GNANI_TTS_VOICE"]:
        monkeypatch.delenv(name, raising=False)


def use(monkeypatch, **values):
    for name, value in (GOOD | values).items():
        monkeypatch.setenv(name, value)


def test_section_7_5_defaults(monkeypatch):
    use(monkeypatch)
    settings = load_settings()
    assert settings.gnani_stt_model == "prisma-v3.0"
    assert settings.gnani_tts_model == "timbre-v3.0"
    assert settings.gnani_tts_voice == "Sunaina"
    assert settings.api_internal_url == "http://localhost:8100"


def test_section_7_5_empty_values_count_as_missing(monkeypatch):
    use(monkeypatch, GNANI_API_KEY="", LIVEKIT_URL="", GNANI_TTS_VOICE="")
    with pytest.raises(SetupError) as error:
        load_settings()
    assert "GNANI_API_KEY" in str(error.value) and "LIVEKIT_URL" in str(error.value)
    assert "chat" in str(error.value)
    assert "LIVEKIT_API_KEY" not in str(error.value)


@pytest.mark.parametrize(
    ("model", "voice"),
    [("timbre-v3.0", "Nobody"), ("timbre-v3.0", "Nalini"), ("timbre-v2.5", "Sunaina")],
)
def test_section_7_5_an_unlisted_voice_is_refused(monkeypatch, model, voice):
    use(monkeypatch, GNANI_TTS_MODEL=model, GNANI_TTS_VOICE=voice)
    with pytest.raises(SetupError, match=voice):
        load_settings()


@pytest.mark.parametrize(
    "bad", [{"GNANI_STT_MODEL": "prisma-v9"}, {"GNANI_TTS_MODEL": "timbre-v2.0"}]
)
def test_section_7_5_an_unknown_model_is_refused(monkeypatch, bad):
    use(monkeypatch, **bad)
    with pytest.raises(SetupError, match=next(iter(bad.values()))):
        load_settings()


def test_section_7_5_an_older_voice_gets_a_warning(monkeypatch, caplog):
    use(monkeypatch, GNANI_TTS_MODEL="timbre-v2.5", GNANI_TTS_VOICE="Nalini")
    with caplog.at_level(logging.WARNING):
        load_settings()
    assert "one language" in caplog.text


def test_SEC_07_keys_are_not_shown(monkeypatch):
    use(monkeypatch)
    assert "gnani'" not in repr(load_settings()) and "secret'" not in repr(load_settings())
