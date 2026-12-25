"""Consent records (CON-01 to CON-06, COA-01)."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core import recordings
from app.core.auth import Me
from app.core.clock import now
from app.core.enums import AuditEventType, Flag, Language, PersonRole, Purpose, State
from app.core.errors import ApiError, conflict, not_found, validation
from app.core.models import Consent, InterviewSession, KycSession, Person
from app.core.schemas import ConsentItem, ConsentList, ConsentView
from app.core.states import Event, next_state
from app.core.transitions import transition
from app.providers.registry import Providers

log = logging.getLogger(__name__)

# Change this whenever the wording in apps/web/messages changes.
TEXT_VERSION = "2026-12-26"
ON_SCREEN = "ON_SCREEN"

PURPOSES = {
    PersonRole.APPLICANT: [
        Purpose.DATA_PROCESSING,
        Purpose.AI_INTERVIEW,
        Purpose.VIDEO_RECORDING,
        Purpose.LOCATION,
        Purpose.FACE_CHECK,
    ],
    PersonRole.COAPPLICANT: [
        Purpose.DATA_PROCESSING,
        Purpose.BUREAU_CHECK,
        Purpose.ACCOUNT_AGGREGATOR,
    ],
}
REQUIRED = [Purpose.DATA_PROCESSING]


def latest_consents(db: Session, person_id: uuid.UUID) -> dict[Purpose, Consent]:
    rows = db.scalars(
        select(Consent).where(Consent.person_id == person_id).order_by(Consent.created_at)
    )
    return {row.purpose: row for row in rows}


def has_consent(db: Session, application_id: uuid.UUID, purpose: Purpose) -> bool:
    """The latest answer for this purpose is yes and was not withdrawn. Check before each use."""
    row = db.scalars(
        select(Consent)
        .where(Consent.application_id == application_id, Consent.purpose == purpose)
        .order_by(Consent.created_at.desc())
        .limit(1)
    ).one_or_none()
    return row is not None and row.granted and row.withdrawn_at is None


def has_consent_from(db: Session, person: Person, purpose: Purpose) -> bool:
    row = latest_consents(db, person.id).get(purpose)
    return row is not None and row.granted and row.withdrawn_at is None


def require_consent(db: Session, application_id: uuid.UUID, purpose: Purpose) -> None:
    if not has_consent(db, application_id, purpose):
        raise ApiError(
            "CONSENT_REQUIRED", "This step needs your consent.", 403, {"purpose": purpose.value}
        )


def list_consents(db: Session, me: Me) -> ConsentList:
    latest = latest_consents(db, me.person.id)
    return ConsentList(
        text_version=TEXT_VERSION,
        purposes=PURPOSES[me.role],
        required=REQUIRED,
        items=[ConsentView.model_validate(latest[p]) for p in PURPOSES[me.role] if p in latest],
    )


def record_consents(
    db: Session, me: Me, text_version: str, language: Language, items: list[ConsentItem]
) -> ConsentList:
    if text_version != TEXT_VERSION:
        raise conflict("CONSENT_TEXT_CHANGED", "The consent text changed. Read it again.")
    answers = {item.purpose: item.granted for item in items}
    allowed = PURPOSES[me.role]
    previous = latest_consents(db, me.person.id)
    if extra := [p.value for p in answers if p not in allowed]:
        raise validation("These purposes don't apply to you.", unexpected=extra)
    if missing := [p.value for p in allowed if p not in answers and p not in previous]:
        raise validation("Answer every consent question.", missing=missing)
    if any(answers.get(purpose) is False for purpose in REQUIRED):
        raise ApiError(
            "CONSENT_REQUIRED",
            "We can't process an application without this consent.",
            422,
            {"purpose": Purpose.DATA_PROCESSING.value},
        )
    for purpose, granted in answers.items():
        row = Consent(
            application_id=me.application.id,
            person_id=me.person.id,
            purpose=purpose,
            text_version=text_version,
            language=language,
            method=ON_SCREEN,
            granted=granted,
        )
        db.add(row)
        db.flush()
        append_event(
            db,
            me.application.id,
            AuditEventType.CONSENT_GRANTED if granted else AuditEventType.CONSENT_REFUSED,
            me.actor,
            {
                "consent_id": str(row.id),
                "purpose": purpose.value,
                "role": me.role.value,
                "text_version": text_version,
            },
        )
    if me.role == PersonRole.APPLICANT:
        me.application.language = language
        me.application.set_flag(
            Flag.OFFICER_HANDLING,
            not all(has_consent(db, me.application.id, purpose) for purpose in allowed),
        )
        if me.application.state == State.CREATED:
            transition(db, me.application, Event.CONSENTS_GIVEN, me.actor)
    return list_consents(db, me)


def _stop_recordings(db: Session, application_id: uuid.UUID, providers: Providers) -> None:
    """Stop at once. A LiveKit problem is logged and never blocks the withdrawal."""
    calls: list[recordings.Recorded] = [
        *db.scalars(
            select(InterviewSession).where(InterviewSession.application_id == application_id)
        ),
        *db.scalars(select(KycSession).where(KycSession.application_id == application_id)),
    ]
    for call in calls:
        try:
            recordings.stop(db, call, providers)
        except Exception as error:
            log.warning("recording not stopped", extra={"data": {"error": type(error).__name__}})


def withdraw_consent(
    db: Session, me: Me, consent_id: uuid.UUID, providers: Providers
) -> ConsentList:
    row = db.get(Consent, consent_id)
    if row is None or row.person_id != me.person.id:
        raise not_found()
    if row.granted and row.withdrawn_at is None:
        row.withdrawn_at = now()
        append_event(
            db,
            me.application.id,
            AuditEventType.CONSENT_WITHDRAWN,
            me.actor,
            {"consent_id": str(row.id), "purpose": row.purpose.value, "role": me.role.value},
        )
        if row.purpose in (Purpose.VIDEO_RECORDING, *REQUIRED):
            _stop_recordings(db, me.application.id, providers)
        if row.purpose in REQUIRED:
            # After acceptance the simulated loan stays on record. Only the consent ends.
            if next_state(me.application.state, Event.WITHDRAWN):
                transition(db, me.application, Event.WITHDRAWN, me.actor)
        elif me.role == PersonRole.APPLICANT:
            me.application.set_flag(Flag.OFFICER_HANDLING)
    return list_consents(db, me)
