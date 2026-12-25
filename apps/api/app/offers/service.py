"""Offers and simulated loans (SDD section 11). T1-F calls `issue_offer`.

Day counts use Asia/Kolkata dates. Working days are Monday to Friday without the policy's
holidays. An offer and a cooling-off window both end at 23:59:59 on their last day.
"""

import secrets
import uuid
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import SYSTEM, Actor, Me
from app.core.clock import IST, now
from app.core.enums import AuditEventType, State
from app.core.errors import conflict, invalid_transition, not_found
from app.core.models import Application, DecisionRow, Loan, Offer
from app.core.schemas import KeyFactStatement, LoanView, OfferView, Terms
from app.core.states import Event
from app.core.transitions import transition
from app.decision import maths
from app.decision.explain import OfferLimit, explain
from app.decision.policy import Policy, load_policy
from app.decision.service import latest_decision
from app.entry.service import GRIEVANCE, REF_ALPHABET

LENDER = "Credivision Demo Lender (fictional)"
SATURDAY = 5


def _end_of(day: date) -> datetime:
    return datetime.combine(day, time(23, 59, 59), IST)


def _india_date(moment: datetime) -> date:
    return moment.astimezone(IST).date()


def valid_until(issued: datetime, policy: Policy) -> datetime:
    """The end of the third working day after the day of issue (OFR-03)."""
    day, left = _india_date(issued), policy.kfs_validity_working_days
    while left:
        day += timedelta(days=1)
        if day.weekday() < SATURDAY and day not in policy.holidays:
            left -= 1
    return _end_of(day)


# --- Issuing ---------------------------------------------------------------------------------


def issue_offer(db: Session, application: Application, actor: Actor) -> Offer:
    """Create the offer from the latest decision, right after AUDIT_PASSED (AUD-03).

    A second call returns the same offer. The stored terms never change (OFR-04).
    """
    db.flush()
    db.refresh(application, with_for_update=True)
    if existing := _offer_of(db, application.id):
        return existing
    if application.state != State.OFFERED:
        raise invalid_transition(application.state.value, "ISSUE_OFFER")
    decision = latest_decision(db, application.id)
    if decision is None or decision.terms_json is None:
        raise conflict("NO_TERMS", "The latest decision has no terms to offer.")
    # The policy that made the terms also sets their validity.
    policy = load_policy(decision.policy_version)
    terms, fields = Terms(**decision.terms_json), decision.input_snapshot_json["fields"]
    issued = now()
    kfs = KeyFactStatement(
        proposal_no="KFS-" + "".join(secrets.choice(REF_ALPHABET) for _ in range(10)),
        language=application.language,
        issued_at=issued,
        valid_until=valid_until(issued, policy),
        lender_name=LENDER,
        borrower_name=fields["applicant_name"],
        coapplicant_name=fields["coapplicant_name"],
        terms=terms,
        schedule=maths.schedule(
            terms.offer_amount_paise, terms.annual_rate_bps, terms.tenure_months
        ),
        cooling_off_days=policy.cooling_off_days,
        grievance=GRIEVANCE,
    )
    offer = Offer(
        application_id=application.id,
        decision_id=decision.id,
        proposal_no=kfs.proposal_no,
        terms_json=terms.model_dump(),
        kfs_json=kfs.model_dump(mode="json"),
        valid_until=kfs.valid_until,
        created_at=issued,
    )
    db.add(offer)
    db.flush()
    append_event(
        db,
        application.id,
        AuditEventType.OFFER_ISSUED,
        actor,
        {
            "decision_id": str(decision.id),
            "offer_id": str(offer.id),
            "proposal_no": offer.proposal_no,
        },
    )
    return offer


# --- The applicant's side --------------------------------------------------------------------


def _offer_of(db: Session, application_id: uuid.UUID) -> Offer | None:
    return db.scalars(select(Offer).where(Offer.application_id == application_id)).one_or_none()


def _loan_of(db: Session, offer: Offer) -> Loan | None:
    return db.scalars(select(Loan).where(Loan.offer_id == offer.id)).one_or_none()


def my_offer(db: Session, application: Application) -> Offer:
    offer = _offer_of(db, application.id)
    if offer is None:
        raise not_found()
    return offer


def _locked_offer(db: Session, application: Application) -> Offer:
    """Lock first, then read, so that parallel requests take turns (OFR-06)."""
    db.refresh(application, with_for_update=True)
    return my_offer(db, application)


def _require_open(application: Application, offer: Offer) -> None:
    if application.state != State.OFFERED:
        raise invalid_transition(application.state.value, Event.OFFER_ACCEPTED.value)
    if now() > offer.valid_until:
        raise conflict("OFFER_EXPIRED", "This offer has expired.")


def acknowledge(db: Session, me: Me) -> OfferView:
    offer = _locked_offer(db, me.application)
    if offer.acknowledged_at is None:
        _require_open(me.application, offer)
        offer.acknowledged_at = now()
        append_event(
            db,
            me.application.id,
            AuditEventType.OFFER_ACKNOWLEDGED,
            me.actor,
            {"language": me.application.language.value, "offer_id": str(offer.id)},
        )
    return offer_view(db, me.application, offer)


