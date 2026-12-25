"""The shared Groq client. No network and no key: responses come from a stub transport."""

import json

import httpx
import pytest

from app.core.interfaces import ExtractionResult, LLMError
from app.providers.groq import VISION_MODEL, complete_json, strict_schema

TEXT_MODEL = "openai/gpt-oss-120b"  # GROQ_MODEL may name it

GOOD = {
    "intent": "ANSWER",
    "candidates": [
        {
            "field_key": "tenure_months",
            "raw_value": "5 years",
            "normalized_value": 60,
            "evidence_quote": "5 years",
            "confidence": 0.9,
        }
    ],
}


def _call(handler, model=TEXT_MODEL):
    return complete_json(
        "test-key",
        model,
        [{"role": "user", "content": "my secret transcript"}],
        ExtractionResult,
        transport=httpx.MockTransport(handler),
    )


def _reply(content: str, finish: str = "stop") -> httpx.Response:
    body = {"choices": [{"finish_reason": finish, "message": {"content": content}}]}
    return httpx.Response(200, json=body)


@pytest.mark.parametrize(("model", "effort"), [(TEXT_MODEL, "low"), (VISION_MODEL, "none")])
def test_D_08_groq_request_asks_for_strict_json(model, effort):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return _reply(json.dumps(GOOD))

    result = _call(handler, model)
    assert result.candidates[0].normalized_value == 60
    body = json.loads(seen[0].content)
    assert seen[0].headers["authorization"] == "Bearer test-key"
    assert (body["model"], body["temperature"], body["reasoning_effort"]) == (model, 0, effort)
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["strict"] is True


def test_D_08_strict_schema_requires_every_field_and_forbids_extras():
    schema = strict_schema(ExtractionResult)
    for part in (schema, *schema["$defs"].values()):
        if part["type"] == "object":
            assert part["additionalProperties"] is False
            assert part["required"] == list(part["properties"])
    text = json.dumps(schema)
    assert not any(f'"{word}"' in text for word in ("default", "minimum", "maximum"))


@pytest.mark.parametrize(
    "handler",
    [
        lambda r: httpx.Response(429, json={"error": {"message": "my secret transcript"}}),
        lambda r: httpx.Response(500, text="my secret transcript"),
        lambda r: httpx.Response(200, json={"unexpected": True}),
        lambda r: _reply("my secret transcript"),
        lambda r: _reply(json.dumps({"intent": "APPROVE", "candidates": []})),
        lambda r: _reply(json.dumps(GOOD), finish="length"),
    ],
)
def test_INT_14_any_groq_failure_is_one_safe_error(handler):
    with pytest.raises(LLMError) as caught:
        _call(handler)
    assert "secret" not in str(caught.value)
    assert caught.value.__cause__ is None  # nothing sensitive hangs off the traceback


def test_INT_14_a_timeout_is_an_llm_error():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    with pytest.raises(LLMError, match="ReadTimeout"):
        _call(handler)
