"""CHECKING: run the checks, then the rules. The worker polls for due work, so nothing is lost
if Redis or a process stops between a commit and a job."""

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.enums import State
from app.core.models import Application
from app.decision.service import decide
from app.providers.registry import Providers
from app.verification.checks import run_checks

log = logging.getLogger(__name__)


def check_and_decide(db: Session, application: Application, providers: Providers) -> None:
    decide(db, application, run_checks(db, application, providers))


def advance_checking(db: Session, providers: Providers) -> int:
    """Process one waiting application. Returns how many were handled."""
    application = db.scalars(
        select(Application)
        .where(Application.state == State.CHECKING)
        .order_by(Application.state_changed_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    ).one_or_none()
    if application is None:
        return 0
    check_and_decide(db, application, providers)
    return 1
