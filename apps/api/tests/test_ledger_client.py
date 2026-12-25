"""The HTTP ledger client against a real local HTTP server that plays the ledger service."""

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.core.config import get_settings
from app.core.interfaces import LedgerConflict, LedgerRecord, LedgerUnavailable
from app.ledger.client import HttpLedger
from app.providers.registry import _ledger

TOKEN = "service-token-that-is-long-enough-0123456789"
RECORD = LedgerRecord(
    eventId=str(uuid.uuid4()),
    appRef="a" * 64,
    seq=1,
    eventType="CONSENT_GRANTED",
    eventHash="b" * 64,
    prevHash="0" * 64,
    occurredAt="2026-01-01T00:00:00.000Z",
)


class Service(HTTPServer):
    def __init__(self) -> None:
        self.reply: tuple[int, object] = (200, {})
        self.seen: list[tuple[str, str, str | None, bytes]] = []
        super().__init__(("127.0.0.1", 0), Handler)


class Handler(BaseHTTPRequestHandler):
    server: Service

    def _answer(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        self.server.seen.append((self.command, self.path, self.headers.get("Authorization"), body))
        status, reply = self.server.reply
        payload = reply if isinstance(reply, bytes) else json.dumps(reply).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    do_GET = do_POST = _answer

    def log_message(self, *args: object) -> None:
        pass


@pytest.fixture
def service():
    server = Service()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def ledger(service) -> HttpLedger:
    return HttpLedger(f"http://127.0.0.1:{service.server_port}", TOKEN)


def test_LED_01_anchor_sends_the_exact_record_with_the_service_token(service, ledger):
    service.reply = (201, {"txId": "tx-1", "existing": False})
    assert ledger.anchor(RECORD) == "tx-1"
    method, path, authorization, body = service.seen[0]
    assert (method, path, authorization) == ("POST", "/anchors", f"Bearer {TOKEN}")
    assert json.loads(body) == RECORD.model_dump()


def test_section_12_5_an_existing_anchor_returns_the_first_transaction(service, ledger):
    service.reply = (201, {"txId": "tx-first", "existing": True})
    assert ledger.anchor(RECORD) == "tx-first"


def test_section_12_6_get_returns_the_record_or_none(service, ledger):
    service.reply = (200, RECORD.model_dump())
    assert ledger.get(RECORD.eventId) == RECORD
    assert service.seen[0][:3] == ("GET", f"/anchors/{RECORD.eventId}", f"Bearer {TOKEN}")
    service.reply = (404, {"error": {"code": "NOT_FOUND", "message": ""}})
    assert ledger.get(RECORD.eventId) is None


def test_section_12_5_different_content_is_a_conflict(service, ledger):
    service.reply = (409, {"error": {"code": "ANCHOR_CONFLICT", "message": ""}})
    with pytest.raises(LedgerConflict):
        ledger.anchor(RECORD)


@pytest.mark.parametrize("status", [401, 500, 502, 503])
def test_LED_04_a_service_problem_is_unavailable_for_both_calls(service, ledger, status):
    service.reply = (status, {"error": {"code": "X", "message": ""}})
    for call in (lambda: ledger.anchor(RECORD), lambda: ledger.get(RECORD.eventId)):
        with pytest.raises(LedgerUnavailable):
            call()


@pytest.mark.parametrize("body", [b"", b"not json", b"{}", b'{"txId": 5, "existing": false}'])
def test_LED_04_an_unreadable_answer_is_never_a_success(service, ledger, body):
    service.reply = (201, body)
    with pytest.raises(LedgerUnavailable):
        ledger.anchor(RECORD)
    service.reply = (200, body)
    with pytest.raises(LedgerUnavailable):
        ledger.get(RECORD.eventId)


def test_section_12_4_a_refused_record_is_an_error_but_not_an_outage(service, ledger):
    service.reply = (400, {"error": {"code": "VALIDATION_ERROR", "message": ""}})
    with pytest.raises(ValueError, match="refused"):
        ledger.anchor(RECORD)


def test_LED_04_no_service_and_a_silent_service_are_unavailable(service):
    url = f"http://127.0.0.1:{service.server_port}"
    service.shutdown()  # still listening, but nobody answers
    slow = HttpLedger(url, TOKEN)
    slow.http.timeout = 0.2
    with pytest.raises(LedgerUnavailable):
        slow.anchor(RECORD)
    service.server_close()
    with pytest.raises(LedgerUnavailable):
        HttpLedger(url, TOKEN).get(RECORD.eventId)


def test_LED_01_fabric_needs_the_url_and_the_token_at_start_up():
    ready = get_settings().model_copy(
        update={
            "ledger_backend": "fabric",
            "ledger_service_url": "http://127.0.0.1:8200",
            "ledger_service_token": get_settings().ledger_hmac_key,
        }
    )
    assert isinstance(_ledger(ready), HttpLedger)
    for missing in ("ledger_service_url", "ledger_service_token"):
        with pytest.raises(ValueError, match=missing.upper()):
            _ledger(ready.model_copy(update={missing: None}))
