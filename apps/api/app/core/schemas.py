"""Request and response bodies for every public endpoint. Frozen after Wave 0 (SDD 17.4).

contracts/openapi.yaml is exported from these models, and a test fails if they drift apart.
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.core import enums as e
from app.core.reasons import AuditReason, ChecklistItem, CreditReason, KycReason


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class View(BaseModel):
    model_config = ConfigDict(from_attributes=True)


Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


class ErrorBody(View):
    code: str
    message: str
    request_id: str
    details: dict[str, Any]


class ErrorResponse(View):
    error: ErrorBody


class Ok(View):
    ok: Literal[True] = True


class ReasonView(View):
    """A reason code with its plain-language text in the reader's language (DEC-05)."""

    code: str
    message: str


class GrievanceContact(View):
    name: str
    email: str
    phone: str


# --- Entry and access ------------------------------------------------------------------------


class LinkExchangeRequest(Body):
    token: Annotated[str, StringConstraints(min_length=20, max_length=200)]


class SessionInfo(View):
    role: e.PersonRole
    next_path: str


class NextStep(StrEnum):
    CONSENT = "CONSENT"
    INTERVIEW = "INTERVIEW"
    CONFIRM = "CONFIRM"
    DOCUMENTS = "DOCUMENTS"
    INVITE_COAPPLICANT = "INVITE_COAPPLICANT"
    COAPPLICANT_TASKS = "COAPPLICANT_TASKS"
    WAIT_COAPPLICANT = "WAIT_COAPPLICANT"
    WAIT_CHECKS = "WAIT_CHECKS"
    WAIT_REVIEW = "WAIT_REVIEW"
    KYC = "KYC"
    WAIT_AUDIT = "WAIT_AUDIT"
    OFFER = "OFFER"
    LOAN = "LOAN"
    CLOSED = "CLOSED"


class ContactView(View):
    phone_masked: str
    email_masked: str
    pan_masked: str


class InterviewBrief(View):
    id: UUID
    mode: e.InterviewMode
    status: e.InterviewStatus


class CoapplicantProgress(View):
    """What the applicant may know about the co-applicant: progress only, never data."""

    invited: bool
    consented: bool
    completed: bool


class CoapplicantTasks(View):
    """What the co-applicant still has to do."""

    contact: bool
    pan_document: bool
    income_link: bool


class KycReadiness(View):
    can_join: bool
    blocked_reason: Literal["WAITING_FOR_OFFICER", "LOCATION_REVIEW", "LOCATION_NEEDED"] | None


class ApplicationView(View):
    public_ref: str
    product_code: e.ProductCode
    language: e.Language
    role: e.PersonRole
    state: e.State
    next_step: NextStep
    officer_handling: bool
    demo_location_override: bool
    contact: ContactView | None
    interview: InterviewBrief | None
    coapplicant: CoapplicantProgress | None
    coapplicant_tasks: CoapplicantTasks | None
    kyc: KycReadiness | None
    decline_reasons: list[ReasonView]
    grievance: GrievanceContact


class LanguageRequest(Body):
    language: e.Language


class ConsentItem(Body):
    purpose: e.Purpose
    granted: bool


class ConsentRequest(Body):
    text_version: str
    language: e.Language
    items: Annotated[list[ConsentItem], Field(min_length=1, max_length=7)]


class ConsentView(View):
    id: UUID
    purpose: e.Purpose
    granted: bool
    text_version: str
    language: e.Language
    created_at: datetime
    withdrawn_at: datetime | None


class ConsentList(View):
    text_version: str
    purposes: list[e.Purpose]
    required: list[e.Purpose]
    items: list[ConsentView]


class DeviceCheckRequest(Body):
    session_type: e.SessionType
    lat: Annotated[float, Field(ge=-90, le=90)] | None = None
    lng: Annotated[float, Field(ge=-180, le=180)] | None = None
    accuracy_m: Annotated[float, Field(ge=0)] | None = None


class DeviceCheckView(View):
    result: e.DeviceCheckResult
    demo_override: bool


class ContactRequest(Body):
    phone: Annotated[str, StringConstraints(pattern=r"^[6-9]\d{9}$")]
    email: Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=200)]
    # Real PANs never have Z as the fourth letter, so a real one can't be entered (SC-08).
    pan: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}Z[A-Z]\d{4}[A-Z]$")]


class LinkIssued(View):
    """Shown once. Only the token hash is stored (ENT-01)."""

    url: str
    expires_at: datetime


# --- Interview -------------------------------------------------------------------------------


class InterviewRequest(Body):
    mode: e.InterviewMode


class LiveKitJoin(View):
    """`simulated` means no LiveKit server is configured. The screen says so."""

    url: str
    token: str
    room_name: str
    simulated: bool


