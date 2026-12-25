"""Turn check results into a stored decision."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import SYSTEM
from app.core.config import get_settings
from app.core.enums import AuditEventType, DecisionOutcome, State
from app.core.errors import conflict, invalid_transition
from app.core.interfaces import CheckResults
from app.core.models import Application, DecisionRow
from app.core.states import Event
from app.core.transitions import transition
from app.decision.engine import evaluate
from app.decision.policy import load_policy
from app.entry.service import latest_snapshot

EVENTS = {
    DecisionOutcome.APPROVE: Event.DECISION_APPROVED,
    DecisionOutcome.REFER: Event.DECISION_REFERRED,
    DecisionOutcome.DECLINE: Event.DECISION_DECLINED,
}


def decide(db: Session, application: Application, checks: CheckResults) -> DecisionRow:
    """Evaluate the policy, store the decision and, from CHECKING, move the application.

    From CREDIT_REVIEW (a retry) it stores a new decision and leaves the state alone.
    """
    db.flush()
    db.refresh(application, with_for_update=True)  # the state must not change while we decide
    if application.state not in (State.CHECKING, State.CREDIT_REVIEW):
        raise invalid_transition(application.state.value, "DECIDE")
    snapshot = latest_snapshot(db, application.id)
    if snapshot is None:
        raise conflict("FIELDS_NOT_CONFIRMED", "The applicant has not confirmed the details yet.")
    policy = load_policy(get_settings().policy_version)
    result = evaluate(snapshot.fields_json, checks, policy)
    row = DecisionRow(
        application_id=application.id,
        policy_version=policy.version,
        input_snapshot_json={
            "fields": snapshot.fields_json,
            "checks": checks.model_dump(mode="json"),
        },
        outcome=result.outcome,
        reason_codes=[code.value for code in result.reason_codes],
    )
    if result.terms:  # an explicit None would be stored as JSON null, not as SQL NULL
        row.terms_json = result.terms.model_dump()
    db.add(row)
    db.flush()
    payload = {
        "decision_id": str(row.id),
        "outcome": row.outcome.value,
        "policy_version": row.policy_version,
        "reason_codes": row.reason_codes,
    }
    if application.state == State.CHECKING:
        transition(db, application, EVENTS[row.outcome], SYSTEM, payload)
    else:
        append_event(db, application.id, AuditEventType.DECISION_MADE, SYSTEM, payload)
    return row


def latest_decision(db: Session, application_id: uuid.UUID) -> DecisionRow | None:
    """The decision that counts: a retry replaces earlier ones."""
    return db.scalars(
        select(DecisionRow)
        .where(DecisionRow.application_id == application_id)
        .order_by(DecisionRow.created_at.desc())
        .limit(1)
    ).one_or_none()
