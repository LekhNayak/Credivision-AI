"""Officer, KYC and auditor endpoints (SDD section 9). Handlers stay thin."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, UploadFile

from app.core.auth import AdminOnly, ApplicantMe, AuditorOnly, OfficerOnly, OfficerOrAuditor
from app.core.db import Db
from app.core.enums import DocumentType, QueueType
from app.core.idempotency import Idem
from app.core.redis import rate_limit
from app.core.schemas import (
    AuditReviewRequest,
    CaseView,
    CreditReviewRequest,
    KycCompleteRequest,
    KycJoinView,
    KycSessionView,
    LedgerRetryView,
    MetricsView,
    QueueView,
    RevealRequest,
    RevealView,
    SignedUrl,
)
from app.entry.router import Adapters
from app.kyc import audit_review, cases, credit, metrics, queues, sessions
from app.ledger.outbox import requeue_failed
from app.verification.router import LimitedRoute

router = APIRouter(tags=["staff"], route_class=LimitedRoute)


@router.post("/me/kyc/join")
def join_kyc(me: ApplicantMe, db: Db, providers: Adapters, idem: Idem) -> KycJoinView:
    return idem.run(
        str(me.person.id), KycJoinView, lambda: sessions.join(db, me, providers), store=False
    )


@router.get("/staff/queues/{type}")
def get_queue(type: QueueType, staff: OfficerOrAuditor, db: Db) -> QueueView:
    return queues.get_queue(db, type, staff)


@router.get("/staff/applications/{application_id}")
def get_case(
    application_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> CaseView:
    return cases.case_view(db, application_id, staff, providers)


@router.post("/staff/applications/{application_id}/claim")
def claim_case(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> CaseView:
    def work() -> CaseView:
        cases.claim(db, application_id, staff)
        return cases.case_view(db, application_id, staff, providers)

    return idem.run(str(staff.user.id), CaseView, work)


@router.post("/staff/applications/{application_id}/release")
def release_case(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> CaseView:
    def work() -> CaseView:
        cases.release(db, application_id, staff)
        return cases.case_view(db, application_id, staff, providers)

    return idem.run(str(staff.user.id), CaseView, work)


@router.post("/staff/applications/{application_id}/checks/retry")
def retry_checks(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> CaseView:
    def work() -> CaseView:
        cases.retry(db, application_id, staff, providers)
        return cases.case_view(db, application_id, staff, providers)

    return idem.run(str(staff.user.id), CaseView, work)


@router.post("/staff/applications/{application_id}/credit-review")
def review_credit(
    application_id: uuid.UUID,
    body: CreditReviewRequest,
    staff: OfficerOnly,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> CaseView:
    def work() -> CaseView:
        credit.review(db, application_id, body, staff)
        return cases.case_view(db, application_id, staff, providers)

    return idem.run(str(staff.user.id), CaseView, work)


@router.post("/staff/applications/{application_id}/reveal")
def reveal_value(
    application_id: uuid.UUID, body: RevealRequest, staff: OfficerOnly, db: Db, idem: Idem
) -> RevealView:
    return idem.run(
        str(staff.user.id),
        RevealView,
        lambda: cases.reveal(db, application_id, body, staff),
        store=False,
    )


@router.get("/staff/documents/{document_id}/url")
def get_document_url(
    document_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> SignedUrl:
    return cases.document_url(db, document_id, providers)


@router.post("/staff/applications/{application_id}/kyc-sessions", status_code=201)
def start_kyc_session(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> KycSessionView:
    return idem.run(
        str(staff.user.id),
        KycSessionView,
        lambda: sessions.start(db, application_id, staff, providers),
        store=False,
    )


@router.get("/staff/kyc-sessions/{session_id}")
def get_kyc_session(
    session_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> KycSessionView:
    return sessions.get_session(db, session_id, staff, providers)


@router.post("/staff/kyc-sessions/{session_id}/captures")
def capture_kyc_evidence(
    session_id: uuid.UUID,
    type: Annotated[Literal[DocumentType.KYC_CUSTOMER_PHOTO, DocumentType.KYC_PAN_IMAGE], Form()],
    file: Annotated[UploadFile, File()],
    staff: OfficerOnly,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> KycSessionView:
    rate_limit("kyc-capture", 30, 60, str(staff.user.id))
    return idem.run(
        str(staff.user.id),
        KycSessionView,
        lambda: sessions.capture(db, session_id, type, file.file, staff, providers),
        store=False,
    )


@router.post("/staff/kyc-sessions/{session_id}/complete")
def complete_kyc_session(
    session_id: uuid.UUID,
    body: KycCompleteRequest,
    staff: OfficerOnly,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> KycSessionView:
    return idem.run(
        str(staff.user.id),
        KycSessionView,
        lambda: sessions.complete(db, session_id, body, staff, providers),
    )


@router.get("/staff/kyc-sessions/{session_id}/recording")
def get_recording_url(
    session_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> SignedUrl:
    return sessions.recording_url(db, session_id, providers)


@router.post("/staff/applications/{application_id}/audit-review")
def review_audit(
    application_id: uuid.UUID,
    body: AuditReviewRequest,
    staff: AuditorOnly,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> CaseView:
    def work() -> CaseView:
        audit_review.review(db, application_id, body, staff)
        return cases.case_view(db, application_id, staff, providers)

    return idem.run(str(staff.user.id), CaseView, work)


@router.post("/staff/ledger/retry")
def retry_ledger(staff: AdminOnly, db: Db, idem: Idem) -> LedgerRetryView:
    return idem.run(
        str(staff.user.id), LedgerRetryView, lambda: LedgerRetryView(requeued=requeue_failed(db))
    )


@router.get("/staff/metrics")
def get_metrics(staff: AdminOnly, db: Db, providers: Adapters) -> MetricsView:
    return metrics.get_metrics(db)
