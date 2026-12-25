"""Section 4.3: the suite runs on fakes, whatever keys the developer's .env holds."""

from app.core.config import get_settings


def test_section_4_3_the_suite_never_sees_a_developers_keys():
    settings = get_settings()
    assert (settings.app_env, settings.llm_provider, settings.ledger_backend) == (
        "test",
        "fake",
        "fake",
    )
    for name in ("groq_api_key", "livekit_url", "livekit_api_key", "livekit_api_secret"):
        assert getattr(settings, name) is None, name
    assert settings.model_config["env_file"] is None
