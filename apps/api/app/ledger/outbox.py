"""Send outbox rows to the ledger (LED-03). Task T1-E adds retries, backoff and FAILED."""

from sqlalchemy.orm import Session

from app.providers.registry import Providers


def dispatch(db: Session, providers: Providers) -> int:
    """Worker tick. Returns how many events were anchored."""
    return 0


def requeue_failed(db: Session) -> int:
    """Admin retry. Returns how many events were put back in the queue."""
    raise NotImplementedError("T1-E")
