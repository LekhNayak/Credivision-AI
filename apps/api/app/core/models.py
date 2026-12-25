"""Complete schema (SDD section 5). Additions are listed in docs/spec-changes.md, SC-04."""

import uuid
from datetime import date, datetime
from enum import StrEnum
from typing import Any, ClassVar

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core import enums as e
from app.core.clock import now
from app.core.crypto import Encrypted

Json = dict[str, Any]


def enum_type(cls: type[StrEnum]) -> Enum:
    return Enum(cls, native_enum=False, length=40, values_callable=lambda ms: [m.value for m in ms])


class Base(DeclarativeBase):
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        datetime: DateTime(timezone=True),
        Json: JSONB,
        **{
            cls: enum_type(cls)
            for cls in vars(e).values()
            if isinstance(cls, type) and issubclass(cls, StrEnum) and cls is not StrEnum
        },
    }


class IdMixin:
    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)


class CreatedMixin:
    created_at: Mapped[datetime] = mapped_column(default=now)


def app_fk(**kw: Any) -> Mapped[uuid.UUID]:
    return mapped_column(ForeignKey("applications.id"), **{"index": True, **kw})


class StaffUser(IdMixin, Base):
    __tablename__ = "staff_users"

    email: Mapped[str] = mapped_column(unique=True)
    display_name: Mapped[str]
    password_hash: Mapped[str]
    role: Mapped[e.StaffRole]
    active: Mapped[bool] = mapped_column(default=True)
    session_epoch: Mapped[int] = mapped_column(default=0)


class Application(IdMixin, CreatedMixin, Base):
    __tablename__ = "applications"
    __table_args__ = (CheckConstraint("product_code = 'EDUCATION'", name="product_code_v1"),)

    public_ref: Mapped[str] = mapped_column(unique=True)
    product_code: Mapped[e.ProductCode] = mapped_column(default=e.ProductCode.EDUCATION)
    state: Mapped[e.State] = mapped_column(default=e.State.CREATED, index=True)
    state_changed_at: Mapped[datetime] = mapped_column(default=now)
    language: Mapped[e.Language] = mapped_column(default=e.Language.EN)
    scenario_id: Mapped[str]
    flags: Mapped[list[str]] = mapped_column(ARRAY(String), default=list)
    claimed_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("staff_users.id"))
    claimed_at: Mapped[datetime | None]
    expires_at: Mapped[datetime]
    version: Mapped[int] = mapped_column()

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012

    def set_flag(self, flag: e.Flag, on: bool = True) -> None:
        kept = [f for f in self.flags if f != flag]
        self.flags = [*kept, flag.value] if on else kept


class Person(IdMixin, Base):
    __tablename__ = "people"
    __table_args__ = (UniqueConstraint("application_id", "role"),)

    application_id: Mapped[uuid.UUID] = app_fk()
    role: Mapped[e.PersonRole]
    full_name: Mapped[str | None]
    dob: Mapped[date | None]
    phone_enc: Mapped[str | None] = mapped_column(Encrypted("phone"))
    email_enc: Mapped[str | None] = mapped_column(Encrypted("email"))
    pan_enc: Mapped[str | None] = mapped_column(Encrypted("pan"))
    pan_last4: Mapped[str | None]


class AccessLink(IdMixin, CreatedMixin, Base):
    __tablename__ = "access_links"

    application_id: Mapped[uuid.UUID] = app_fk()
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("people.id"))
    role: Mapped[e.PersonRole]
    token_hash: Mapped[str] = mapped_column(unique=True)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class Consent(IdMixin, CreatedMixin, Base):
    __tablename__ = "consents"

    application_id: Mapped[uuid.UUID] = app_fk()
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("people.id"))
    purpose: Mapped[e.Purpose]
    text_version: Mapped[str]
    language: Mapped[e.Language]
    method: Mapped[str]
    granted: Mapped[bool]
    withdrawn_at: Mapped[datetime | None]


class DeviceCheck(IdMixin, CreatedMixin, Base):
    __tablename__ = "device_checks"

    application_id: Mapped[uuid.UUID] = app_fk()
    session_type: Mapped[e.SessionType]
    lat: Mapped[float | None]
    lng: Mapped[float | None]
    accuracy_m: Mapped[float | None]
    ip_country: Mapped[str | None]
    result: Mapped[e.DeviceCheckResult]


class InterviewSession(IdMixin, Base):
    __tablename__ = "interview_sessions"

    application_id: Mapped[uuid.UUID] = app_fk()
    mode: Mapped[e.InterviewMode]
    room_name: Mapped[str | None] = mapped_column(unique=True)
    status: Mapped[e.InterviewStatus] = mapped_column(default=e.InterviewStatus.ACTIVE)
    current_field: Mapped[str | None]
    state_json: Mapped[Json] = mapped_column(default=dict)
    egress_id: Mapped[str | None]
    recording_key: Mapped[str | None]
    recording_sha256: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(default=now)
    ended_at: Mapped[datetime | None]


class TranscriptTurn(IdMixin, Base):
    __tablename__ = "transcript_turns"
    __table_args__ = (
        UniqueConstraint("session_id", "client_turn_id"),
        UniqueConstraint("session_id", "seq"),
    )

    session_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("interview_sessions.id"))
    seq: Mapped[int]
    client_turn_id: Mapped[str | None]
    speaker: Mapped[e.Speaker]
    text: Mapped[str]
    language: Mapped[e.Language]
    started_at: Mapped[datetime] = mapped_column(default=now)
    ended_at: Mapped[datetime] = mapped_column(default=now)
    response_json: Mapped[Json | None]


