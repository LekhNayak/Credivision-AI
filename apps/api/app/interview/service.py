"""Start, resume, switch, end and leave an interview (SDD 7.3, 7.5)."""

import logging
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import recordings
from app.core.auth import Me
from app.core.enums import (
    Flag,
    InterviewMode,
    InterviewStatus,
    Language,
    Purpose,
    Speaker,
    State,
)
from app.core.errors import invalid_transition, not_found, unavailable
from app.core.models import Application, InterviewSession, TranscriptTurn
from app.core.schemas import (
    ApplicationView,
    InternalInterviewView,
    InterviewView,
    LiveKitJoin,
    TurnView,
)
from app.core.states import Event
from app.core.transitions import transition
from app.entry.consent import require_consent
from app.entry.service import application_view
from app.interview.bank import say
from app.interview.engine import (
    Memory,
    add_turn,
    close,
    current_fields,
    lock_application,
    mark_manual,
    next_prompt,
    progress,
    prompt_text,
)
from app.providers.registry import Providers

log = logging.getLogger(__name__)
OPENING = {State.CONSENTED: Event.INTERVIEW_STARTED, State.CONFIRMING: Event.INTERVIEW_RESUMED}


def latest_session(db: Session, application_id: uuid.UUID) -> InterviewSession | None:
    return db.scalars(
        select(InterviewSession)
        .where(InterviewSession.application_id == application_id)
        .order_by(InterviewSession.started_at.desc())
        .limit(1)
    ).one_or_none()


def own_session(db: Session, me: Me, session_id: uuid.UUID) -> InterviewSession:
    session = db.get(InterviewSession, session_id)
    if session is None or session.application_id != me.application.id:
        raise not_found()  # SEC-01
    return session


def recording(session: InterviewSession) -> bool:
    return (
        session.status == InterviewStatus.ACTIVE
        and session.egress_id is not None
        and session.recording_sha256 is None
    )


# --- Views -----------------------------------------------------------------------------------


def _turns(db: Session, application_id: uuid.UUID) -> list[TranscriptTurn]:
    sessions = select(InterviewSession.id).where(InterviewSession.application_id == application_id)
    return list(
        db.scalars(
            select(TranscriptTurn)
            .where(TranscriptTurn.session_id.in_(sessions))
            .order_by(TranscriptTurn.seq)
        )
    )


def current_reply(
    db: Session, application: Application, session: InterviewSession
) -> tuple[str, str]:
    """What the agent says right now: the key and the text, in the current language."""
    language = application.language
    if session.status == InterviewStatus.HANDED_OFF:
        return "handoff", say("handoff", language)
    fields = current_fields(db, application.id)
    prompt = next_prompt(fields, Memory.model_validate(session.state_json))
    if session.status == InterviewStatus.ENDED or prompt is None:
        key = "stopped" if application.state == State.INTERVIEWING else "closing"
        return key, say(key, language)
    text = prompt_text(prompt, fields, language)
    said = [t for t in _turns(db, application.id) if t.speaker == Speaker.APPLICANT]
    if not any(t.session_id == session.id for t in said):  # INT-01: each session opens this way
        text = f"{say('greeting_back' if said else 'greeting', language)} {text}"
    return prompt.key, text


def interview_view(
    db: Session, me: Me, session: InterviewSession, providers: Providers
) -> InterviewView:
    key, text = current_reply(db, me.application, session)
    memory = Memory.model_validate(session.state_json)
    fields = current_fields(db, me.application.id)
    active = session.status == InterviewStatus.ACTIVE
    prompt = next_prompt(fields, memory) if active else None
    livekit: LiveKitJoin | None = None
    if active and session.room_name:
        livekit = providers.video.join(session.room_name, f"applicant-{me.person.id}", "Applicant")
    return InterviewView(
        id=session.id,
        mode=session.mode,
        status=session.status,
        language=me.application.language,
        current_field=prompt.field if prompt else None,
        reply_key=key,
        reply_text=text,
        progress=progress(fields, memory),
        turns=[TurnView.model_validate(turn) for turn in _turns(db, me.application.id)],
        livekit=livekit,
        recording=recording(session),
    )


