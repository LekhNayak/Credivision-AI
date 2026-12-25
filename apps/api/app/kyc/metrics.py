"""Counts for the admin page."""

from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.core.health import check_health
from app.core.models import Application, DecisionRow, InterviewSession, LedgerOutbox
from app.core.schemas import MetricsView


def _count(db: Session, column: InstrumentedAttribute[Any]) -> dict[str, int]:
    rows = db.execute(select(column, func.count()).group_by(column)).all()
    return {str(key): count for key, count in rows}


def get_metrics(db: Session) -> MetricsView:
    return MetricsView(
        applications_by_state=_count(db, Application.state),
        outbox_by_status=_count(db, LedgerOutbox.status),
        interviews_by_mode=_count(db, InterviewSession.mode),
        decisions_by_outcome=_count(db, DecisionRow.outcome),
        health=check_health(),
    )
