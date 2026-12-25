"""The interview state machine (SDD 7.2). Voice and chat both use take_turn().

The database row is the state: the newest version of each field, and a few counters in
interview_sessions.state_json. The question to ask next is always worked out from those.
"""

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from typing import NamedTuple

from pydantic import BaseModel
from redis.exceptions import LockError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core import recordings
from app.core.auth import Actor
from app.core.clock import now
from app.core.db import session_factory
from app.core.enums import (
    ActorType,
    AuditEventType,
    FieldSource,
    FieldStatus,
    Flag,
    Intent,
    InterviewMode,
    InterviewStatus,
    Language,
    PersonRole,
    Purpose,
    Speaker,
    State,
)
from app.core.errors import conflict, not_found
from app.core.interfaces import ExtractionContext, ExtractionResult, LLMProvider, PriorTurn
from app.core.models import Application, FieldValue, InterviewSession, TranscriptTurn
from app.core.redis import prefixed, rate_limit, redis_client
from app.core.schemas import Progress, TurnRequest, TurnResponse
from app.core.states import Event
from app.core.transitions import transition
from app.entry.consent import has_consent, require_consent
from app.entry.service import person_of
from app.interview import phrases
from app.interview.bank import rupees, say
from app.interview.judge import judge
from app.interview.text import redact, tidy
from app.products import load_product
from app.providers.registry import Providers

log = logging.getLogger(__name__)

LLM_SECONDS = 8  # INT-14: for one attempt. There is one retry
CLARIFICATIONS = 2  # INT-07
TURNS_PER_MINUTE = 30
READ_BACK = (
    "requested_amount_paise",
    "coapplicant_income_monthly_paise",
    "coapplicant_obligations_monthly_paise",
)
ANSWERED = {FieldStatus.CANDIDATE, FieldStatus.CONFIRMED, FieldStatus.MANUAL}
CHANGE = "change"  # stands in for a field while the applicant picks an answer to correct
_pool = ThreadPoolExecutor(32, thread_name_prefix="llm")


class Memory(BaseModel):
    """interview_sessions.state_json"""

    failures: dict[str, int] = {}  # unclear answers in a row, by field
    read_back: list[str] = []  # saved amounts that still need a yes
    changing: bool = False  # everything was answered, and the applicant came back to correct it


class Prompt(NamedTuple):
    key: str  # a question bank key
    field: str | None


# --- Fields ----------------------------------------------------------------------------------


def current_fields(db: Session, application_id: uuid.UUID) -> dict[str, FieldValue]:
    """The newest version of each field."""
    rows = db.scalars(
        select(FieldValue)
        .where(FieldValue.application_id == application_id)
        .order_by(FieldValue.version)
    )
    return {row.field_key: row for row in rows}


def _save(
    db: Session,
    application: Application,
    key: str,
    status: FieldStatus,
    *,
    value: str | int | None = None,
    turn: TranscriptTurn | None = None,
    quote: str | None = None,
    confidence: float | None = None,
) -> None:
    """Add a version. Old versions stay (INT-08)."""
    latest = db.scalar(
        select(func.max(FieldValue.version)).where(
            FieldValue.application_id == application.id, FieldValue.field_key == key
        )
    )
    db.add(
        FieldValue(
            application_id=application.id,
            field_key=key,
            value_json={"value": value},
            status=status,
            source=FieldSource.INTERVIEW,
            source_turn_id=turn.id if turn else None,
            evidence_quote=quote,
            confidence=confidence,
            version=(latest or 0) + 1,
        )
    )
    db.flush()


def open_fields(fields: dict[str, FieldValue]) -> list[str]:
    """Fields without an answer, in the order they are asked."""
    return [
        field.key
        for field in load_product().fields
        if field.key not in fields or fields[field.key].status not in ANSWERED
    ]


def mark_manual(db: Session, application: Application) -> None:
    for key in open_fields(current_fields(db, application.id)):
        _save(db, application, key, FieldStatus.MANUAL)


# --- What to say -----------------------------------------------------------------------------


def unsettled(fields: dict[str, FieldValue], memory: Memory) -> list[str]:
    """Open fields that had an unclear answer. They are settled before new questions."""
    return [k for k in open_fields(fields) if k in fields or memory.failures.get(k)]


def next_prompt(fields: dict[str, FieldValue], memory: Memory) -> Prompt | None:
    """The next thing to say, or None when everything has an answer."""
    if memory.read_back:
        return Prompt(f"readback.{memory.read_back[0]}", memory.read_back[0])
    if unclear := unsettled(fields, memory):
        return Prompt(f"clarify.{unclear[0]}", unclear[0])
    if waiting := open_fields(fields):
        return Prompt(f"ask.{waiting[0]}", waiting[0])
    return Prompt("ask.change", None) if memory.changing else None


