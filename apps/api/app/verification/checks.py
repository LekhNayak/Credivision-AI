"""Ask the providers, compare the documents and sum it up for the decision (SDD 8.4)."""

import base64
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import today_ist
from app.core.crypto import decrypt
from app.core.enums import (
    AuditEventType,
    CheckStatus,
    CheckType,
    DocumentType,
    PersonRole,
    ProviderOutcome,
    Purpose,
)
from app.core.interfaces import (
    BureauResult,
    CheckResults,
    DigiLockerResult,
    PanResult,
    ProviderRef,
    ProviderResult,
    ProviderTimeout,
)
from app.core.models import Application, AuditEvent, Person
from app.core.states import Event
from app.entry.consent import has_consent_from
from app.entry.service import latest_snapshot, person_of
from app.providers.registry import Providers
from app.verification.matching import match_exact, match_name, match_text
from app.verification.records import latest_document, record_check

log = logging.getLogger(__name__)
RETRY_WAITS = (0.5, 1.0)  # seconds before the second and third attempt (MOC-04)
sleep = time.sleep  # tests replace this
# From best to worst. Everything after OK needs an officer.
SEVERITY = [
    CheckStatus.OK,
    CheckStatus.NOT_RUN,
    CheckStatus.UNAVAILABLE,
    CheckStatus.REVIEW,
    CheckStatus.NOT_FOUND,
    CheckStatus.MISMATCH,
]
type Answers = dict[str, Any]


def worst(statuses: list[CheckStatus]) -> CheckStatus:
    return max(statuses, key=SEVERITY.index)


def run_checks(db: Session, application: Application, providers: Providers) -> CheckResults:
    """Run every check and return the summary. An officer's retry runs all of them again.

    Repeating all is safe because the providers are simulated and free, and it means the summary
    never mixes old and new answers. Earlier rows stay as history.
    """
    snapshot = latest_snapshot(db, application.id)
    if snapshot is None:
        raise ValueError("Checks need confirmed answers")
    answers = snapshot.fields_json
    subjects = [
        _subject(db, application, PersonRole.APPLICANT, answers["applicant_name"]),
        _subject(db, application, PersonRole.COAPPLICANT, answers["coapplicant_name"]),
    ]
    identity = [status for who in subjects for status in _check_identity(db, who, providers)]
    bureau_status, bureau = _check_bureau(db, subjects[1], providers)
    income = _check_income(db, subjects[1], providers)
    cards, letter = _match_documents(db, subjects, answers)
    return CheckResults(
        as_of=today_ist(),
        # A PAN card that disagrees is a PAN problem. DOCUMENT_MISMATCH is about admission and
        # fees only (SDD 10.2).
        pan=worst([*identity, *cards]),
        documents=letter,
        bureau=bureau_status,
        bureau_score=bureau.score if bureau else None,
        bureau_obligations_monthly_paise=bureau.obligations_monthly_paise if bureau else None,
        income=CheckStatus.UNAVAILABLE if income is None else CheckStatus.OK,
        verified_income_monthly_paise=income,
    )


# --- Providers -------------------------------------------------------------------------------


@dataclass(frozen=True)
class Subject:
    """One person whose data is checked, using the confirmed name (CNF-04)."""

    application: Application
    role: PersonRole
    person: Person | None
    ref: ProviderRef | None


def _subject(db: Session, application: Application, role: PersonRole, name: str) -> Subject:
    person = person_of(db, application, role)
    ref = None
    if person and person.pan_enc:
        ref = ProviderRef(
            scenario_id=application.scenario_id,
            role=role,
            pan=person.pan_enc,
            full_name=name,
            dob=person.dob,
        )
    return Subject(application, role, person, ref)


def _blocked(db: Session, who: Subject, purpose: Purpose) -> str | None:
    allowed = who.person is not None and has_consent_from(db, who.person, purpose)
    return None if allowed else "NO_CONSENT"


def _check_identity(db: Session, who: Subject, providers: Providers) -> list[CheckStatus]:
    blocked = _blocked(db, who, Purpose.DATA_PROCESSING)
    pan, pan_result = _ask(providers.pan.fetch, who.ref, blocked)
    locker, locker_result = _ask(providers.digilocker.fetch, who.ref, blocked)
    statuses = [
        _identity_status(pan, pan.dob_match if pan else None),
        _identity_status(locker),
    ]
    app, role = who.application, who.role
    record_check(db, app, CheckType.PAN, role, providers.pan, statuses[0], pan_result)
    record_check(
        db, app, CheckType.DIGILOCKER, role, providers.digilocker, statuses[1], locker_result
    )
    return statuses


def _identity_status(
    found: PanResult | DigiLockerResult | None, dob_match: bool | None = None
) -> CheckStatus:
    if found is None:
        return CheckStatus.UNAVAILABLE
    if found.name_match is False or dob_match is False:
        return CheckStatus.MISMATCH
    return CheckStatus(found.outcome.value)