def accept(db: Session, me: Me) -> OfferView:
    """OFR-06. The worker creates the one simulated loan when it disburses."""
    offer = _locked_offer(db, me.application)
    if offer.accepted_at is None:
        _require_open(me.application, offer)
        if offer.acknowledged_at is None:
            raise conflict("OFFER_NOT_ACKNOWLEDGED", "Confirm that you understand the offer first.")
        offer.accepted_at = now()
        transition(db, me.application, Event.OFFER_ACCEPTED, me.actor, {"offer_id": str(offer.id)})
    return offer_view(db, me.application, offer)


def exit_loan(db: Session, me: Me) -> OfferView:
    offer = _locked_offer(db, me.application)
    loan, moment = _loan_of(db, offer), now()
    if loan is None:
        raise invalid_transition(me.application.state.value, Event.COOLING_OFF_EXITED.value)
    if loan.exited_at is None:
        if moment > loan.cooling_off_until:
            raise conflict("COOLING_OFF_ENDED", "The cooling-off period has ended.")
        loan.exited_at = moment
        loan.exit_amount_paise = _exit_amount(offer, loan, moment)
        transition(
            db, me.application, Event.COOLING_OFF_EXITED, me.actor, {"loan_id": str(loan.id)}
        )
    return offer_view(db, me.application, offer)


def _exit_amount(offer: Offer, loan: Loan, moment: datetime) -> int:
    """Days used are calendar days in India. The day of disbursal counts, the day of exit does
    not, so leaving on the same day costs only the principal. The processing fee is not returned:
    the borrower received the net amount and pays back the full principal (OFR-08).
    """
    days = (_india_date(moment) - _india_date(loan.disbursed_at)).days
    terms = Terms(**offer.terms_json)
    return maths.exit_amount(terms.offer_amount_paise, terms.apr_bps, days)


def _limits(decision: DecisionRow, terms: Terms) -> list[OfferLimit]:
    """Why the offer is lower than the amount requested."""
    requested = terms.requested_amount_paise
    if terms.offer_amount_paise >= requested:
        return []
    caps = {
        OfferLimit.CAPACITY: terms.capacity_paise,
        OfferLimit.COURSE_COST: decision.input_snapshot_json["fields"]["course_cost_paise"],
        OfferLimit.PRODUCT_MAX: load_policy(decision.policy_version).max_offer_paise,
    }
    lowest = min(caps.values())
    if lowest >= requested:
        return [OfferLimit.ROUNDED]
    return [limit for limit, cap in caps.items() if cap == lowest]


def offer_view(db: Session, application: Application, offer: Offer) -> OfferView:
    loan, moment = _loan_of(db, offer), now()
    window_open = loan is not None and loan.exited_at is None and moment <= loan.cooling_off_until
    decision = db.get_one(DecisionRow, offer.decision_id)
    return OfferView(
        kfs=KeyFactStatement.model_validate(offer.kfs_json),
        explanation=explain(_limits(decision, Terms(**offer.terms_json)), application.language),
        acknowledged_at=offer.acknowledged_at,
        accepted_at=offer.accepted_at,
        loan=LoanView(
            disbursed_at=loan.disbursed_at,
            cooling_off_until=loan.cooling_off_until,
            exited_at=loan.exited_at,
            exit_amount_paise=loan.exit_amount_paise,
            exit_quote_paise=_exit_amount(offer, loan, moment) if window_open else None,
        )
        if loan
        else None,
    )


# --- The worker ------------------------------------------------------------------------------


def run_due(db: Session) -> int:
    """Worker tick: expire offers, simulate disbursal and end cooling-off windows."""
    moment = now()
    # Rows another worker or request holds are left for the next tick.
    due = (
        select(Application, Offer)
        .join(Offer, Offer.application_id == Application.id)
        .with_for_update(of=Application, skip_locked=True)
    )
    expired = db.execute(
        due.where(Application.state == State.OFFERED, Offer.valid_until < moment)
    ).all()
    accepted = db.execute(due.where(Application.state == State.ACCEPTED)).all()
    ended = db.execute(
        due.join(Loan, Loan.offer_id == Offer.id).where(
            Application.state == State.DISBURSED_SIMULATED, Loan.cooling_off_until < moment
        )
    ).all()
    for application, offer in expired:
        transition(db, application, Event.OFFER_EXPIRED, SYSTEM, {"offer_id": str(offer.id)})
    for application, offer in accepted:
        _disburse(db, application, offer, moment)
    for application, offer in ended:
        transition(db, application, Event.COOLING_OFF_ENDED, SYSTEM, {"offer_id": str(offer.id)})
    return len(expired) + len(accepted) + len(ended)


def _disburse(db: Session, application: Application, offer: Offer, moment: datetime) -> None:
    """No money moves (OFR-09). `loans.offer_id` is unique, so an offer has one loan at most."""
    days = KeyFactStatement.model_validate(offer.kfs_json).cooling_off_days
    loan = Loan(
        offer_id=offer.id,
        disbursed_at=moment,
        cooling_off_until=_end_of(_india_date(moment) + timedelta(days=days)),
    )
    db.add(loan)
    db.flush()
    transition(
        db,
        application,
        Event.DISBURSED,
        SYSTEM,
        {"loan_id": str(loan.id), "offer_id": str(offer.id), "simulated": True},
    )
