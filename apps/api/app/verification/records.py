"""Shared by uploads, face checks and provider checks: find a document, store a check."""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import SYSTEM
from app.core.enums import (
    AuditEventType,
    CheckStatus,
    CheckType,
    DocumentStatus,
    DocumentType,
    PersonRole,
)
from app.core.models import Application, Check, Document


def latest_document(db: Session, person_id: uuid.UUID, kind: DocumentType) -> Document | None:
    """The newest accepted file of this type. It replaces earlier ones."""
    return db.scalars(
        select(Document)
        .where(
            Document.person_id == person_id,
            Document.type == kind,
            Document.status == DocumentStatus.ACCEPTED,
        )
        .order_by(Document.created_at.desc())
        .limit(1)
    ).one_or_none()


def record_check(
    db: Session,
    application: Application,
    kind: CheckType,
    role: PersonRole,
    provider: object | None,  # None for our own comparison
    status: CheckStatus,
    result: dict[str, Any],
) -> None:
    """The numbers stay in `checks`. The audit event holds only the reference and the status."""
    row = Check(
        application_id=application.id,
        type=kind,
        subject_role=role,
        provider=type(provider).__name__ if provider else "rules",
        status=status,
        result_json=result,
    )
    db.add(row)
    db.flush()
    append_event(
        db,
        application.id,
        AuditEventType.CHECK_COMPLETED,
        SYSTEM,
        {
            "check_id": str(row.id),
            "type": kind.value,
            "role": role.value,
            "status": status.value,
        },
    )