def internal_view(db: Session, session_id: uuid.UUID) -> InternalInterviewView:
    session = db.get(InterviewSession, session_id)
    if session is None:
        raise not_found()
    application = db.get_one(Application, session.application_id)
    key, text = current_reply(db, application, session)
    return InternalInterviewView(
        id=session.id,
        status=session.status,
        language=Language(application.language),
        reply_key=key,
        reply_text=text,
        recording=recording(session),
    )


# --- Actions ---------------------------------------------------------------------------------


def start(db: Session, me: Me, mode: InterviewMode, providers: Providers) -> InterviewView:
    """One session is one way of talking: a chat, or one room with its recording.

    Switching or coming back after an end opens a new session with the same progress.
    """
    application = lock_application(db, me.application.id)
    if application.state not in (*OPENING, State.INTERVIEWING):
        raise invalid_transition(application.state.value, Event.INTERVIEW_STARTED.value)
    require_consent(db, application.id, Purpose.AI_INTERVIEW)
    if mode == InterviewMode.VIDEO:
        require_consent(db, application.id, Purpose.VIDEO_RECORDING)  # VOI-09
    previous = latest_session(db, application.id)
    if previous and previous.status == InterviewStatus.ACTIVE:
        # A dropped call ends its recording, and then a new room is needed.
        if previous.mode == mode and previous.recording_sha256 is None:
            return interview_view(db, me, previous, providers)
        leave(db, previous, providers)
    if application.state in OPENING:
        transition(db, application, OPENING[application.state], me.actor)
    application.set_flag(Flag.HUMAN_REQUESTED, False)
    memory = Memory.model_validate(previous.state_json) if previous else Memory()
    fields = current_fields(db, application.id)
    memory.changing = next_prompt(fields, memory) is None
    prompt = next_prompt(fields, memory)
    session = InterviewSession(
        id=uuid.uuid4(),
        application_id=application.id,
        mode=mode,
        state_json=memory.model_dump(),
        current_field=prompt.field if prompt else None,
    )
    if mode == InterviewMode.VIDEO:
        session.room_name = f"interview-{session.id}"
        try:
            recordings.start(session, providers)
        except Exception as error:  # VOI-08: the whole step is undone, and the web app offers chat
            log.warning("video not started", extra={"data": {"error": type(error).__name__}})
            raise unavailable("Video is not available right now. You can use chat.") from None
    db.add(session)
    db.flush()
    _, text = current_reply(db, application, session)
    add_turn(db, session, Speaker.AGENT, text, application.language)
    return interview_view(db, me, session, providers)


def leave(db: Session, session: InterviewSession, providers: Providers) -> None:
    """End a session from outside the call, so the room has to be closed as well."""
    close(db, session, InterviewStatus.ENDED, providers)
    if session.room_name:
        try:
            providers.video.close_room(session.room_name)
        except Exception as error:  # already empty, or LiveKit is down
            log.warning("room not closed", extra={"data": {"error": type(error).__name__}})


def end(db: Session, me: Me, session_id: uuid.UUID, providers: Providers) -> InterviewView:
    lock_application(db, me.application.id)
    session = own_session(db, me, session_id)
    if session.status == InterviewStatus.ACTIVE:
        leave(db, session, providers)
    return interview_view(db, me, session, providers)


def use_manual_entry(db: Session, me: Me, providers: Providers) -> ApplicationView:
    """CON-03, INT-14: skip the rest of the interview and type the answers."""
    application = lock_application(db, me.application.id)
    require_consent(db, application.id, Purpose.DATA_PROCESSING)
    if application.state == State.CONSENTED:
        transition(db, application, Event.INTERVIEW_STARTED, me.actor)
    transition(db, application, Event.FIELDS_COLLECTED, me.actor)
    session = latest_session(db, application.id)
    if session and session.status == InterviewStatus.ACTIVE:
        leave(db, session, providers)
    application.set_flag(Flag.HUMAN_REQUESTED, False)
    mark_manual(db, application)
    return application_view(db, me)
