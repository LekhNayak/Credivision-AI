"""Deterministic fakes (SDD 4.3). They need no keys, camera or network."""

import ipaddress

import redis

from app.core.enums import DocumentType, FaceResult, Intent, LivenessOutcome
from app.core.interfaces import (
    DocumentResult,
    ExtractionCandidate,
    ExtractionContext,
    ExtractionResult,
    FaceMatchResult,
    LedgerConflict,
    LedgerRecord,
    LivenessResult,
)
from app.core.redis import prefixed
from app.interview import phrases
from app.interview.normalise import normalise


class FakeLLM:
    """Not AI. Returns scripted results, or reads the turn with fixed words and Python rules.

    That is enough for a demo interview without a key. It says nothing about how well a real
    model extracts answers.
    """

    def __init__(self, script: dict[str, ExtractionResult | Exception] | None = None) -> None:
        self.script = script or {}
        self.calls: list[tuple[str, ExtractionContext]] = []

    def extract(self, turn: str, context: ExtractionContext) -> ExtractionResult:
        self.calls.append((turn, context))
        if turn in self.script:
            result = self.script[turn]
            if isinstance(result, Exception):
                raise result
            return result
        intent = phrases.intent(turn)
        if intent not in (None, Intent.CORRECTION):
            return ExtractionResult(intent=intent)
        field = context.current_field
        if intent == Intent.CORRECTION or field is None:
            field = phrases.mentioned_field(turn) or field
        value = normalise(field, turn) if field else None
        if field is None or (value is None and intent is None):
            return ExtractionResult(intent=Intent.UNCLEAR)
        quote = value if isinstance(value, str) and value in turn else turn
        return ExtractionResult(
            intent=intent or Intent.ANSWER,
            candidates=[
                ExtractionCandidate(
                    field_key=field,
                    raw_value=quote,
                    normalized_value=value,
                    evidence_quote=quote,
                    confidence=0.95,
                )
            ],
        )


class FakeFace:
    def __init__(self, result: FaceMatchResult | None = None) -> None:
        self.result = result or FaceMatchResult(
            result=FaceResult.MATCH, score=0.82, model_version="fake-face-1"
        )

    def match(self, a: bytes, b: bytes) -> FaceMatchResult:
        return self.result


class FakeLiveness:
    def __init__(self, result: LivenessResult | None = None) -> None:
        self.result = result or LivenessResult(
            result=LivenessOutcome.LIKELY_LIVE, score=0.91, model_version="fake-liveness-1"
        )

    def score(self, frames: list[bytes]) -> LivenessResult:
        return self.result


class FakeDocumentReader:
    """Looks results up by document type. Tests replace the table."""

    def __init__(self, results: dict[DocumentType, DocumentResult] | None = None) -> None:
        self.results = results or {}

    def read(self, file: bytes, type: DocumentType, mime: str) -> DocumentResult:
        return self.results.get(type, DocumentResult(readable=True, reader_version="fake-reader-1"))


class FakeIpCountry:
    """v1 is local only, so real lookup has no provider. Documentation ranges act as examples."""

    ranges = (("203.0.113.0/24", "US"), ("198.51.100.0/24", "IN"))

    def country(self, ip: str) -> str | None:
        try:
            address = ipaddress.ip_address(ip)
        except ValueError:
            return None
        for network, code in self.ranges:
            if address in ipaddress.ip_network(network):
                return code
        return None


class FakeLedger:
    """In-memory ledger. It uses Redis so the API and the worker see the same records."""

    def __init__(self, client: redis.Redis) -> None:
        self.client = client

    def anchor(self, event: LedgerRecord) -> str:
        key, body = prefixed("fake-ledger"), event.model_dump_json()
        if not self.client.hsetnx(key, event.eventId, body):
            stored = self.get(event.eventId)
            if stored != event:
                raise LedgerConflict(event.eventId)
        return f"fake-{event.eventId}"

    def get(self, event_id: str) -> LedgerRecord | None:
        body = self.client.hget(prefixed("fake-ledger"), event_id)
        return LedgerRecord.model_validate_json(str(body)) if body else None
