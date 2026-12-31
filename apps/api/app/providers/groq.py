"""Groq chat completions with strict JSON output. Shared by extraction and document reading."""

import time
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.core.interfaces import LLMError

URL = "https://api.groq.com/openai/v1/chat/completions"
VISION_MODEL = "qwen/qwen3.8-27b"  # the model that accepts images
# Connecting plus waiting stays inside the 8 s limit (INT-14).
TIMEOUT = httpx.Timeout(6, connect=2)
# Strict mode is not documented to accept these. Pydantic checks them on the reply instead.
UNSUPPORTED = {"default", "minimum", "maximum", "title"}


def strict_schema(output: type[BaseModel]) -> dict[str, Any]:
    """Groq's strict mode needs every field required and no extra properties."""

    def fix(node: Any, *, names: bool = False) -> Any:
        if isinstance(node, list):
            return [fix(item) for item in node]
        if not isinstance(node, dict):
            return node
        # Inside "properties" and "$defs" the keys are names, not keywords.
        fixed = {
            key: fix(value, names=key in ("properties", "$defs"))
            for key, value in node.items()
            if names or key not in UNSUPPORTED
        }
        if not names and "properties" in fixed:
            fixed |= {"required": list(fixed["properties"]), "additionalProperties": False}
        return fixed

    schema: dict[str, Any] = fix(output.model_json_schema())
    return schema


def complete_json[T: BaseModel](
    api_key: str,
    model: str,
    messages: list[dict[str, Any]],
    output: type[T],
    *,
    transport: httpx.BaseTransport | None = None,
    patience: float = 0,
) -> T:
    """Raises LLMError without any prompt or reply text in it (SEC-04).

    One attempt. With `patience`, a busy Groq is asked once more, if it names a wait (in seconds)
    that is no longer than that.
    """
    body = {
        "model": model,
        "messages": messages,
        "temperature": 0,
        "reasoning_effort": "none" if model.startswith("qwen/") else "low",
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": output.__name__,
                "strict": True,
                "schema": strict_schema(output),
            },
        },
    }
    headers = {"Authorization": f"Bearer {api_key}"}
    try:
        with httpx.Client(timeout=TIMEOUT, transport=transport) as client:
            response = client.post(URL, json=body, headers=headers)
            if response.status_code == 429 and patience:
                wait = float(response.headers.get("retry-after", "inf"))
                if wait <= patience:
                    time.sleep(wait)
                    response = client.post(URL, json=body, headers=headers)
        if response.status_code != 200:
            raise LLMError(f"Groq returned {response.status_code}")
        choice = response.json()["choices"][0]
        if choice["finish_reason"] != "stop":
            raise LLMError("Groq stopped early")
        return output.model_validate_json(choice["message"]["content"])
    except (httpx.HTTPError, ValidationError, ValueError, KeyError, IndexError, TypeError) as error:
        problem = type(error).__name__
    raise LLMError(f"Groq call failed: {problem}")
