"""Check orchestration. Task T1-D fills this in."""

from sqlalchemy.orm import Session

from app.core.interfaces import CheckResults
from app.core.models import Application
from app.providers.registry import Providers


def run_checks(db: Session, application: Application, providers: Providers) -> CheckResults:
    """Call each provider (with retries, MOC-04), store `checks` rows and return the summary."""
    raise NotImplementedError("T1-D")
