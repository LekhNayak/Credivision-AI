"""Append audit events. The hash chain, the outbox row and the caller's change commit together."""

import secrets
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.chain import GENESIS_HASH, compute_hash
from app.core.auth import Actor
from app.core.clock import iso_millis, now
from app.core.enums import ANCHORED_EVENTS, AuditEventType
from app.core.models import Application, AuditEvent, LedgerOutbox


def hashed_event(row: AuditEvent) -> dict[str, Any]:
    return {
        "application_id": str(row.application_id),
        "event_type": row.event_type.value,
        "nonce": row.nonce,
        "occurred_at": row.occurred_at,
        "payload": row.payload_json,
        "seq": row.seq,
    }


def append_event(
    db: Session,
    application_id: uuid.UUID,
    event_type: AuditEventType,
    actor: Actor,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    """Payloads hold references and codes only, never personal data (SDD 14.3)."""
    db.flush()
    # The row lock gives each application one writer, so sequence numbers never clash.
    db.execute(select(Application.id).where(Application.id == application_id).with_for_update())
    last = db.scalars(
        select(AuditEvent)
        .where(AuditEvent.application_id == application_id)
        .order_by(AuditEvent.seq.desc())
        .limit(1)
    ).one_or_none()
    row = AuditEvent(
        id=uuid.uuid4(),
        application_id=application_id,
        seq=last.seq + 1 if last else 1,
        event_type=event_type,
        actor_type=actor.type,
        actor_id=actor.id,
        payload_json=payload or {},
        nonce=secrets.token_hex(16),
        prev_hash=last.event_hash if last else GENESIS_HASH,
        occurred_at=iso_millis(now()),
    )
    row.event_hash = compute_hash(row.prev_hash, hashed_event(row))
    db.add(row)
    db.flush()
    if event_type in ANCHORED_EVENTS:
        db.add(LedgerOutbox(event_id=row.id))
        db.flush()
    return row