class Progress(View):
    completed: int
    total: int


class TurnView(View):
    id: UUID
    seq: int
    speaker: e.Speaker
    text: str
    language: e.Language
    started_at: datetime


class InterviewView(View):
    id: UUID
    mode: e.InterviewMode
    status: e.InterviewStatus
    language: e.Language
    current_field: str | None
    reply_key: str
    reply_text: str
    progress: Progress
    turns: list[TurnView]
    livekit: LiveKitJoin | None
    recording: bool


class TurnRequest(Body):
    client_turn_id: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    language: e.Language


class TurnResponse(View):
    """SDD 7.2."""

    reply_key: str
    reply_text: str
    reply_language: e.Language
    accepted_fields: list[str]
    needs_clarification: list[str]
    progress: Progress
    done: bool
    handoff: bool


class InternalInterviewView(View):
    """What the voice worker needs to greet, resume or repeat (VOI-06, VOI-07)."""

    id: UUID
    status: e.InterviewStatus
    language: e.Language
    reply_key: str
    reply_text: str
    recording: bool


# --- Confirmation and documents --------------------------------------------------------------


class FieldView(View):
    key: str
    type: Literal["string", "date", "integer", "enum"]
    critical: bool
    status: e.FieldStatus
    value: str | int | None
    source: e.FieldSource | None
    source_turn_id: UUID | None
    evidence_quote: str | None
    confidence: float | None
    version: int
    min: int | None
    max: int | None
    options: list[str] | None


class FieldList(View):
    items: list[FieldView]


class FieldPatch(Body):
    value: str | int
    version: Annotated[int, Field(ge=0, description="The version being replaced. 0 if missing.")]


class ConfirmRequest(Body):
    """Each critical field is confirmed by name and version (CNF-03)."""

    critical: Annotated[dict[str, int], Field(max_length=30)]
    confirm_non_critical: Literal[True]


class DocumentView(View):
    id: UUID
    type: e.DocumentType
    status: e.DocumentStatus
    reject_code: str | None
    created_at: datetime


class RequiredDocumentView(View):
    type: e.DocumentType
    accepted: bool


class DocumentList(View):
    required: list[RequiredDocumentView]
    items: list[DocumentView]


class IncomeLinkRequest(Body):
    approved: bool


# --- KYC (applicant side) --------------------------------------------------------------------


class KycJoinView(View):
    session_id: UUID
    livekit: LiveKitJoin
    recording: bool


# --- Offer -----------------------------------------------------------------------------------


class Terms(View):
    requested_amount_paise: int
    capacity_paise: int
    offer_amount_paise: int
    annual_rate_bps: int
    tenure_months: int
    emi_paise: int
    final_instalment_paise: int
    total_interest_paise: int
    total_payable_paise: int
    processing_fee_paise: int
    fee_tax_paise: int
    net_disbursed_paise: int
    apr_bps: int


class Instalment(View):
    number: int
    opening_paise: int
    instalment_paise: int
    principal_paise: int
    interest_paise: int
    closing_paise: int


class KeyFactStatement(View):
    """OFR-01."""

    proposal_no: str
    language: e.Language
    issued_at: datetime
    valid_until: datetime
    lender_name: str
    borrower_name: str
    coapplicant_name: str
    terms: Terms
    schedule: list[Instalment]
    cooling_off_days: int
    grievance: GrievanceContact
    simulated: Literal[True] = True


class LoanView(View):
    disbursed_at: datetime
    cooling_off_until: datetime
    exited_at: datetime | None
    exit_amount_paise: int | None
    exit_quote_paise: int | None
    simulated: Literal[True] = True


class OfferView(View):
    kfs: KeyFactStatement
    explanation: list[ReasonView]
    acknowledged_at: datetime | None
    accepted_at: datetime | None
    loan: LoanView | None


# --- Staff -----------------------------------------------------------------------------------


class LoginRequest(Body):
    email: Annotated[str, StringConstraints(max_length=200)]
    password: Annotated[str, StringConstraints(max_length=200)]


class StaffMe(View):
    id: UUID
    email: str
    display_name: str
    role: e.StaffRole


class CreateApplicationRequest(Body):
    product_code: e.ProductCode = e.ProductCode.EDUCATION
    language: e.Language = e.Language.EN
    scenario_id: str = "F1"


class ApplicationCreated(View):
    id: UUID
    public_ref: str
    link: LinkIssued


class ReplaceLinkRequest(Body):
    role: e.PersonRole


class ScenarioView(View):
    id: str
    label: str


class AdminApplication(View):
    id: UUID
    public_ref: str
    state: e.State
    language: e.Language
    scenario_id: str
    created_at: datetime


class AdminApplicationList(View):
    items: list[AdminApplication]
    scenarios: list[ScenarioView]


