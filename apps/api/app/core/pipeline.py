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
BATCH = 20


def check_and_decide(db: Session, application: Application, providers: Providers) -> None:
    decide(db, application, run_checks(db, application, providers))


def advance_checking(db: Session, providers: Providers) -> int:
    """Process the waiting applications. Returns how many were handled.

    Each case has its own savepoint. One that fails is undone, logged and tried again on the
    next tick, and the cases behind it still move.
    """
    waiting = db.scalars(
        select(Application)
        .where(Application.state == State.CHECKING)
        .order_by(Application.state_changed_at)
        .limit(BATCH)
        .with_for_update(skip_locked=True)
    ).all()
    handled = 0
    for application in waiting:
        reference = str(application.id)
        try:
            with db.begin_nested():
                check_and_decide(db, application, providers)
            handled += 1
        except Exception:
            log.exception("checks failed", extra={"data": {"application_id": reference}})
    return handled