def prompt_text(prompt: Prompt, fields: dict[str, FieldValue], language: Language) -> str:
    if prompt.key.startswith("readback.") and prompt.field:
        amount = rupees(fields[prompt.field].value_json["value"])
        return say(prompt.key, language, amount=amount)
    return say(prompt.key, language)


def progress(fields: dict[str, FieldValue], memory: Memory) -> Progress:
    """An amount counts once the applicant has said yes to it."""
    total = len(load_product().fields)
    return Progress(completed=total - len(open_fields(fields)) - len(memory.read_back), total=total)


# --- Sessions --------------------------------------------------------------------------------


def next_seq(db: Session, application_id: uuid.UUID) -> int:
    """Turns are numbered across sessions, so a resumed conversation reads in order."""
    sessions = select(InterviewSession.id).where(InterviewSession.application_id == application_id)
    last = db.scalar(
        select(func.max(TranscriptTurn.seq)).where(TranscriptTurn.session_id.in_(sessions))
    )
    return (last or 0) + 1


def add_turn(
    db: Session,
    session: InterviewSession,
    speaker: Speaker,
    text: str,
    language: Language,
    client_turn_id: str | None = None,
) -> TranscriptTurn:
    turn = TranscriptTurn(
        session_id=session.id,
        seq=next_seq(db, session.application_id),
        client_turn_id=client_turn_id,
        speaker=speaker,
        text=text,
        language=language,
    )
    db.add(turn)
    db.flush()
    return turn


def close(
    db: Session, session: InterviewSession, status: InterviewStatus, providers: Providers
) -> None:
    """End a session and its recording. A LiveKit problem never keeps the applicant waiting."""
    session.status = status
    session.ended_at = now()
    try:
        recordings.stop(db, session, providers)
    except Exception as error:
        log.warning("recording not stopped", extra={"data": {"error": type(error).__name__}})


