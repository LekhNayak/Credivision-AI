"""Offers and simulated loans. Task T1-C fills this in. T1-F calls `issue_offer`."""

from sqlalchemy.orm import Session

from app.core.auth import Actor
from app.core.models import Application, Offer


def issue_offer(db: Session, application: Application, actor: Actor) -> Offer:
    """Create the offer from the latest decision, right after AUDIT_PASSED (AUD-03)."""
    raise NotImplementedError("T1-C")


def run_due(db: Session) -> int:
    """Worker tick: expire offers, simulate disbursal and end cooling-off windows."""
    return 0
