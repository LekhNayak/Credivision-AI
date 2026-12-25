"""Turn check results into a stored decision. Task T1-C fills this in."""

from sqlalchemy.orm import Session

from app.core.interfaces import CheckResults
from app.core.models import Application, DecisionRow


def decide(db: Session, application: Application, checks: CheckResults) -> DecisionRow:
    """Evaluate the policy, store the decision and, from CHECKING, move the application.

    From CREDIT_REVIEW (a retry) it stores a new decision and leaves the state alone.
    """
    raise NotImplementedError("T1-C")
