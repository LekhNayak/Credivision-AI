"""Adapter interfaces (SDD 4.3). Every external dependency sits behind one of these."""

from datetime import date
from typing import Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.core.enums import (
    CheckStatus,
    DocumentType,
    FaceResult,
    Intent,
    Language,
    LivenessOutcome,
    PersonRole,
    ProviderOutcome,
    Speaker,
)


class Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- LLM -------------------------------------------------------------------------------------


class PriorTurn(Frozen):
    speaker: Speaker
    text: str


class ExtractionContext(Frozen):
    """All an LLM may see (INT-15): no contact details, PAN or images (SEC-09)."""

    language: Language
    current_field: str | None
    last_turns: list[PriorTurn] = Field(max_length=2)
    confirmed_values: dict[str, str | int]


class ExtractionCandidate(Frozen):
    field_key: str
    raw_value: str
    normalized_value: str | int | None
    evidence_quote: str
    confidence: float = Field(ge=0, le=1)


class ExtractionResult(Frozen):
    intent: Intent
    candidates: list[ExtractionCandidate] = []


class LLMError(Exception):
    """The provider failed, timed out or returned output that breaks the contract."""


class LLMProvider(Protocol):
    def extract(self, turn: str, context: ExtractionContext) -> ExtractionResult: ...


# --- Storage ---------------------------------------------------------------------------------


class StorageProvider(Protocol):
    def put(self, key: str, data: bytes, mime: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def signed_url(self, key: str, mime: str, ttl_seconds: int = 300) -> str: ...
    def delete(self, key: str) -> None: ...


# --- Vision and documents --------------------------------------------------------------------

QualityIssue = Literal["NO_FACE", "MULTIPLE_FACES", "POOR_LIGHT", "BLURRED"]


class FaceMatchResult(Frozen):
    result: FaceResult
    score: float
    model_version: str
    calibrated: bool = False
    quality_issue: QualityIssue | None = None


class LivenessResult(Frozen):
    result: LivenessOutcome
    score: float
    model_version: str
    calibrated: bool = False
    quality_issue: QualityIssue | None = None


class DocumentResult(Frozen):
    readable: bool
    # name, dob, pan for a PAN card; name, institution, course, fee_paise for an admission letter
    fields: dict[str, str | int] = {}
    reader_version: str


class FaceProvider(Protocol):
    def match(self, a: bytes, b: bytes) -> FaceMatchResult: ...


class LivenessProvider(Protocol):
    def score(self, frames: list[bytes]) -> LivenessResult: ...


class DocumentReader(Protocol):
    def read(self, file: bytes, type: DocumentType, mime: str) -> DocumentResult: ...


# --- Identity, bureau and income (mock only in v1) -------------------------------------------


class ProviderRef(Frozen):
    """Who to look up. The scenario ID makes the mocks repeatable (MOC-02)."""

    scenario_id: str
    role: PersonRole
    pan: str
    full_name: str
    dob: date | None = None


class ProviderResult(Frozen):
    outcome: ProviderOutcome
    simulated: bool = True


class PanResult(ProviderResult):
    name_match: bool | None = None
    dob_match: bool | None = None


class DigiLockerResult(ProviderResult):
    name_match: bool | None = None
    document_ref: str | None = None


class BureauResult(ProviderResult):
    score: int | None = None
    obligations_monthly_paise: int | None = None


class AccountAggregatorResult(ProviderResult):
    income_monthly_paise: int | None = None


class ProviderTimeout(Exception):
    pass


class ProviderError(Exception):
    pass


class PanProvider(Protocol):
    def fetch(self, ref: ProviderRef) -> PanResult: ...


class DigiLockerProvider(Protocol):
    def fetch(self, ref: ProviderRef) -> DigiLockerResult: ...


class BureauProvider(Protocol):
    def fetch(self, ref: ProviderRef) -> BureauResult: ...


class AccountAggregatorProvider(Protocol):
    def fetch(self, ref: ProviderRef) -> AccountAggregatorResult: ...


class IpCountryProvider(Protocol):
    def country(self, ip: str) -> str | None:
        """ISO country code, or None when unknown (for example, a private address)."""
        ...


# --- Ledger ----------------------------------------------------------------------------------


class LedgerRecord(BaseModel):
    """What goes on-chain (SDD 12.4). Nothing else ever may."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    eventId: str
    appRef: str = Field(pattern=r"^[0-9a-f]{64}$")
    seq: int = Field(ge=1)
    eventType: str
    eventHash: str = Field(pattern=r"^[0-9a-f]{64}$")
    prevHash: str = Field(pattern=r"^[0-9a-f]{64}$")
    occurredAt: str
    schemaVersion: Literal[1] = 1


class LedgerUnavailable(Exception):
    pass


class LedgerConflict(Exception):
    """The same event ID is already anchored with different content."""


class LedgerClient(Protocol):
    def anchor(self, event: LedgerRecord) -> str:
        """Store the record and return its transaction ID."""
        ...

    def get(self, event_id: str) -> LedgerRecord | None: ...


# --- Verification -> decision ----------------------------------------------------------------


class CheckResults(Frozen):
    """The only check data the decision engine sees. Face and liveness are left out (DEC-04)."""

    as_of: date
    pan: CheckStatus  # worst result across both people, including DigiLocker
    documents: CheckStatus
    bureau: CheckStatus  # OK, NOT_FOUND (no history) or UNAVAILABLE
    bureau_score: int | None = None
    bureau_obligations_monthly_paise: int | None = None
    income: CheckStatus  # OK or UNAVAILABLE
    verified_income_monthly_paise: int | None = None


JsonDict = dict[str, Any]
