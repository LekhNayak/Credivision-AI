"""Delete files and personal data when their time is up (SDD 14.3). The audit trail stays."""

from datetime import timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core import models as m
from app.core.auth import SYSTEM
from app.core.clock import now
from app.core.enums import AuditEventType
from app.providers.registry import Providers

FILES_KEPT = timedelta(days=30)
DATA_KEPT = timedelta(days=90)


def purge_expired(db: Session, providers: Providers) -> dict[str, int]:
    return {
        "files": _purge_files(db, providers),
        "applications": _purge_applications(db),
        "keys": _purge_keys(db),
    }


def _purge_files(db: Session, providers: Providers) -> int:
    """Delete the file first. If the job stops halfway, the next run finds the row again."""
    cutoff, count = now() - FILES_KEPT, 0
    for row in db.scalars(
        select(m.Document).where(
            m.Document.created_at < cutoff, m.Document.storage_key.is_not(None)
        )
    ):
        providers.storage.delete(str(row.storage_key))
        row.storage_key = None
        count += 1
    for call in (
        *db.scalars(
            select(m.KycSession).where(
                m.KycSession.created_at < cutoff, m.KycSession.recording_key.is_not(None)
            )
        ),
        *db.scalars(
            select(m.InterviewSession).where(
                m.InterviewSession.started_at < cutoff,
                m.InterviewSession.recording_key.is_not(None),
            )
        ),
    ):
        providers.storage.delete(str(call.recording_key))
        call.recording_key = None
        count += 1
    return count


def _purge_applications(db: Session) -> int:
    already = select(m.AuditEvent.application_id).where(
        m.AuditEvent.event_type == AuditEventType.PERSONAL_DATA_DELETED
    )
    ids = db.scalars(
        select(m.Application.id).where(
            m.Application.created_at < now() - DATA_KEPT, m.Application.id.not_in(already)
        )
    ).all()
    for application_id in ids:
        sessions = select(m.InterviewSession.id).where(
            m.InterviewSession.application_id == application_id
        )
        offers = select(m.Offer.id).where(m.Offer.application_id == application_id)
        db.execute(delete(m.Loan).where(m.Loan.offer_id.in_(offers)))
        for table in (
            m.Offer,
            m.DecisionRow,
            m.Check,
            m.Document,
            m.FieldValue,
            m.FieldSnapshot,
        ):
            db.execute(delete(table).where(table.application_id == application_id))
        db.execute(delete(m.TranscriptTurn).where(m.TranscriptTurn.session_id.in_(sessions)))
        db.execute(
            update(m.InterviewSession)
            .where(m.InterviewSession.application_id == application_id)
            .values(state_json={})
        )
        db.execute(
            update(m.Person)
            .where(m.Person.application_id == application_id)
            .values(
                full_name=None,
                dob=None,
                phone_enc=None,
                email_enc=None,
                pan_enc=None,
                pan_last4=None,
            )
        )
        db.execute(
            update(m.DeviceCheck)
            .where(m.DeviceCheck.application_id == application_id)
            .values(lat=None, lng=None, accuracy_m=None)
        )
        db.execute(
            update(m.KycSession)
            .where(m.KycSession.application_id == application_id)
            .values(challenge_json={}, location_json=None)
        )
        db.execute(
            update(m.Review).where(m.Review.application_id == application_id).values(notes=None)
        )
        append_event(db, application_id, AuditEventType.PERSONAL_DATA_DELETED, SYSTEM)
    return len(ids)


def _purge_keys(db: Session) -> int:
    return len(
        db.execute(
            delete(m.IdempotencyKey)
            .where(m.IdempotencyKey.expires_at < now())
            .returning(m.IdempotencyKey.key)
        ).all()
    )