def _check_bureau(
    db: Session, who: Subject, providers: Providers
) -> tuple[CheckStatus, BureauResult | None]:
    """The bureau's answer, or None when it can't be used."""
    provider = providers.bureau
    found, result = _ask(provider.fetch, who.ref, _blocked(db, who, Purpose.BUREAU_CHECK))
    if found and found.outcome == ProviderOutcome.MISMATCH:
        found = None  # someone else's record is no record
    if found is None:
        status = CheckStatus.UNAVAILABLE
    elif found.outcome == ProviderOutcome.OK and found.score is not None:
        status = CheckStatus.OK
    else:
        status = CheckStatus.NOT_FOUND  # no credit history
    record_check(db, who.application, CheckType.BUREAU, who.role, provider, status, result)
    return status, found


def _check_income(db: Session, who: Subject, providers: Providers) -> int | None:
    """Verified monthly income, or None when it can't be verified."""
    provider = providers.account_aggregator
    blocked = _blocked(db, who, Purpose.ACCOUNT_AGGREGATOR) or _link_declined(db, who.application)
    found, result = _ask(provider.fetch, who.ref, blocked)
    income = found.income_monthly_paise if found and found.outcome == ProviderOutcome.OK else None
    status = CheckStatus.UNAVAILABLE if income is None else CheckStatus.OK
    record_check(
        db, who.application, CheckType.ACCOUNT_AGGREGATOR, who.role, provider, status, result
    )
    return income


def _link_declined(db: Session, application: Application) -> str | None:
    """The co-applicant's answer is in the audit event that started the checks."""
    payload = db.scalars(
        select(AuditEvent.payload_json).where(
            AuditEvent.application_id == application.id,
            AuditEvent.event_type == AuditEventType.STATE_CHANGED,
            AuditEvent.payload_json["event"].astext == Event.COAPPLICANT_COMPLETED.value,
        )
    ).first()
    declined = payload is not None and payload.get("income_link_approved") is False
    return "LINK_DECLINED" if declined else None


def _ask[R: ProviderResult](
    fetch: Callable[[ProviderRef], R], ref: ProviderRef | None, blocked: str | None
) -> tuple[R | None, Answers]:
    """The answer and what to store. No answer after three tries is "unavailable" (MOC-04)."""
    if blocked or ref is None:
        return None, {"simulated": True, "reason": blocked or "NO_DETAILS"}
    reason = ""
    for wait in (0.0, *RETRY_WAITS):
        if wait:
            sleep(wait)
        try:
            found = fetch(ref)
        except ProviderTimeout:
            reason = ProviderOutcome.TIMEOUT.value
        except Exception as error:  # even a bug in an adapter must not block or decline a case
            log.warning("provider failed", extra={"data": {"error": type(error).__name__}})
            reason = ProviderOutcome.ERROR.value
        else:
            if found.outcome not in (ProviderOutcome.TIMEOUT, ProviderOutcome.ERROR):
                return found, found.model_dump(mode="json")
            reason = found.outcome.value
    return None, {"simulated": True, "reason": reason, "attempts": len(RETRY_WAITS) + 1}


# --- Documents -------------------------------------------------------------------------------


def _match_documents(
    db: Session, subjects: list[Subject], answers: Answers
) -> tuple[list[CheckStatus], CheckStatus]:
    """Results for the PAN cards, which prove identity, and for the admission letter."""
    cards: list[CheckStatus] = []
    letter = CheckStatus.REVIEW
    for who in subjects:
        card = _extracted(db, who.person, DocumentType.PAN_CARD)
        compared = {"pan_card": _match_card(card, who, answers)}
        cards.append(worst(list(compared["pan_card"].values())))
        readers = [card.get("reader")]
        if who.role == PersonRole.APPLICANT:
            read = _extracted(db, who.person, DocumentType.ADMISSION_LETTER)
            compared["admission_letter"] = _match_letter(read, answers)
            letter = worst(list(compared["admission_letter"].values()))
            readers.append(read.get("reader"))
        status = worst([status for part in compared.values() for status in part.values()])
        simulated = any(str(reader).startswith("fake") for reader in readers)
        record_check(
            db,
            who.application,
            CheckType.DOCUMENT_MATCH,
            who.role,
            None,
            status,
            {"simulated": simulated, **compared},
        )
    return cards, letter


def _extracted(db: Session, person: Person | None, kind: DocumentType) -> Answers:
    row = latest_document(db, person.id, kind) if person else None
    return row.extracted_json if row else {}


def _match_card(card: Answers, who: Subject, answers: Answers) -> dict[str, CheckStatus]:
    printed = card.get("pan_enc")
    pan = decrypt(base64.b64decode(printed), "pan") if printed else None
    result = {
        "name": match_name(answers[f"{who.role.value.lower()}_name"], card.get("name")),
        "pan": match_exact(who.ref.pan if who.ref else None, pan),
    }
    if who.role == PersonRole.APPLICANT:  # nobody asks for the co-applicant's date of birth (7.1)
        result["dob"] = match_exact(answers["applicant_dob"], card.get("dob"))
    return result


def _match_letter(letter: Answers, answers: Answers) -> dict[str, CheckStatus]:
    return {
        "name": match_name(answers["applicant_name"], letter.get("name")),
        "institution": match_text(answers["institution_name"], letter.get("institution")),
        "course": match_text(answers["course_name"], letter.get("course")),
        "fee": match_exact(answers["course_cost_paise"], letter.get("fee_paise")),
    }
