"""The internal API client, against a server on this machine (SEC-08, INT-13)."""

import asyncio
import json

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

from agent.api import ApiDown, ApiRefused, InterviewApi
from agent.contract import Language

SESSION = "0b6cbf1e-3f0f-4c0c-9a53-3f6b5b9a2f11"
VIEW = {
    "id": SESSION,
    "status": "ACTIVE",
    "language": "mr-IN",
    "reply_key": "ask.applicant_name",
    "reply_text": "नाव?",
    "recording": True,
}
REPLY = {
    "reply_key": "ask.applicant_dob",
    "reply_text": "जन्मतारीख?",
    "reply_language": "mr-IN",
    "accepted_fields": ["applicant_name"],
    "needs_clarification": [],
    "progress": {"completed": 1, "total": 13},
    "done": False,
    "handoff": False,
}


def call(handler, action):
    async def main():
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", handler)
        async with TestServer(app) as server, aiohttp.ClientSession() as http:
            return await action(InterviewApi(http, str(server.make_url("")), "token", SESSION))

    return asyncio.run(main())


def test_SEC_08_calls_carry_the_service_token_and_the_contract_body():
    seen = []

    async def handler(request: web.Request) -> web.Response:
        body = await request.json() if request.method == "POST" else None
        seen.append((request.method, request.path, request.headers["Authorization"], body))
        return web.json_response(REPLY if body else VIEW)

    async def action(api: InterviewApi):
        return await api.current(), await api.turn("v-1", "आशा राव", Language.mr_IN)

    view, reply = call(handler, action)
    assert (view.language, reply.reply_text) == (Language.mr_IN, "जन्मतारीख?")
    assert seen == [
        ("GET", f"/internal/interviews/{SESSION}", "Bearer token", None),
        (
            "POST",
            f"/internal/interviews/{SESSION}/turns",
            "Bearer token",
            {"client_turn_id": "v-1", "text": "आशा राव", "language": "mr-IN"},
        ),
    ]


def test_section_15_1_a_refusal_keeps_its_code():
    async def handler(request: web.Request) -> web.Response:
        error = {"code": "INTERVIEW_ENDED", "message": "", "request_id": "", "details": {}}
        return web.json_response({"error": error}, status=409)

    with pytest.raises(ApiRefused) as error:
        call(handler, lambda api: api.current())
    assert error.value.code == "INTERVIEW_ENDED"


@pytest.mark.parametrize("body", [b"oops", json.dumps({"id": 1}).encode()])
@pytest.mark.parametrize("status", [200, 500])
def test_VOI_08_a_broken_reply_means_the_api_is_down(body, status):
    async def handler(request: web.Request) -> web.Response:
        return web.Response(body=body, status=status)

    with pytest.raises(ApiDown):
        call(handler, lambda api: api.current())


def test_VOI_08_no_server_means_the_api_is_down():
    async def main():
        async with aiohttp.ClientSession() as http:
            await InterviewApi(http, "http://127.0.0.1:9", "token", SESSION).current()

    with pytest.raises(ApiDown):
        asyncio.run(main())


def test_INT_14_the_client_waits_longer_than_the_engine_needs():
    # The engine may take two attempts of 8 s before it answers.
    assert 17 < InterviewApi.TIMEOUT.total <= 25
