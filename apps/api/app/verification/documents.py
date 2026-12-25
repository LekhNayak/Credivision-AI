"""Document uploads, submission and the income link (SDD 8.2)."""

import base64
import hashlib
import logging
import re
import uuid
from datetime import date
from typing import Any, BinaryIO

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import Me
from app.core.crypto import encrypt
from app.core.enums import (
    AuditEventType,
    DocumentStatus,
    DocumentType,
    PersonRole,
    State,
)
from app.core.errors import ApiError, conflict, invalid_transition, validation
from app.core.models import Document
from app.core.schemas import (
    ApplicationView,
    DocumentList,
    DocumentView,
    RequiredDocumentView,
)
from app.core.states import Event
from app.core.transitions import transition
from app.entry.service import (
    application_view,
    has_document,
    require_person_consent,
)
from app.products import load_product
from app.providers.registry import Providers
from app.verification.faces import Finding, check_liveness, match_faces
from app.verification.files import MAX_BYTES, CleanFile, RejectCode, Rejected, clean_file
from app.verification.records import latest_document

log = logging.getLogger(__name__)
MAX_FRAMES = 8
TEXT_MAX = 150
FICTIONAL_PAN = re.compile(r"[A-Z]{3}Z[A-Z]\d{4}[A-Z]")
UPLOAD_STATE = {
    PersonRole.APPLICANT: State.DOCUMENTS,
    PersonRole.COAPPLICANT: State.COAPPLICANT_PENDING,
}
EXPECTED = {
    DocumentType.PAN_CARD: ("name", "dob", "pan"),
    DocumentType.ADMISSION_LETTER: ("name", "institution", "course", "fee_paise"),
}


def required_types(me: Me) -> list[DocumentType]:
    documents = load_product(me.application.product_code).documents
    return [item.type for item in documents if item.person == me.role]


def missing_types(db: Session, me: Me) -> list[str]:
    return [kind.value for kind in required_types(me) if not has_document(db, me.person, kind)]


def list_documents(db: Session, me: Me) -> DocumentList:
    rows = db.scalars(
        select(Document).where(Document.person_id == me.person.id).order_by(Document.created_at)
    ).all()
    missing = missing_types(db, me)
    return DocumentList(
        required=[
            RequiredDocumentView(type=kind, accepted=kind.value not in missing)
            for kind in required_types(me)
        ],
        items=[DocumentView.model_validate(row) for row in rows if row.type in required_types(me)],
    )


def read_upload(file: BinaryIO) -> bytes:
    data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise too_large()
    return data


def too_large() -> ApiError:
    return ApiError("FILE_TOO_LARGE", "Choose a file of 10 MB or less.", 413)


def upload_document(
    db: Session,
    me: Me,
    kind: DocumentType,
    file: BinaryIO,
    frames: list[BinaryIO],
    providers: Providers,
) -> DocumentView:
    require_person_consent(db, me)
    if me.application.state != UPLOAD_STATE[me.role]:
        raise invalid_transition(me.application.state.value, "UPLOAD_DOCUMENT")
    if kind not in required_types(me):
        raise validation("You don't need to send this document.", field="type")
    if len(frames) > (MAX_FRAMES if kind == DocumentType.SELFIE else 0):
        raise validation("These extra pictures can't be used.", field="frames")

    data = read_upload(file)
    row = Document(
        id=uuid.uuid4(),
        application_id=me.application.id,
        person_id=me.person.id,
        type=kind,
        sha256=hashlib.sha256(data).hexdigest(),
        mime="application/octet-stream",
        size=len(data),
        status=DocumentStatus.REJECTED,
    )
    facts: dict[str, Any] = {"document_id": str(row.id), "type": kind.value, "role": me.role.value}
    try:
        clean = clean_file(data, allow_pdf=kind != DocumentType.SELFIE)
        row.mime = clean.mime
        findings: list[Finding] = []
        if kind == DocumentType.SELFIE:
            findings = _check_selfie(db, me, clean, frames, providers)
        else:
            row.extracted_json = _read_fields(providers, data, kind, clean.mime)
            if kind == DocumentType.PAN_CARD and me.role == PersonRole.APPLICANT:
                findings = _match_earlier_selfie(db, me, clean, providers)
    except Rejected as error:
        row.reject_code = error.code
        row.extracted_json = {}
        db.add(row)
        append_event(
            db,
            me.application.id,
            AuditEventType.DOCUMENT_REJECTED,
            me.actor,
            {**facts, "reject_code": error.code.value},
        )
        return DocumentView.model_validate(row)

    row.status = DocumentStatus.ACCEPTED
    row.storage_key = f"documents/{uuid.uuid4().hex}.{clean.suffix}"
    row.sha256, row.size = hashlib.sha256(clean.data).hexdigest(), len(clean.data)
    db.add(row)
    append_event(
        db,
        me.application.id,
        AuditEventType.DOCUMENT_ACCEPTED,
        me.actor,
        {**facts, "sha256": row.sha256},
    )
    for finding in findings:
        finding.save(db, me.application)
    # Last, so a failure above can't leave a file that no row (and no retention job) knows about.
    providers.storage.put(row.storage_key, clean.data, clean.mime)
    return DocumentView.model_validate(row)


