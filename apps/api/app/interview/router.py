"""Interview endpoints (SDD section 7). Task T1-B replaces the 501s."""

import uuid

from fastapi import APIRouter, Depends

from app.core.auth import ApplicantMe, require_service_token
from app.core.db import Db
from app.core.errors import not_implemented
from app.core.idempotency import Idem
from app.core.schemas import (
    ApplicationView,
    InternalInterviewView,
    InterviewRequest,
    InterviewView,
    TurnRequest,
    TurnResponse,
)
from app.entry.router import Adapters

router = APIRouter(tags=["interview"])
internal_router = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_service_token)]
)


@router.post("/me/interviews", status_code=201)
def start_interview(
    body: InterviewRequest, me: ApplicantMe, db: Db, providers: Adapters, idem: Idem
) -> InterviewView:
    """Start, resume or switch between video and chat. Progress is kept."""
    raise not_implemented("T1-B")


@router.get("/me/interviews/current")
def get_current_interview(me: ApplicantMe, db: Db, providers: Adapters) -> InterviewView:
    raise not_implemented("T1-B")


@router.post("/me/interviews/{interview_id}/turns")
def send_turn(
    interview_id: uuid.UUID,
    body: TurnRequest,
    me: ApplicantMe,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> TurnResponse:
    raise not_implemented("T1-B")


@router.post("/me/interviews/{interview_id}/end")
def end_interview(
    interview_id: uuid.UUID, me: ApplicantMe, db: Db, providers: Adapters, idem: Idem
) -> InterviewView:
    raise not_implemented("T1-B")


@router.post("/me/fields/manual-entry")
def use_manual_entry(me: ApplicantMe, db: Db, providers: Adapters, idem: Idem) -> ApplicationView:
    """Go to the confirmation screen and type the missing answers (CON-03, INT-14)."""
    raise not_implemented("T1-B")


@internal_router.get("/interviews/{interview_id}")
def get_internal_interview(interview_id: uuid.UUID, db: Db) -> InternalInterviewView:
    raise not_implemented("T1-B")


@internal_router.post("/interviews/{interview_id}/turns")
def send_internal_turn(
    interview_id: uuid.UUID, body: TurnRequest, db: Db, providers: Adapters
) -> TurnResponse:
    raise not_implemented("T1-B")
