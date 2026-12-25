"""The only code that changes an application's state (SDD 3.1)."""

from typing import Any

from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import Actor
from app.core.clock import now
from app.core.enums import AuditEventType as A
from app.core.errors import invalid_transition
from app.core.models import Application
from app.core.states import Event, next_state

# Events that have their own audit type. Everything else is recorded as STATE_CHANGED.
AUDIT_TYPE = {
    Event.FIELDS_CONFIRMED: A.FIELDS_CONFIRMED,
    Event.DECISION_APPROVED: A.DECISION_MADE,
    Event.DECISION_REFERRED: A.DECISION_MADE,
    Event.DECISION_DECLINED: A.DECISION_MADE,
    Event.CREDIT_APPROVED: A.CREDIT_REVIEWED,
    Event.CREDIT_REJECTED: A.CREDIT_REVIEWED,
    Event.KYC_PASSED: A.KYC_COMPLETED,
    Event.KYC_FAILED: A.KYC_COMPLETED,
    Event.KYC_DROPPED: A.KYC_DROPPED,
    Event.AUDIT_PASSED: A.AUDIT_COMPLETED,
    Event.AUDIT_RETURNED: A.AUDIT_COMPLETED,
    Event.OFFER_ACCEPTED: A.OFFER_ACCEPTED,
    Event.COOLING_OFF_EXITED: A.COOLING_OFF_EXITED,
}


def transition(
    db: Session,
    application: Application,
    event: Event,
    actor: Actor,
    payload: dict[str, Any] | None = None,
) -> Application:
    """Move the application, or raise 409 INVALID_TRANSITION and change nothing.

    The state change, audit event and outbox row share the caller's transaction.
    """
    db.flush()
    db.refresh(application, with_for_update=True)
    source, target = application.state, next_state(application.state, event)
    if target is None:
        raise invalid_transition(source.value, event.value)
    application.state = target
    application.state_changed_at = now()
    append_event(
        db,
        application.id,
        AUDIT_TYPE.get(event, A.STATE_CHANGED),
        actor,
        {**(payload or {}), "event": event.value, "from": source.value, "to": target.value},
    )
    return application
