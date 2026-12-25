"""The auditor's pass or return (AUD-01 to AUD-04)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import Staff
from app.core.enums import Flag, KycStatus, ReviewType, State
from app.core.errors import conflict, forbidden, invalid_transition, validation
from app.core.models import Application, KycSession, Review
from app.core.schemas import AuditReviewRequest
from app.core.states import Event
from app.core.transitions import transition
from app.kyc.cases import drop_claim, locked
from app.offers.service import issue_offer


def _require_another_person(db: Session, application: Application, staff: Staff) -> None:
    """AUD-01: the role is not enough, because one user's role can change."""
    officers = db.scalars(
        select(KycSession.officer_id).where(
            KycSession.application_id == application.id, KycSession.status == KycStatus.PASSED
        )
    ).all()
    reviewers = db.scalars(
        select(Review.reviewer_id).where(
            Review.application_id == application.id,
            Review.type.in_([ReviewType.CREDIT, ReviewType.KYC]),
        )
    ).all()
    if staff.user.id in {*officers, *reviewers}:
        raise forbidden(
            "You worked on this case, so another auditor must review it.", "SAME_PERSON"
        )


def review(
    db: Session, application_id: uuid.UUID, body: AuditReviewRequest, staff: Staff
) -> Application:
    application = locked(db, application_id)
    passing = body.outcome == "PASS"
    event = Event.AUDIT_PASSED if passing else Event.AUDIT_RETURNED
    if application.state != State.AUDIT_QUEUED:
        raise invalid_transition(application.state.value, event.value)
    _require_another_person(db, application, staff)
    if passing:
        session = db.scalars(
            select(KycSession)
            .where(
                KycSession.application_id == application.id,
                KycSession.status == KycStatus.PASSED,
            )
            .order_by(KycSession.created_at.desc())
            .limit(1)
        ).one_or_none()
        if session is None or session.egress_id is None:
            raise conflict(
                "RECORDING_MISSING", "This call has no recording. Return the case for a new call."
            )
        if session.recording_sha256 is None:
            raise conflict("RECORDING_PENDING", "The recording is not stored yet. Try again soon.")
    elif not body.notes:
        raise validation("Add notes to explain the return.", field="notes")
    codes = [code.value for code in body.reason_codes]
    row = Review(
        application_id=application.id,
        type=ReviewType.AUDIT,
        reviewer_id=staff.user.id,
        outcome=body.outcome,
        reason_codes=codes,
        notes=body.notes,
    )
    db.add(row)
    db.flush()
    if not passing:
        application.set_flag(Flag.KYC_RETURNED)
        drop_claim(db, application, staff)
    transition(
        db,
        application,
        event,
        staff.actor,
        {"review_id": str(row.id), "outcome": body.outcome, "reason_codes": codes},
    )
    if passing:
        issue_offer(db, application, staff.actor)
    return application
