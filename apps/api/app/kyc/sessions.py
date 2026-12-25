"""The officer KYC call: start, join, captures, outcome (KYC-01 to KYC-09)."""

import hashlib
import logging
import uuid
from collections.abc import Callable
from typing import BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core import recordings
from app.core.auth import Actor, Me, Staff
from app.core.clock import iso_millis, now
from app.core.enums import (
    AuditEventType,
    CheckType,
    DocumentStatus,
    DocumentType,
    Flag,
    KycStatus,
    PersonRole,
    Purpose,
    ReviewType,
    SessionType,
    State,
)
from app.core.errors import (
    conflict,
    forbidden,
    invalid_transition,
    not_found,
    unavailable,
    validation,
)
from app.core.models import Application, Check, Document, KycSession, Review, StaffUser
from app.core.reasons import ChecklistItem
from app.core.schemas import (
    DeviceCheckRecord,
    KycCompleteRequest,
    KycJoinView,
    KycSessionView,
    LiveKitJoin,
    RecordingView,
    SignedUrl,
)
from app.core.states import Event
from app.core.transitions import transition
from app.entry.consent import has_consent
from app.entry.service import kyc_readiness, latest_device_check, latest_snapshot, person_of
from app.kyc import challenge
from app.kyc.cases import check_view, document_view, locked, require_claim, signed, touch
from app.providers.registry import Providers
from app.verification.documents import read_upload
from app.verification.faces import check_liveness, match_faces
from app.verification.files import Rejected, clean_file
from app.verification.records import latest_document

log = logging.getLogger(__name__)
NEEDED_CONSENTS = (Purpose.VIDEO_RECORDING, Purpose.LOCATION)


def _require_consents(db: Session, application_id: uuid.UUID) -> None:
    if missing := [p.value for p in NEEDED_CONSENTS if not has_consent(db, application_id, p)]:
        raise conflict(
            "APPLICANT_CONSENT_MISSING",
            "The applicant has not agreed to a recorded call with a location check.",
            purposes=missing,
        )


def _session(db: Session, session_id: uuid.UUID) -> KycSession:
    row = db.get(KycSession, session_id)
    if row is None:
        raise not_found()
    return row


def _active(db: Session, application_id: uuid.UUID) -> KycSession:
    return db.scalars(
        select(KycSession).where(
            KycSession.application_id == application_id, KycSession.status == KycStatus.IN_CALL
        )
    ).one()


def _officer_join(row: KycSession, user: StaffUser, providers: Providers) -> LiveKitJoin:
    return providers.video.join(row.room_name, f"officer-{user.id}", user.display_name)


# --- The view --------------------------------------------------------------------------------


def _captures(db: Session, row: KycSession) -> dict[DocumentType, Document]:
    """The newest file of each kind taken during this session."""
    query = select(Document).where(
        Document.application_id == row.application_id,
        Document.type.in_([DocumentType.KYC_CUSTOMER_PHOTO, DocumentType.KYC_PAN_IMAGE]),
        Document.status == DocumentStatus.ACCEPTED,
        Document.created_at >= row.created_at,
    )
    if row.ended_at:
        query = query.where(Document.created_at <= row.ended_at)
    return {doc.type: doc for doc in db.scalars(query.order_by(Document.created_at))}


def _face_check(db: Session, row: KycSession, kind: CheckType) -> Check | None:
    query = select(Check).where(
        Check.application_id == row.application_id,
        Check.type == kind,
        Check.created_at >= row.created_at,
    )
    if row.ended_at:
        query = query.where(Check.created_at <= row.ended_at)
    return db.scalars(query.order_by(Check.created_at.desc()).limit(1)).one_or_none()


def session_view(
    db: Session, row: KycSession, providers: Providers, viewer: Staff | None = None
) -> KycSessionView:
    """Only the officer leading a live call gets a room token."""
    officer = db.get_one(StaffUser, row.officer_id)
    captures = _captures(db, row)
    photo = captures.get(DocumentType.KYC_CUSTOMER_PHOTO)
    pan = captures.get(DocumentType.KYC_PAN_IMAGE)
    face = _face_check(db, row, CheckType.FACE_MATCH)
    liveness = _face_check(db, row, CheckType.LIVENESS)
    leading = (
        viewer is not None and viewer.user.id == officer.id and row.status == KycStatus.IN_CALL
    )
    status = (
        "STORED" if row.recording_sha256 else "IN_PROGRESS" if row.egress_id else "NOT_RECORDED"
    )
    return KycSessionView(
        id=row.id,
        application_id=row.application_id,
        status=row.status,
        officer_id=officer.id,
        officer_name=officer.display_name,
        questions=row.challenge_json.get("questions", []),
        phrase=row.challenge_json.get("phrase", ""),
        checklist_items=list(ChecklistItem),
        applicant_joined=row.started_at is not None,
        location=DeviceCheckRecord(**row.location_json) if row.location_json else None,
        customer_photo=document_view(photo, PersonRole.APPLICANT) if photo else None,
        pan_image=document_view(pan, PersonRole.APPLICANT) if pan else None,
        face_match=check_view(face) if face else None,
        liveness=check_view(liveness) if liveness else None,
        recording=RecordingView(
            status=status, sha256=row.recording_sha256, simulated=providers.video.simulated
        ),
        livekit=_officer_join(row, officer, providers) if leading else None,
        created_at=row.created_at,
        ended_at=row.ended_at,
    )