class QueueItem(View):
    id: UUID
    public_ref: str
    state: e.State
    language: e.Language
    applicant_name: str | None
    waiting_since: datetime
    flags: list[e.Flag]
    claimed_by: str | None
    claimed_by_me: bool


class QueueView(View):
    type: e.QueueType
    items: list[QueueItem]


class PersonView(View):
    role: e.PersonRole
    full_name: str | None
    contact: ContactView | None


class CaseDocument(DocumentView):
    person_role: e.PersonRole
    sha256: str
    extracted: dict[str, Any]


class CheckView(View):
    id: UUID
    type: e.CheckType
    subject_role: e.PersonRole
    provider: str
    status: e.CheckStatus
    result: dict[str, Any]
    simulated: bool
    calibrated: bool | None
    created_at: datetime


class DecisionView(View):
    id: UUID
    policy_version: str
    outcome: e.DecisionOutcome
    reasons: list[ReasonView]
    terms: Terms | None
    created_at: datetime


class ReviewView(View):
    id: UUID
    type: e.ReviewType
    reviewer_name: str
    outcome: str
    reason_codes: list[str]
    checklist: dict[str, bool]
    notes: str | None
    created_at: datetime


class DeviceCheckRecord(View):
    session_type: e.SessionType
    lat: float | None
    lng: float | None
    accuracy_m: float | None
    ip_country: str | None
    result: e.DeviceCheckResult
    created_at: datetime


class RecordingView(View):
    status: Literal["NOT_RECORDED", "IN_PROGRESS", "STORED"]
    sha256: str | None
    simulated: bool


class KycSessionView(View):
    id: UUID
    application_id: UUID
    status: e.KycStatus
    officer_id: UUID
    officer_name: str
    questions: list[str]
    phrase: str
    checklist_items: list[ChecklistItem]
    applicant_joined: bool
    location: DeviceCheckRecord | None
    customer_photo: CaseDocument | None
    pan_image: CaseDocument | None
    face_match: CheckView | None
    liveness: CheckView | None
    recording: RecordingView
    livekit: LiveKitJoin | None
    created_at: datetime
    ended_at: datetime | None


class TimelineEvent(View):
    seq: int
    event_type: e.AuditEventType
    actor_type: e.ActorType
    payload: dict[str, Any]
    occurred_at: datetime
    ledger_status: e.OutboxStatus | None


class CaseView(View):
    id: UUID
    public_ref: str
    product_code: e.ProductCode
    state: e.State
    language: e.Language
    flags: list[e.Flag]
    claimed_by: str | None
    claimed_by_me: bool
    people: list[PersonView]
    fields: list[FieldView]
    transcript: list[TurnView]
    documents: list[CaseDocument]
    checks: list[CheckView]
    decisions: list[DecisionView]
    reviews: list[ReviewView]
    device_checks: list[DeviceCheckRecord]
    kyc_sessions: list[KycSessionView]
    timeline: list[TimelineEvent]


class CreditReviewRequest(Body):
    outcome: Literal["APPROVE", "REJECT"]
    reason_codes: Annotated[list[CreditReason], Field(min_length=1)]
    notes: Notes | None = None


class RevealRequest(Body):
    person_role: e.PersonRole
    field: Literal["PHONE", "EMAIL", "PAN"]
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=300)]


class RevealView(View):
    value: str


class SignedUrl(View):
    url: str
    expires_at: datetime


class KycCompleteRequest(Body):
    """A pass needs every checklist item to be true (KYC-09)."""

    outcome: Literal["PASS", "FAIL", "DROPPED"]
    checklist: dict[ChecklistItem, bool] = {}
    reason_codes: Annotated[list[KycReason], Field(min_length=1)]
    notes: Notes | None = None


class AuditReviewRequest(Body):
    outcome: Literal["PASS", "RETURN"]
    reason_codes: Annotated[list[AuditReason], Field(min_length=1)]
    notes: Notes | None = None


class ChainEvent(View):
    seq: int
    event_type: e.AuditEventType
    occurred_at: datetime
    event_hash: str
    anchored: bool
    ledger_status: e.OutboxStatus | None
    tx_id: str | None


class ChainVerification(View):
    """LED-05."""

    status: e.ChainStatus
    first_bad_seq: int | None
    ledger_backend: Literal["fake", "fabric"]
    events: list[ChainEvent]


class LedgerRetryView(View):
    requeued: int


class HealthView(View):
    status: Literal["ok", "degraded"]
    checks: dict[str, bool]


class MetricsView(View):
    applications_by_state: dict[str, int]
    outbox_by_status: dict[str, int]
    interviews_by_mode: dict[str, int]
    decisions_by_outcome: dict[str, int]
    health: HealthView