class FieldValue(IdMixin, CreatedMixin, Base):
    """The newest version is the current value. Older versions are never removed (INT-08)."""

    __tablename__ = "field_values"
    __table_args__ = (UniqueConstraint("application_id", "field_key", "version"),)

    application_id: Mapped[uuid.UUID] = app_fk()
    field_key: Mapped[str]
    value_json: Mapped[Json]  # {"value": ...}
    status: Mapped[e.FieldStatus]
    source: Mapped[e.FieldSource]
    source_turn_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("transcript_turns.id"))
    evidence_quote: Mapped[str | None]
    confidence: Mapped[float | None]
    version: Mapped[int]


class FieldSnapshot(IdMixin, CreatedMixin, Base):
    """What the applicant confirmed (CNF-05). The app role cannot UPDATE this table."""

    __tablename__ = "field_snapshots"
    __table_args__ = (UniqueConstraint("application_id", "version"),)

    application_id: Mapped[uuid.UUID] = app_fk()
    version: Mapped[int]
    fields_json: Mapped[Json]


class Document(IdMixin, CreatedMixin, Base):
    __tablename__ = "documents"

    application_id: Mapped[uuid.UUID] = app_fk()
    person_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("people.id"))
    type: Mapped[e.DocumentType]
    storage_key: Mapped[str | None]
    sha256: Mapped[str]
    mime: Mapped[str]
    size: Mapped[int]
    status: Mapped[e.DocumentStatus]
    reject_code: Mapped[str | None]
    extracted_json: Mapped[Json] = mapped_column(default=dict)


class Check(IdMixin, CreatedMixin, Base):
    __tablename__ = "checks"

    application_id: Mapped[uuid.UUID] = app_fk()
    type: Mapped[e.CheckType]
    subject_role: Mapped[e.PersonRole]
    provider: Mapped[str]
    status: Mapped[e.CheckStatus]
    result_json: Mapped[Json] = mapped_column(default=dict)


class DecisionRow(IdMixin, CreatedMixin, Base):
    __tablename__ = "decisions"

    application_id: Mapped[uuid.UUID] = app_fk()
    policy_version: Mapped[str]
    input_snapshot_json: Mapped[Json]
    outcome: Mapped[e.DecisionOutcome]
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(String))
    terms_json: Mapped[Json | None]


class Review(IdMixin, CreatedMixin, Base):
    __tablename__ = "reviews"

    application_id: Mapped[uuid.UUID] = app_fk()
    type: Mapped[e.ReviewType]
    reviewer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id"))
    outcome: Mapped[str]
    reason_codes: Mapped[list[str]] = mapped_column(ARRAY(String))
    checklist_json: Mapped[Json] = mapped_column(default=dict)
    notes: Mapped[str | None]


class KycSession(IdMixin, CreatedMixin, Base):
    __tablename__ = "kyc_sessions"

    application_id: Mapped[uuid.UUID] = app_fk()
    officer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("staff_users.id"))
    room_name: Mapped[str] = mapped_column(unique=True)
    status: Mapped[e.KycStatus] = mapped_column(default=e.KycStatus.IN_CALL)
    challenge_json: Mapped[Json]
    location_json: Mapped[Json | None]
    egress_id: Mapped[str | None]
    recording_key: Mapped[str | None]
    recording_sha256: Mapped[str | None]
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]


class Offer(IdMixin, CreatedMixin, Base):
    __tablename__ = "offers"

    application_id: Mapped[uuid.UUID] = app_fk(unique=True, index=False)
    decision_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("decisions.id"))
    proposal_no: Mapped[str] = mapped_column(unique=True)
    terms_json: Mapped[Json]
    kfs_json: Mapped[Json]
    valid_until: Mapped[datetime]
    acknowledged_at: Mapped[datetime | None]
    accepted_at: Mapped[datetime | None]


class Loan(IdMixin, Base):
    __tablename__ = "loans"

    offer_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("offers.id"), unique=True)
    disbursed_at: Mapped[datetime]
    cooling_off_until: Mapped[datetime]
    exited_at: Mapped[datetime | None]
    exit_amount_paise: Mapped[int | None]


class AuditEvent(IdMixin, Base):
    """Append-only. The app role has no UPDATE or DELETE here."""

    __tablename__ = "audit_events"
    __table_args__ = (UniqueConstraint("application_id", "seq"),)

    application_id: Mapped[uuid.UUID] = app_fk(index=False)
    seq: Mapped[int]
    event_type: Mapped[e.AuditEventType]
    actor_type: Mapped[e.ActorType]
    actor_id: Mapped[str | None]
    payload_json: Mapped[Json]
    nonce: Mapped[str] = mapped_column(String(32))
    prev_hash: Mapped[str] = mapped_column(String(64))
    event_hash: Mapped[str] = mapped_column(String(64))
    # Kept as text, because the exact string is part of the hash.
    occurred_at: Mapped[str] = mapped_column(String(24))


class LedgerOutbox(Base):
    __tablename__ = "ledger_outbox"
    __table_args__ = (
        Index("ix_outbox_due", "next_attempt_at", postgresql_where=text("status = 'PENDING'")),
    )

    event_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("audit_events.id"), primary_key=True)
    status: Mapped[e.OutboxStatus] = mapped_column(default=e.OutboxStatus.PENDING)
    attempts: Mapped[int] = mapped_column(default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(default=now)
    tx_id: Mapped[str | None]
    last_error: Mapped[str | None]


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    key: Mapped[str] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(primary_key=True)
    route: Mapped[str] = mapped_column(primary_key=True)
    request_hash: Mapped[str]
    response_json: Mapped[Json | None]
    expires_at: Mapped[datetime]