def get_session(
    db: Session, session_id: uuid.UUID, staff: Staff, providers: Providers
) -> KycSessionView:
    row = _session(db, session_id)
    if row.status == KycStatus.IN_CALL:
        touch(db, row.application_id, staff)  # the call page polls, which is activity
    return session_view(db, row, providers, staff)


def recording_url(db: Session, session_id: uuid.UUID, providers: Providers) -> SignedUrl:
    row = _session(db, session_id)
    if row.recording_key is None or row.recording_sha256 is None:
        raise not_found()
    mime = "text/plain" if row.recording_key.endswith(".txt") else "video/mp4"
    return signed(providers, row.recording_key, mime)


# --- Start and join --------------------------------------------------------------------------


def start(
    db: Session, application_id: uuid.UUID, staff: Staff, providers: Providers
) -> KycSessionView:
    application = require_claim(db, application_id, staff)
    if application.state != State.KYC_QUEUED:
        raise invalid_transition(application.state.value, Event.KYC_STARTED.value)
    _require_consents(db, application.id)
    snapshot = latest_snapshot(db, application.id)
    if snapshot is None:
        raise conflict("FIELDS_NOT_CONFIRMED", "The applicant has not confirmed the details yet.")
    session_id = uuid.uuid4()
    row = KycSession(
        id=session_id,
        application_id=application.id,
        officer_id=staff.user.id,
        room_name=f"kyc-{session_id}",
        challenge_json=challenge.build(application.language, snapshot.fields_json),
    )
    db.add(row)
    db.flush()
    transition(db, application, Event.KYC_STARTED, staff.actor, {"session_id": str(session_id)})
    return session_view(db, row, providers, staff)


def join(db: Session, me: Me, providers: Providers) -> KycJoinView:
    db.refresh(me.application, with_for_update=True)
    application = me.application
    if application.state != State.KYC_IN_CALL:
        raise invalid_transition(application.state.value, "JOIN_KYC")
    _require_consents(db, application.id)
    readiness = kyc_readiness(db, application)
    if readiness is None or not readiness.can_join:
        reason = readiness.blocked_reason if readiness else None
        raise conflict("KYC_NOT_READY", "You can't join the call yet.", reason=reason)
    row = _active(db, application.id)
    if row.started_at is None:
        check = latest_device_check(db, application, SessionType.KYC)
        if check is None:  # kyc_readiness already asked for one
            raise not_found()
        row.location_json = {
            "check_id": str(check.id),
            "session_type": check.session_type.value,
            "lat": check.lat,
            "lng": check.lng,
            "accuracy_m": check.accuracy_m,
            "ip_country": check.ip_country,
            "result": check.result.value,
            "created_at": iso_millis(check.created_at),
        }
        row.started_at = now()
        try:
            recordings.start(row, providers)
        except Exception as error:  # no unrecorded call (KYC-07)
            log.warning("recording not started", extra={"data": {"error": type(error).__name__}})
            raise unavailable("The call can't be recorded right now. Try again.") from None
    return KycJoinView(
        session_id=row.id,
        livekit=providers.video.join(
            row.room_name, f"applicant-{me.person.id}", me.person.full_name or "Applicant"
        ),
        recording=row.egress_id is not None,
    )


# --- Captures --------------------------------------------------------------------------------


def _leading(db: Session, session_id: uuid.UUID, staff: Staff) -> tuple[Application, KycSession]:
    """Lock the case, then read the session, so a room event can't end it under us."""
    row = _session(db, session_id)
    application = require_claim(db, row.application_id, staff)
    db.refresh(row)
    if application.state != State.KYC_IN_CALL or row.status != KycStatus.IN_CALL:
        raise invalid_transition(application.state.value, "KYC_SESSION")
    return application, row


def _require_officer(row: KycSession, staff: Staff) -> None:
    if row.officer_id != staff.user.id:
        raise forbidden("Only the officer who leads this call can do that.", "NOT_SESSION_OFFICER")


