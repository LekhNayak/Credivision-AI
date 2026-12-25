"""Interview endpoints (SDD section 7)."""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI

from app.core.auth import ApplicantMe, require_service_token
from app.core.db import Db
from app.core.errors import not_found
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
from app.interview import engine, service
from app.providers.registry import get_providers


@asynccontextmanager
async def _check_adapters(_: FastAPI) -> AsyncIterator[None]:
    """A missing key stops the API at start-up, not at the first answer."""
    get_providers()
    yield


router = APIRouter(tags=["interview"], lifespan=_check_adapters)
internal_router = APIRouter(
    prefix="/internal", tags=["internal"], dependencies=[Depends(require_service_token)]
)


@router.post("/me/interviews", status_code=201)
def start_interview(
    body: InterviewRequest, me: ApplicantMe, db: Db, providers: Adapters, idem: Idem
) -> InterviewView:
    """Start, resume or switch between video and chat. Progress is kept."""
    # store=False: the reply holds a room token. Asking again with a new key just resumes.
    return idem.run(
        str(me.person.id),
        InterviewView,
        lambda: service.start(db, me, body.mode, providers),
        store=False,
    )


@router.get("/me/interviews/current")
def get_current_interview(me: ApplicantMe, db: Db, providers: Adapters) -> InterviewView:
    session = service.latest_session(db, me.application.id)
    if session is None:
        raise not_found()
    return service.interview_view(db, me, session, providers)


@router.post("/me/interviews/{interview_id}/turns")
def send_turn(
    interview_id: uuid.UUID,
    body: TurnRequest,
    me: ApplicantMe,
    db: Db,
    providers: Adapters,
    idem: Idem,
) -> TurnResponse:
    service.own_session(db, me, interview_id)
    # client_turn_id makes a turn repeatable (INT-13). idem.run would keep a transaction open
    # during the LLM call, so this request's own transaction ends here.
    db.commit()
    return engine.take_turn(interview_id, body, providers)


@router.post("/me/interviews/{interview_id}/end")
def end_interview(
    interview_id: uuid.UUID, me: ApplicantMe, db: Db, providers: Adapters, idem: Idem
) -> InterviewView:
    return idem.run(
        str(me.person.id), InterviewView, lambda: service.end(db, me, interview_id, providers)
    )


@router.post("/me/fields/manual-entry")
def use_manual_entry(me: ApplicantMe, db: Db, providers: Adapters, idem: Idem) -> ApplicationView:
    """Go to the confirmation screen and type the missing answers (CON-03, INT-14)."""
    return idem.run(
        str(me.person.id),
        ApplicationView,
        lambda: service.use_manual_entry(db, me, providers),
    )


@internal_router.get("/interviews/{interview_id}")
def get_internal_interview(interview_id: uuid.UUID, db: Db) -> InternalInterviewView:
    return service.internal_view(db, interview_id)


@internal_router.post("/interviews/{interview_id}/turns")
def send_internal_turn(
    interview_id: uuid.UUID, body: TurnRequest, db: Db, providers: Adapters
) -> TurnResponse:
    return engine.take_turn(interview_id, body, providers)