def _check_selfie(
    db: Session, me: Me, selfie: CleanFile, frames: list[BinaryIO], providers: Providers
) -> list[Finding]:
    """The extra frames exist only in this call. Only the selfie itself is kept (SDD 14.3)."""
    # A frame may be blurred by movement, so only the selfie has to pass the quality check.
    extra = [
        clean_file(read_upload(frame), allow_pdf=False, check_quality=False).data
        for frame in frames
    ]
    findings = [check_liveness(db, me.application, [selfie.data, *extra], providers)]
    card = latest_document(db, me.person.id, DocumentType.PAN_CARD)
    if card and card.storage_key:
        stored = clean_file(providers.storage.get(card.storage_key), check_quality=False)
        findings.append(match_faces(db, me.application, selfie.data, stored.picture, providers))
    for finding in findings:
        if finding.quality_issue:  # FAC-06: ask for a better selfie, and record nothing about it
            raise Rejected(finding.quality_issue)
    return findings


def _match_earlier_selfie(
    db: Session, me: Me, card: CleanFile, providers: Providers
) -> list[Finding]:
    selfie = latest_document(db, me.person.id, DocumentType.SELFIE)
    if selfie is None or selfie.storage_key is None:
        return []
    picture = providers.storage.get(selfie.storage_key)
    return [match_faces(db, me.application, picture, card.picture, providers)]


def _read_fields(
    providers: Providers, data: bytes, kind: DocumentType, mime: str
) -> dict[str, str | int]:
    """Values for the officer and the document check. Never written over an answer (DOC-05)."""
    try:
        result = providers.documents.read(data, kind, mime)
    except Exception as error:  # an officer reads it instead
        log.warning("document reader failed", extra={"data": {"error": type(error).__name__}})
        return {"reader": "unavailable"}
    if not result.readable:
        raise Rejected(RejectCode.UNREADABLE)
    return {**known_fields(kind, result.fields), "reader": result.reader_version}


def known_fields(kind: DocumentType, found: dict[str, str | int]) -> dict[str, str | int]:
    """Document text is untrusted (DOC-07): keep only the expected keys, as short plain values."""
    kept: dict[str, str | int] = {}
    for key in EXPECTED[kind]:
        value = found.get(key)
        if key == "fee_paise":
            if type(value) is int and value > 0:
                kept[key] = value
            continue
        if not isinstance(value, str):
            continue
        text = " ".join(value.split())
        text = "".join(char for char in text if char.isprintable())[:TEXT_MAX]
        if key == "dob":
            text = _iso_date(text)
        if key == "pan":  # SC-08: anything that could be a real PAN is dropped
            if FICTIONAL_PAN.fullmatch(text):
                kept["pan_enc"] = base64.b64encode(encrypt(text, "pan")).decode()
                kept["pan_last4"] = text[-4:]
        elif text:
            kept[key] = text
    return kept


def _iso_date(text: str) -> str:
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def require_tasks_done(db: Session, me: Me) -> None:
    if me.person.pan_enc is None:
        raise conflict("CONTACT_REQUIRED", "Add your contact details first.")
    if missing := missing_types(db, me):
        raise conflict("DOCUMENTS_REQUIRED", "Some documents are missing.", missing=missing)


def submit_documents(db: Session, me: Me) -> ApplicationView:
    if me.application.state != State.DOCUMENTS:
        raise invalid_transition(me.application.state.value, Event.DOCUMENTS_SUBMITTED.value)
    require_tasks_done(db, me)
    transition(db, me.application, Event.DOCUMENTS_SUBMITTED, me.actor)
    return application_view(db, me)


def answer_income_link(db: Session, me: Me, approved: bool) -> ApplicationView:
    """The last co-applicant task. The answer lives in the audit event that starts the checks."""
    require_person_consent(db, me)
    if me.application.state != State.COAPPLICANT_PENDING:
        raise invalid_transition(me.application.state.value, Event.COAPPLICANT_COMPLETED.value)
    require_tasks_done(db, me)
    transition(
        db,
        me.application,
        Event.COAPPLICANT_COMPLETED,
        me.actor,
        {"income_link_approved": approved},
    )
    return application_view(db, me)