def capture(
    db: Session,
    session_id: uuid.UUID,
    kind: DocumentType,
    file: BinaryIO,
    staff: Staff,
    providers: Providers,
) -> KycSessionView:
    application, row = _leading(db, session_id, staff)
    _require_officer(row, staff)
    _require_consents(db, application.id)
    try:
        clean = clean_file(read_upload(file), allow_pdf=False)
    except Rejected as error:
        message = "That picture can't be used. Take it again."
        raise validation(message, reject_code=error.code.value) from None
    person = person_of(db, application, PersonRole.APPLICANT)
    if person is None:
        raise not_found()
    document = Document(
        application_id=application.id,
        person_id=person.id,
        type=kind,
        storage_key=f"documents/{uuid.uuid4().hex}.{clean.suffix}",
        sha256=hashlib.sha256(clean.data).hexdigest(),
        mime=clean.mime,
        size=len(clean.data),
        status=DocumentStatus.ACCEPTED,
    )
    db.add(document)
    db.flush()
    append_event(
        db,
        application.id,
        AuditEventType.KYC_EVIDENCE_CAPTURED,
        staff.actor,
        {
            "session_id": str(row.id),
            "document_id": str(document.id),
            "type": kind.value,
            "sha256": document.sha256,
        },
    )

    # Signals for the officer only. Nothing here passes or fails anyone (FAC-03).
    def picture_of(doc: Document) -> bytes:
        if doc.id == document.id:
            return clean.data
        data = providers.storage.get(str(doc.storage_key))
        return clean_file(data, check_quality=False).picture or data

    captures = _captures(db, row)
    photo = captures.get(DocumentType.KYC_CUSTOMER_PHOTO)
    if kind == DocumentType.KYC_CUSTOMER_PHOTO:
        check_liveness(db, application, [clean.data], providers).save(db, application)
    if photo:
        card = captures.get(DocumentType.KYC_PAN_IMAGE) or latest_document(
            db, person.id, DocumentType.PAN_CARD
        )
        card_picture = picture_of(card) if card and card.storage_key else None
        finding = match_faces(db, application, picture_of(photo), card_picture, providers)
        finding.save(db, application)
    # Last, so a failure above can't leave a file that no row knows about.
    providers.storage.put(str(document.storage_key), clean.data, clean.mime)
    return session_view(db, row, providers, staff)


# --- Outcome ---------------------------------------------------------------------------------


def _quietly(action: Callable[[], None]) -> None:
    try:
        action()
    except Exception as error:  # a video server problem never blocks an outcome
        log.warning("video server call failed", extra={"data": {"error": type(error).__name__}})


def close(db: Session, row: KycSession, status: KycStatus, providers: Providers) -> None:
    row.status, row.ended_at = status, now()
    _quietly(lambda: recordings.stop(db, row, providers))
    _quietly(lambda: providers.video.close_room(row.room_name))


def drop(
    db: Session, application: Application, row: KycSession, actor: Actor, providers: Providers
) -> None:
    close(db, row, KycStatus.DROPPED, providers)
    transition(db, application, Event.KYC_DROPPED, actor, {"session_id": str(row.id)})


def _require_pass_evidence(
    db: Session, row: KycSession, checklist: dict[ChecklistItem, bool]
) -> None:
    if unmet := [item.value for item in ChecklistItem if checklist.get(item) is not True]:
        raise validation("Complete every checklist item to pass.", missing=unmet)
    captures = _captures(db, row)
    needed = {
        "CUSTOMER_PHOTO": DocumentType.KYC_CUSTOMER_PHOTO in captures,
        "PAN_IMAGE": DocumentType.KYC_PAN_IMAGE in captures,
        "APPLICANT_JOINED": row.started_at is not None,
        "RECORDING": row.egress_id is not None,
    }
    if missing := [name for name, present in needed.items() if not present]:
        raise conflict("KYC_EVIDENCE_MISSING", "The call is missing evidence.", missing=missing)


def complete(
    db: Session,
    session_id: uuid.UUID,
    body: KycCompleteRequest,
    staff: Staff,
    providers: Providers,
) -> KycSessionView:
    application, row = _leading(db, session_id, staff)
    if body.outcome == "DROPPED":  # anyone holding the case may end a lost call
        drop(db, application, row, staff.actor, providers)
        return session_view(db, row, providers, staff)
    _require_officer(row, staff)
    if body.outcome == "PASS":
        _require_consents(db, application.id)  # it may have been withdrawn during the call
        _require_pass_evidence(db, row, body.checklist)
        status, event = KycStatus.PASSED, Event.KYC_PASSED
        application.set_flag(Flag.KYC_RETURNED, False)
    else:
        if not body.notes:
            raise validation("Add notes to explain why the call failed.", field="notes")
        status, event = KycStatus.FAILED, Event.KYC_FAILED
    codes = [code.value for code in body.reason_codes]
    review = Review(
        application_id=application.id,
        type=ReviewType.KYC,
        reviewer_id=staff.user.id,
        outcome=body.outcome,
        reason_codes=codes,
        checklist_json={item.value: value for item, value in body.checklist.items()},
        notes=body.notes,
    )
    db.add(review)
    db.flush()
    close(db, row, status, providers)
    transition(
        db,
        application,
        event,
        staff.actor,
        {
            "session_id": str(row.id),
            "review_id": str(review.id),
            "outcome": body.outcome,
            "reason_codes": codes,
        },
    )
    return session_view(db, row, providers, staff)


def on_lost_connection(db: Session, row: KycSession, actor: Actor, providers: Providers) -> None:
    application = locked(db, row.application_id)
    db.refresh(row)
    if application.state == State.KYC_IN_CALL and row.status == KycStatus.IN_CALL:
        drop(db, application, row, actor, providers)
