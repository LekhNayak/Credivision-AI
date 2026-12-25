"""Claims, the case page, reveals, retries and file links (OFF-02, OFF-06, OFF-07, SEC-05)."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import Staff
from app.core.clock import now
from app.core.enums import (
    AuditEventType,
    DocumentStatus,
    Language,
    PersonRole,
    StaffRole,
    State,
)
from app.core.errors import conflict, invalid_transition, not_found
from app.core.models import (
    Application,
    AuditEvent,
    Check,
    DecisionRow,
    DeviceCheck,
    Document,
    InterviewSession,
    KycSession,
    LedgerOutbox,
    Person,
    Review,
    StaffUser,
    TranscriptTurn,
)
from app.core.pipeline import check_and_decide
from app.core.schemas import (
    CaseDocument,
    CaseView,
    CheckView,
    DecisionView,
    DeviceCheckRecord,
    PersonView,
    RevealRequest,
    RevealView,
    ReviewView,
    SignedUrl,
    Terms,
    TimelineEvent,
    TurnView,
)
from app.decision.explain import explain
from app.entry.service import contact_view, person_of
from app.providers.registry import Providers
from app.verification.fields import list_fields

CLAIM_IDLE = timedelta(minutes=15)
CLAIM_TOUCH = timedelta(minutes=1)
LINK_TTL = timedelta(minutes=5)


def application_of(db: Session, application_id: uuid.UUID) -> Application:
    application = db.get(Application, application_id)
    if application is None:
        raise not_found()
    return application


def locked(db: Session, application_id: uuid.UUID) -> Application:
    """Staff actions on one case take turns."""
    application = application_of(db, application_id)
    db.flush()
    db.refresh(application, with_for_update=True)
    return application


def holder(application: Application) -> uuid.UUID | None:
    """Who holds the case now. A claim lapses after 15 minutes without activity."""
    if application.claimed_at is None or application.claimed_at <= now() - CLAIM_IDLE:
        return None
    return application.claimed_by


def touch(db: Session, application_id: uuid.UUID, staff: Staff) -> None:
    """Activity keeps a live claim. One statement, so reading a page can't cause a
    version conflict."""
    moment = now()
    db.execute(
        update(Application)
        .where(
            Application.id == application_id,
            Application.claimed_by == staff.user.id,
            Application.claimed_at > moment - CLAIM_IDLE,
            Application.claimed_at <= moment - CLAIM_TOUCH,
        )
        .values(claimed_at=moment)
    )


def require_claim(db: Session, application_id: uuid.UUID, staff: Staff) -> Application:
    application = locked(db, application_id)
    if holder(application) != staff.user.id:
        raise conflict("CLAIM_REQUIRED", "Claim this case first.")
    touch(db, application.id, staff)
    return application


def claim(db: Session, application_id: uuid.UUID, staff: Staff) -> Application:
    application = locked(db, application_id)
    current = holder(application)
    if current == staff.user.id:
        touch(db, application.id, staff)
        return application
    if current is not None:
        raise conflict("CASE_CLAIMED", "Another officer has this case.")
    application.claimed_by, application.claimed_at = staff.user.id, now()
    append_event(db, application.id, AuditEventType.CASE_CLAIMED, staff.actor)
    return application


def release(db: Session, application_id: uuid.UUID, staff: Staff) -> Application:
    application = require_claim(db, application_id, staff)
    drop_claim(db, application, staff)
    return application


def drop_claim(db: Session, application: Application, staff: Staff) -> None:
    if application.claimed_by is not None:
        application.claimed_by = application.claimed_at = None
        append_event(db, application.id, AuditEventType.CASE_RELEASED, staff.actor)


def retry(
    db: Session, application_id: uuid.UUID, staff: Staff, providers: Providers
) -> Application:
    application = require_claim(db, application_id, staff)
    if application.state != State.CREDIT_REVIEW:
        raise invalid_transition(application.state.value, "RETRY_CHECKS")
    check_and_decide(db, application, providers)
    return application


def reveal(db: Session, application_id: uuid.UUID, body: RevealRequest, staff: Staff) -> RevealView:
    application = require_claim(db, application_id, staff)
    person = person_of(db, application, body.person_role)
    value = (
        {
            "PHONE": person.phone_enc,
            "EMAIL": person.email_enc,
            "PAN": person.pan_enc,
        }[body.field]
        if person
        else None
    )
    if value is None:
        raise not_found()
    append_event(
        db,
        application.id,
        AuditEventType.SENSITIVE_REVEALED,
        staff.actor,
        {"field": body.field, "role": body.person_role.value, "reason": body.reason.value},
    )
    return RevealView(value=value)


# --- The case page ---------------------------------------------------------------------------


def document_view(row: Document, role: PersonRole) -> CaseDocument:
    return CaseDocument(
        id=row.id,
        type=row.type,
        status=row.status,
        reject_code=row.reject_code,
        created_at=row.created_at,
        person_role=role,
        sha256=row.sha256,
        # pan_enc is ciphertext and stays in the database (SEC-03).
        extracted={k: v for k, v in row.extracted_json.items() if k != "pan_enc"},
    )


def check_view(row: Check) -> CheckView:
    result: dict[str, Any] = row.result_json
    return CheckView(
        id=row.id,
        type=row.type,
        subject_role=row.subject_role,
        provider=row.provider,
        status=row.status,
        result=result,
        simulated=bool(result.get("simulated")),
        calibrated=result.get("calibrated"),
        created_at=row.created_at,
    )


def _newest_checks(db: Session, application_id: uuid.UUID) -> list[CheckView]:
    rows = db.scalars(
        select(Check).where(Check.application_id == application_id).order_by(Check.created_at)
    )
    newest = {(row.type, row.subject_role): row for row in rows}
    return [check_view(row) for row in newest.values()]


def _decisions(db: Session, application_id: uuid.UUID) -> list[DecisionView]:
    rows = db.scalars(
        select(DecisionRow)
        .where(DecisionRow.application_id == application_id)
        .order_by(DecisionRow.created_at)
    )
    return [
        DecisionView(
            id=row.id,
            policy_version=row.policy_version,
            outcome=row.outcome,
            reasons=explain(row.reason_codes, Language.EN),
            terms=Terms(**row.terms_json) if row.terms_json else None,
            created_at=row.created_at,
        )
        for row in rows
    ]


def _reviews(db: Session, application_id: uuid.UUID) -> list[ReviewView]:
    rows = db.execute(
        select(Review, StaffUser.display_name)
        .join(StaffUser, StaffUser.id == Review.reviewer_id)
        .where(Review.application_id == application_id)
        .order_by(Review.created_at)
    )
    return [
        ReviewView(
            id=row.id,
            type=row.type,
            reviewer_name=name,
            outcome=row.outcome,
            reason_codes=row.reason_codes,
            checklist=row.checklist_json,
            notes=row.notes,
            created_at=row.created_at,
        )
        for row, name in rows
    ]


def _timeline(db: Session, application_id: uuid.UUID) -> list[TimelineEvent]:
    rows = db.execute(
        select(AuditEvent, LedgerOutbox.status)
        .outerjoin(LedgerOutbox, LedgerOutbox.event_id == AuditEvent.id)
        .where(AuditEvent.application_id == application_id)
        .order_by(AuditEvent.seq)
    )
    return [
        TimelineEvent(
            seq=row.seq,
            event_type=row.event_type,
            actor_type=row.actor_type,
            payload=row.payload_json,
            occurred_at=row.occurred_at,
            ledger_status=status,
        )
        for row, status in rows
    ]


def claimant(db: Session, application: Application) -> str | None:
    who = holder(application)
    return db.get_one(StaffUser, who).display_name if who else None


def case_view(
    db: Session, application_id: uuid.UUID, staff: Staff, providers: Providers
) -> CaseView:
    from app.kyc.sessions import session_view  # sessions builds on this module

    if staff.user.role == StaffRole.OFFICER:
        touch(db, application_id, staff)
    db.flush()
    application = application_of(db, application_id)
    db.refresh(application)
    people = db.scalars(
        select(Person).where(Person.application_id == application.id).order_by(Person.role)
    ).all()
    roles = {person.id: person.role for person in people}
    documents = db.scalars(
        select(Document)
        .where(Document.application_id == application.id)
        .order_by(Document.created_at)
    )
    turns = db.scalars(
        select(TranscriptTurn)
        .join(InterviewSession, InterviewSession.id == TranscriptTurn.session_id)
        .where(InterviewSession.application_id == application.id)
        .order_by(InterviewSession.started_at, TranscriptTurn.seq)
    )
    device_checks = db.scalars(
        select(DeviceCheck)
        .where(DeviceCheck.application_id == application.id)
        .order_by(DeviceCheck.created_at)
    )
    sessions = db.scalars(
        select(KycSession)
        .where(KycSession.application_id == application.id)
        .order_by(KycSession.created_at)
    ).all()
    return CaseView(
        id=application.id,
        public_ref=application.public_ref,
        product_code=application.product_code,
        state=application.state,
        language=application.language,
        flags=application.flags,
        claimed_by=claimant(db, application),
        claimed_by_me=holder(application) == staff.user.id,
        people=[
            PersonView(role=p.role, full_name=p.full_name, contact=contact_view(p)) for p in people
        ],
        fields=list_fields(db, application).items,
        transcript=[TurnView.model_validate(turn) for turn in turns],
        documents=[document_view(row, roles[row.person_id]) for row in documents],
        checks=_newest_checks(db, application.id),
        decisions=_decisions(db, application.id),
        reviews=_reviews(db, application.id),
        device_checks=[
            DeviceCheckRecord.model_validate(row, from_attributes=True) for row in device_checks
        ],
        kyc_sessions=[session_view(db, row, providers) for row in sessions],
        timeline=_timeline(db, application.id),
    )


# --- Signed links ----------------------------------------------------------------------------


def signed(providers: Providers, key: str, mime: str) -> SignedUrl:
    seconds = int(LINK_TTL.total_seconds())
    return SignedUrl(
        url=providers.storage.signed_url(key, mime, seconds), expires_at=now() + LINK_TTL
    )


def document_url(db: Session, document_id: uuid.UUID, providers: Providers) -> SignedUrl:
    row = db.get(Document, document_id)
    if row is None or row.storage_key is None or row.status != DocumentStatus.ACCEPTED:
        raise not_found()
    return signed(providers, row.storage_key, row.mime)
