"""Send outbox rows to the ledger (LED-03, LED-04)."""

import logging
import random
import threading
import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import exists, select, update
from sqlalchemy.orm import Session, aliased, sessionmaker

from app.core.clock import now
from app.core.enums import OutboxStatus
from app.core.interfaces import LedgerConflict, LedgerRecord, LedgerUnavailable
from app.core.models import AuditEvent, LedgerOutbox
from app.ledger.records import ledger_record
from app.providers.registry import Providers

log = logging.getLogger(__name__)
BATCH = 20
MAX_ATTEMPTS = 10
FIRST_WAIT_SECONDS = 5  # doubles each time, so ten attempts span about 30 minutes
CLAIM = timedelta(seconds=60)  # longer than one ledger call can take

_running = threading.Lock()


def dispatch(db: Session, providers: Providers) -> int:
    """Worker tick. Returns how many events were anchored.

    It uses its own short transactions, so nothing is locked or open during a ledger call.
    """
    # Ticks start every two seconds. A slow ledger must not fill the worker with waiting ticks.
    if not _running.acquire(blocking=False):
        return 0
    try:
        return _send_due(sessionmaker(db.get_bind(), expire_on_commit=False), providers)
    finally:
        _running.release()


def _send_due(sessions: sessionmaker[Session], providers: Providers) -> int:
    anchored = 0
    for _ in range(BATCH):
        claimed = _claim(sessions)
        if claimed is None:
            break
        event_id, attempts, record = claimed
        try:
            tx_id = providers.ledger.anchor(record)
        except LedgerUnavailable:
            _failed(sessions, event_id, attempts, "UNAVAILABLE")
            break  # the other rows would fail too
        except LedgerConflict:
            log.error("ledger conflict", extra={"data": {"event_id": str(event_id)}})
            _failed(sessions, event_id, attempts, "CONFLICT", final=True)
        except Exception:
            log.exception("anchor failed", extra={"data": {"event_id": str(event_id)}})
            _failed(sessions, event_id, attempts, "ERROR")
        else:
            anchored += 1
            _save(
                sessions,
                event_id,
                status=OutboxStatus.ANCHORED,
                tx_id=tx_id or None,
                last_error=None,
            )
    return anchored


def _claim(sessions: sessionmaker[Session]) -> tuple[uuid.UUID, int, LedgerRecord] | None:
    """Take the next due row. Moving its due time hides it from other workers until CLAIM ends."""
    earlier, earlier_event = aliased(LedgerOutbox), aliased(AuditEvent)
    # An event waits for the earlier ones of its application. Other applications don't wait.
    blocked = exists().where(
        earlier.event_id == earlier_event.id,
        earlier.status == OutboxStatus.PENDING,
        earlier_event.application_id == AuditEvent.application_id,
        earlier_event.seq < AuditEvent.seq,
    )
    with sessions.begin() as db:
        found = db.execute(
            select(LedgerOutbox, AuditEvent)
            .join(AuditEvent, AuditEvent.id == LedgerOutbox.event_id)
            .where(
                LedgerOutbox.status == OutboxStatus.PENDING,
                LedgerOutbox.next_attempt_at <= now(),
                ~blocked,
            )
            .order_by(LedgerOutbox.next_attempt_at)
            .limit(1)
            .with_for_update(of=LedgerOutbox, skip_locked=True)
        ).first()
        if found is None:
            return None
        item, event = found
        item.next_attempt_at = now() + CLAIM
        return item.event_id, item.attempts, ledger_record(event)


def _failed(
    sessions: sessionmaker[Session],
    event_id: uuid.UUID,
    attempts: int,
    code: str,
    *,
    final: bool = False,
) -> None:
    attempts += 1
    wait = FIRST_WAIT_SECONDS * 2 ** (attempts - 1) * random.uniform(0.5, 1)  # noqa: S311
    _save(
        sessions,
        event_id,
        status=OutboxStatus.FAILED if final or attempts >= MAX_ATTEMPTS else OutboxStatus.PENDING,
        attempts=attempts,
        next_attempt_at=now() + timedelta(seconds=wait),
        last_error=code,
    )


def _save(sessions: sessionmaker[Session], event_id: uuid.UUID, **values: Any) -> None:
    statement = update(LedgerOutbox).where(LedgerOutbox.event_id == event_id)
    if values["status"] != OutboxStatus.ANCHORED:
        # Another worker may have anchored the row after this claim ran out.
        statement = statement.where(LedgerOutbox.status == OutboxStatus.PENDING)
    with sessions.begin() as db:
        db.execute(statement.values(**values))


def requeue_failed(db: Session) -> int:
    """Admin retry. Returns how many events were put back in the queue."""
    rows = db.execute(
        update(LedgerOutbox)
        .where(LedgerOutbox.status == OutboxStatus.FAILED)
        .values(status=OutboxStatus.PENDING, attempts=0, next_attempt_at=now(), last_error=None)
        .returning(LedgerOutbox.event_id)
    ).all()
    return len(rows)
