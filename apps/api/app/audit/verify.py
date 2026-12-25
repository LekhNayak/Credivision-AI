"""Recompute the chain and compare it with the ledger (LED-05)."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.chain import first_bad_seq
from app.audit.service import hashed_event
from app.core.config import get_settings
from app.core.enums import ANCHORED_EVENTS, ChainStatus, OutboxStatus
from app.core.interfaces import LedgerClient, LedgerUnavailable
from app.core.models import AuditEvent, LedgerOutbox
from app.core.schemas import ChainEvent, ChainVerification
from app.ledger.records import ledger_record


def verify_application(
    db: Session, application_id: uuid.UUID, ledger: LedgerClient
) -> ChainVerification:
    rows = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.application_id == application_id)
        .order_by(AuditEvent.seq)
    ).all()
    outbox = {
        item.event_id: item
        for item in db.scalars(
            select(LedgerOutbox).join(AuditEvent).where(AuditEvent.application_id == application_id)
        )
    }
    status, bad = _status(rows, outbox, ledger)
    return ChainVerification(
        status=status,
        first_bad_seq=bad,
        ledger_backend=get_settings().ledger_backend,
        events=[_event_view(row, outbox.get(row.id)) for row in rows],
    )


def _event_view(row: AuditEvent, item: LedgerOutbox | None) -> ChainEvent:
    return ChainEvent.model_validate(
        {
            "seq": row.seq,
            "event_type": row.event_type,
            "occurred_at": row.occurred_at,
            "event_hash": row.event_hash,
            "anchored": item is not None and item.status == OutboxStatus.ANCHORED,
            "ledger_status": item.status if item else None,
            "tx_id": item.tx_id if item else None,
        }
    )


def _status(
    rows: Any, outbox: dict[uuid.UUID, LedgerOutbox], ledger: LedgerClient
) -> tuple[ChainStatus, int | None]:
    chain = [
        {**hashed_event(row), "prev_hash": row.prev_hash, "event_hash": row.event_hash}
        for row in rows
    ]
    bad = first_bad_seq(chain)
    pending = False
    try:
        for row in rows:
            item = outbox.get(row.id)
            if row.event_type not in ANCHORED_EVENTS:
                continue
            if item is None:
                # An anchored event without an outbox row means someone removed the row.
                return ChainStatus.TAMPERED, min(bad or row.seq, row.seq)
            if item.status != OutboxStatus.ANCHORED:
                pending = True
            elif ledger.get(str(row.id)) != ledger_record(row):
                # The database chain can be rebuilt by an attacker. The ledger copy can't.
                return ChainStatus.TAMPERED, min(bad or row.seq, row.seq)
    except LedgerUnavailable:
        return (ChainStatus.TAMPERED, bad) if bad else (ChainStatus.UNAVAILABLE, None)
    if bad:
        return ChainStatus.TAMPERED, bad
    return (ChainStatus.PENDING if pending else ChainStatus.VERIFIED), None