def lock_application(db: Session, application_id: uuid.UUID) -> Application:
    """Everything that changes an interview takes this lock first."""
    return db.scalars(
        select(Application)
        .where(Application.id == application_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


# --- One turn --------------------------------------------------------------------------------


class _Saved(NamedTuple):
    turn_id: uuid.UUID
    text: str
    said_yes: bool | None  # a clear yes or no to a read-back
    context: ExtractionContext


def take_turn(session_id: uuid.UUID, body: TurnRequest, providers: Providers) -> TurnResponse:
    """Save the words, extract answers, then reply.

    The two database steps are separate transactions, so nothing is locked while the LLM works.
    A Redis lock puts turns of the same session in order.
    """
    rate_limit("turn", TURNS_PER_MINUTE, 60, str(session_id))
    lock = redis_client().lock(prefixed(f"turn:{session_id}"), timeout=3 * LLM_SECONDS + 6)
    if not lock.acquire(blocking_timeout=2 * LLM_SECONDS + 2):
        raise conflict("TURN_IN_PROGRESS", "The last answer is still being processed.")
    try:
        saved = _save_turn(session_id, body, providers)
        if isinstance(saved, TurnResponse):
            return saved
        result: ExtractionResult | None = ExtractionResult(intent=Intent.ANSWER)
        if phrases.intent(saved.text) == Intent.HUMAN_REQUEST:  # works without the LLM too
            result = ExtractionResult(intent=Intent.HUMAN_REQUEST)
        elif saved.said_yes is None:
            result = _extract(providers.llm, saved.text, saved.context)
        return _reply(session_id, saved, result, providers)
    finally:
        with suppress(LockError):  # it expired, and the row locks still keep the data safe
            lock.release()


def _save_turn(
    session_id: uuid.UUID, body: TurnRequest, providers: Providers
) -> _Saved | TurnResponse:
    with session_factory().begin() as db:
        found = db.get(InterviewSession, session_id)
        if found is None:
            raise not_found()
        application = lock_application(db, found.application_id)
        session = db.get_one(InterviewSession, session_id, populate_existing=True)
        turn = db.scalars(
            select(TranscriptTurn).where(
                TranscriptTurn.session_id == session_id,
                TranscriptTurn.client_turn_id == body.client_turn_id,
            )
        ).one_or_none()
        if turn and turn.response_json:
            return TurnResponse.model_validate(turn.response_json)  # INT-13
        _require_active(application, session)
        lost = _lost_consent(db, session)
        if lost is None:
            turn = turn or add_turn(
                db,
                session,
                Speaker.APPLICANT,
                tidy(redact(body.text)),
                body.language,
                body.client_turn_id,
            )
            fields = current_fields(db, application.id)
            memory = Memory.model_validate(session.state_json)
            prompt = next_prompt(fields, memory)
            return _Saved(
                turn_id=turn.id,
                text=turn.text,
                said_yes=phrases.yes_or_no(turn.text) if memory.read_back else None,
                context=ExtractionContext(
                    language=body.language,
                    current_field=prompt.field if prompt else None,
                    last_turns=_last_turns(db, application.id, turn.seq),
                    confirmed_values={
                        key: row.value_json["value"]
                        for key, row in fields.items()
                        if row.status in (FieldStatus.CANDIDATE, FieldStatus.CONFIRMED)
                    },
                ),
            )
        close(db, session, InterviewStatus.ENDED, providers)  # CON-05: commit this, then refuse
    with session_factory()() as db:
        require_consent(db, application.id, lost)
    raise AssertionError("unreachable: the consent is missing")


def _require_active(application: Application, session: InterviewSession) -> None:
    if session.status != InterviewStatus.ACTIVE or application.state != State.INTERVIEWING:
        raise conflict("INTERVIEW_ENDED", "This interview has ended. Start again to continue.")


def _lost_consent(db: Session, session: InterviewSession) -> Purpose | None:
    needed = [Purpose.AI_INTERVIEW]
    if session.mode == InterviewMode.VIDEO:
        needed.append(Purpose.VIDEO_RECORDING)
    return next((p for p in needed if not has_consent(db, session.application_id, p)), None)


def _last_turns(db: Session, application_id: uuid.UUID, before: int) -> list[PriorTurn]:
    """INT-15: only the two turns before this one."""
    sessions = select(InterviewSession.id).where(InterviewSession.application_id == application_id)
    rows = db.scalars(
        select(TranscriptTurn)
        .where(TranscriptTurn.session_id.in_(sessions), TranscriptTurn.seq < before)
        .order_by(TranscriptTurn.seq.desc())
        .limit(2)
    ).all()
    return [PriorTurn(speaker=row.speaker, text=row.text) for row in reversed(rows)]


def _extract(llm: LLMProvider, text: str, context: ExtractionContext) -> ExtractionResult | None:
    """INT-14: one retry, then None. The time limit holds for any provider."""
    for _ in range(2):
        try:
            return _pool.submit(llm.extract, text, context).result(timeout=LLM_SECONDS)
        except Exception as error:
            # The type only: a provider's message may repeat the applicant's words (SEC-04).
            log.warning("extraction failed", extra={"data": {"error": type(error).__name__}})
    return None


def _reply(
    session_id: uuid.UUID, saved: _Saved, result: ExtractionResult | None, providers: Providers
) -> TurnResponse:
    with session_factory().begin() as db:
        found = db.get_one(InterviewSession, session_id)
        application = lock_application(db, found.application_id)
        session = db.get_one(InterviewSession, session_id, populate_existing=True)
        turn = db.get_one(TranscriptTurn, saved.turn_id)
        if turn.response_json:
            return TurnResponse.model_validate(turn.response_json)
        _require_active(application, session)
        response = _Step(db, application, session, turn, providers).run(saved.said_yes, result)
        add_turn(db, session, Speaker.AGENT, response.reply_text, response.reply_language)
        turn.response_json = response.model_dump(mode="json")
        return response


class _Step:
    """Applies one understood turn inside one transaction."""

    def __init__(
        self,
        db: Session,
        application: Application,
        session: InterviewSession,
        turn: TranscriptTurn,
        providers: Providers,
    ) -> None:
        self.db, self.application, self.session = db, application, session
        self.turn, self.providers = turn, providers
        self.memory = Memory.model_validate(session.state_json)
        self.accepted: list[str] = []
        self.unclear: list[str] = []
        self.before: list[str] = []  # what to say before the next question
        person = person_of(db, application, PersonRole.APPLICANT)
        self.actor = Actor(ActorType.APPLICANT, str(person.id) if person else None)

    def run(self, said_yes: bool | None, result: ExtractionResult | None) -> TurnResponse:
        if result is None:
            return self._respond("error.extraction")
        if said_yes is not None:
            self._answer_read_back(said_yes)
        else:
            self._save_candidates(result)
            if result.intent == Intent.HUMAN_REQUEST:
                return self._hand_off()
            if result.intent == Intent.STOP:
                close(self.db, self.session, InterviewStatus.ENDED, self.providers)
                return self._respond("stopped")
            self._check_progress(result.intent)
        return self._continue()

    def _answer_read_back(self, yes: bool) -> None:
        key = self.memory.read_back[0]
        if yes:
            self.memory.read_back.remove(key)
            self.memory.failures.pop(key, None)
        else:
            self._ask_again(key)

    def _save_candidates(self, result: ExtractionResult) -> None:
        fields = current_fields(self.db, self.application.id)
        asked = next_prompt(fields, self.memory)
        values: dict[str, set[str | int]] = {}
        best = {}
        for candidate in result.candidates:
            row = fields.get(candidate.field_key)
            judged = judge(self.turn.text, candidate)
            asked_now = asked is not None and asked.field == candidate.field_key
            if row and row.status in ANSWERED and not asked_now:
                # INT-08: an earlier answer changes only when the applicant corrects it. A field
                # left for typing may still be answered, but it isn't asked about again.
                left = row.status == FieldStatus.MANUAL and judged.verdict == "OK"
                if not left and result.intent != Intent.CORRECTION:
                    continue
            if judged.verdict == "UNCLEAR":
                self.unclear.append(candidate.field_key)
            elif judged.value is not None:
                values.setdefault(candidate.field_key, set()).add(judged.value)
                best[candidate.field_key] = candidate
        self.unclear += [key for key, found in values.items() if len(found) > 1]
        self.unclear = list(dict.fromkeys(self.unclear))
        for key, found in values.items():
            if key not in self.unclear:
                self._accept(key, found.pop(), best[key].evidence_quote, best[key].confidence)
        for key in self.unclear:
            self._ask_again(key)

    def _accept(self, key: str, value: str | int, quote: str, confidence: float) -> None:
        _save(
            self.db,
            self.application,
            key,
            FieldStatus.CANDIDATE,
            value=value,
            turn=self.turn,
            quote=tidy(quote),
            confidence=confidence,
        )
        self.accepted.append(key)
        self.memory.changing = False
        if key not in READ_BACK:
            self.memory.failures.pop(key, None)
        elif key not in self.memory.read_back:
            self.memory.read_back.append(key)

    def _ask_again(self, key: str) -> None:
        """The answer can't be trusted, so it no longer counts."""
        if key in self.memory.read_back:
            self.memory.read_back.remove(key)
        self.memory.changing = False
        if not self._fail(key):
            _save(self.db, self.application, key, FieldStatus.NEEDS_CLARIFICATION, turn=self.turn)

    def _fail(self, key: str) -> bool:
        """Count an unclear answer. After two clarifications, leave the field for typing."""
        self.memory.failures[key] = self.memory.failures.get(key, 0) + 1
        if self.memory.failures[key] <= CLARIFICATIONS:
            return False
        del self.memory.failures[key]
        if key == CHANGE:
            self.memory.changing = False
            return True
        if key in self.memory.read_back:
            self.memory.read_back.remove(key)
        _save(self.db, self.application, key, FieldStatus.MANUAL, turn=self.turn)
        self.before.append("moved_on")
        return True

    def _check_progress(self, intent: Intent) -> None:
        if intent == Intent.QUESTION:
            self.before.append(f"faq.{phrases.faq_topic(self.turn.text) or 'none'}")
        elif intent != Intent.REPEAT and not self.accepted and not self.unclear:
            if self.memory.changing and phrases.is_done(self.turn.text):
                self.memory.changing = False
                return
            prompt = next_prompt(current_fields(self.db, self.application.id), self.memory)
            waiting_for_yes = bool(self.memory.read_back)
            if prompt and not self._fail(prompt.field or CHANGE) and waiting_for_yes:
                self.before.append("yes_or_no")

    def _hand_off(self) -> TurnResponse:
        close(self.db, self.session, InterviewStatus.HANDED_OFF, self.providers)
        self.application.set_flag(Flag.HUMAN_REQUESTED)
        append_event(
            self.db,
            self.application.id,
            AuditEventType.INTERVIEW_HANDED_OFF,
            self.actor,
            {"session_id": str(self.session.id)},
        )
        return self._respond("handoff")

    def _continue(self) -> TurnResponse:
        if next_prompt(current_fields(self.db, self.application.id), self.memory) is None:
            transition(self.db, self.application, Event.FIELDS_COLLECTED, self.actor)
            close(self.db, self.session, InterviewStatus.ENDED, self.providers)
            return self._respond("closing")
        return self._respond(None)

    def _respond(self, only: str | None) -> TurnResponse:
        """`only` is a reply that isn't followed by the next question."""
        fields = current_fields(self.db, self.application.id)
        language = self.application.language
        prompt = next_prompt(fields, self.memory)
        self.session.state_json = self.memory.model_dump()
        self.session.current_field = prompt.field if prompt else None
        parts = [say(key, language) for key in self.before]
        if only:
            parts.append(say(only, language))
        elif prompt:
            parts.append(prompt_text(prompt, fields, language))
        return TurnResponse(
            reply_key=only or (prompt.key if prompt else "closing"),
            reply_text=" ".join(parts),
            reply_language=language,
            accepted_fields=self.accepted,
            needs_clarification=unsettled(fields, self.memory),
            progress=progress(fields, self.memory),
            done=only == "closing",
            handoff=only == "handoff",
        )
