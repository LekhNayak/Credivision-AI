"""The officer's decision on a referred case (OFF-04, OFF-05)."""

import uuid

from sqlalchemy.orm import Session

from app.core.auth import Staff
from app.core.enums import DecisionOutcome, ReviewType, State
from app.core.errors import conflict, invalid_transition, validation
from app.core.models import Application, Review
from app.core.schemas import CreditReviewRequest
from app.core.states import Event
from app.core.transitions import transition
from app.decision.service import latest_decision
from app.kyc.cases import require_claim


def review(
    db: Session, application_id: uuid.UUID, body: CreditReviewRequest, staff: Staff
) -> Application:
    application = require_claim(db, application_id, staff)
    event = Event.CREDIT_APPROVED if body.outcome == "APPROVE" else Event.CREDIT_REJECTED
    if application.state != State.CREDIT_REVIEW:
        raise invalid_transition(application.state.value, event.value)
    decision = latest_decision(db, application.id)
    if body.outcome == "APPROVE":
        # The officer sends no amount: an approval takes the calculated terms or nothing.
        if decision and decision.outcome == DecisionOutcome.DECLINE:
            raise conflict("HARD_DECLINE", "A declined result can only be rejected.")
        if decision is None or decision.terms_json is None:
            raise conflict("NO_TERMS", "There are no calculated terms to approve.")
    overrides = decision is None or decision.outcome != DecisionOutcome.APPROVE
    if not body.notes and (body.outcome == "REJECT" or overrides):
        raise validation("Add notes to explain this decision.", field="notes")
    codes = [code.value for code in body.reason_codes]
    row = Review(
        application_id=application.id,
        type=ReviewType.CREDIT,
        reviewer_id=staff.user.id,
        outcome=body.outcome,
        reason_codes=codes,
        notes=body.notes,
    )
    db.add(row)
    db.flush()
    transition(
        db,
        application,
        event,
        staff.actor,
        {"review_id": str(row.id), "outcome": body.outcome, "reason_codes": codes},
    )
    return application
