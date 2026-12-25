"""Start, stop and fingerprint call recordings (VOI-09, KYC-07)."""

import hashlib
import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import SYSTEM
from app.core.enums import AuditEventType
from app.core.models import InterviewSession, KycSession
from app.providers.registry import Providers

log = logging.getLogger(__name__)
type Recorded = InterviewSession | KycSession


def start(row: Recorded, providers: Providers) -> None:
    """Call only after VIDEO_RECORDING consent."""
    if row.room_name is None:
        raise ValueError("A recording needs a room")
    suffix = "txt" if providers.video.simulated else "mp4"
    key = f"recordings/{uuid.uuid4().hex}.{suffix}"
    row.egress_id = providers.video.start_recording(row.room_name, key)
    row.recording_key = key


def stop(db: Session, row: Recorded, providers: Providers) -> None:
    """A real recording is hashed later, when LiveKit reports that the file is complete."""
    if row.egress_id is None or row.recording_sha256 is not None:
        return
    providers.video.stop_recording(row.egress_id)
    if providers.video.simulated:
        _store_hash(db, row, providers)


def finish(db: Session, egress_id: str, completed: bool, providers: Providers) -> bool:
    """Handle LiveKit's egress_ended webhook. Safe to repeat."""
    row: Recorded | None = db.scalar(
        select(KycSession).where(KycSession.egress_id == egress_id)
    ) or db.scalar(select(InterviewSession).where(InterviewSession.egress_id == egress_id))
    if row is None or row.recording_sha256 is not None:
        return False
    if not completed:
        # There is no usable file. Say so, or everyone would wait for it forever.
        log.warning("recording failed", extra={"data": {"session_id": str(row.id)}})
        row.egress_id = row.recording_key = None
        return False
    _store_hash(db, row, providers)
    return True


def _store_hash(db: Session, row: Recorded, providers: Providers) -> None:
    if row.recording_key is None:
        return
    row.recording_sha256 = hashlib.sha256(providers.storage.get(row.recording_key)).hexdigest()
    append_event(
        db,
        row.application_id,
        AuditEventType.RECORDING_STORED,
        SYSTEM,
        {"session_id": str(row.id), "sha256": row.recording_sha256},
    )
