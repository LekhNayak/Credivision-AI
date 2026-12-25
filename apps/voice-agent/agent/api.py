"""The interview engine's internal API. Types come from contracts/openapi.yaml (SEC-08)."""

import aiohttp
from pydantic import BaseModel, ValidationError

from agent.contract import (
    ErrorResponse,
    InternalInterviewView,
    Language,
    TurnRequest,
    TurnResponse,
)


class ApiDown(Exception):
    """No usable answer. Asking again with the same turn ID is safe (INT-13)."""


class ApiRefused(Exception):
    """The API said no, for example because the interview has ended."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class InterviewApi:
    TIMEOUT = aiohttp.ClientTimeout(total=20)  # the engine may need two LLM attempts of 8 s

    def __init__(
        self, http: aiohttp.ClientSession, base_url: str, token: str, session_id: str
    ) -> None:
        self.http = http
        self.url = f"{base_url.rstrip('/')}/internal/interviews/{session_id}"
        self.headers = {"Authorization": f"Bearer {token}"}

    async def current(self) -> InternalInterviewView:
        return await self._call("GET", "", None, InternalInterviewView)

    async def turn(self, client_turn_id: str, text: str, language: Language) -> TurnResponse:
        body = TurnRequest(client_turn_id=client_turn_id, text=text[:2000], language=language)
        return await self._call("POST", "/turns", body, TurnResponse)

    async def _call[T: BaseModel](
        self, method: str, path: str, body: BaseModel | None, reply: type[T]
    ) -> T:
        try:
            async with self.http.request(
                method,
                self.url + path,
                json=body.model_dump(mode="json") if body else None,
                headers=self.headers,
                timeout=self.TIMEOUT,
            ) as response:
                data = await response.read()
                if 400 <= response.status < 500:
                    raise ApiRefused(ErrorResponse.model_validate_json(data).error.code)
                if response.status != 200:
                    raise ApiDown
                return reply.model_validate_json(data)
        except (aiohttp.ClientError, TimeoutError, ValidationError):
            raise ApiDown from None
