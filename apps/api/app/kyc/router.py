"""Officer, KYC and auditor endpoints (SDD section 9). Task T1-F replaces the 501s."""

import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, UploadFile

from app.core.auth import AdminOnly, ApplicantMe, AuditorOnly, OfficerOnly, OfficerOrAuditor
from app.core.db import Db
from app.core.enums import DocumentType, QueueType
from app.core.errors import not_implemented
from app.core.idempotency import Idem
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
from app.ledger.outbox import requeue_failed

router = APIRouter(tags=["staff"])


@router.post("/me/kyc/join")
def join_kyc(me: ApplicantMe, db: Db, providers: Adapters, idem: Idem) -> KycJoinView:
    raise not_implemented("T1-F")


@router.get("/staff/queues/{type}")
def get_queue(type: QueueType, staff: OfficerOrAuditor, db: Db) -> QueueView:
    raise not_implemented("T1-F")


@router.get("/staff/applications/{application_id}")
def get_case(
    application_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> CaseView:
    raise not_implemented("T1-F")


@router.post("/staff/applications/{application_id}/claim")
def claim_case(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> CaseView:
    raise not_implemented("T1-F")


@router.post("/staff/applications/{application_id}/release")
def release_case(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> CaseView:
    raise not_implemented("T1-F")


@router.post("/staff/applications/{application_id}/checks/retry")
def retry_checks(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> CaseView:
    raise not_implemented("T1-F")


@router.post("/staff/applications/{application_id}/credit-review")
def review_credit(
    application_id: uuid.UUID,
    body: CreditReviewRequest,
    staff: OfficerOnly,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> CaseView:
    raise not_implemented("T1-F")


@router.post("/staff/applications/{application_id}/reveal")
def reveal_value(
    application_id: uuid.UUID, body: RevealRequest, staff: OfficerOnly, db: Db, idem: Idem
) -> RevealView:
    raise not_implemented("T1-F")


@router.get("/staff/documents/{document_id}/url")
def get_document_url(
    document_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> SignedUrl:
    raise not_implemented("T1-F")


@router.post("/staff/applications/{application_id}/kyc-sessions", status_code=201)
def start_kyc_session(
    application_id: uuid.UUID, staff: OfficerOnly, db: Db, providers: Adapters, idem: Idem
) -> KycSessionView:
    raise not_implemented("T1-F")


@router.get("/staff/kyc-sessions/{session_id}")
def get_kyc_session(
    session_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> KycSessionView:
    raise not_implemented("T1-F")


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
    raise not_implemented("T1-F")


@router.post("/staff/kyc-sessions/{session_id}/complete")
def complete_kyc_session(
    session_id: uuid.UUID,
    body: KycCompleteRequest,
    staff: OfficerOnly,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> KycSessionView:
    raise not_implemented("T1-F")


@router.get("/staff/kyc-sessions/{session_id}/recording")
def get_recording_url(
    session_id: uuid.UUID, staff: OfficerOrAuditor, db: Db, providers: Adapters
) -> SignedUrl:
    raise not_implemented("T1-F")


@router.post("/staff/applications/{application_id}/audit-review")
def review_audit(
    application_id: uuid.UUID,
    body: AuditReviewRequest,
    staff: AuditorOnly,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> CaseView:
    raise not_implemented("T1-F")


@router.post("/staff/ledger/retry")
def retry_ledger(staff: AdminOnly, db: Db, idem: Idem) -> LedgerRetryView:
    return idem.run(
        str(staff.user.id), LedgerRetryView, lambda: LedgerRetryView(requeued=requeue_failed(db))
    )


@router.get("/staff/metrics")
def get_metrics(staff: AdminOnly, db: Db, providers: Adapters) -> MetricsView:
    raise not_implemented("T1-F")
