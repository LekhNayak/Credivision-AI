"""Links, the applicant's view of an application, location, contact and withdrawal."""

import secrets
import uuid
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import SYSTEM, Actor, Me
from app.core.clock import now
from app.core.config import get_settings
from app.core.crypto import token_hash
from app.core.enums import (
    AuditEventType,
    DeviceCheckResult,
    DocumentStatus,
    DocumentType,
    Flag,
    KycStatus,
    PersonRole,
    Purpose,
    SessionType,
    State,
)
from app.core.errors import ApiError, invalid_transition, not_found, validation
from app.core.models import (
    AccessLink,
    Application,
    DecisionRow,
    DeviceCheck,
    Document,
    FieldSnapshot,
    InterviewSession,
    KycSession,
    Person,
    Review,
)
from app.core.schemas import (
    ApplicationView,
    CoapplicantProgress,
    CoapplicantTasks,
    ContactRequest,
    ContactView,
    CreateApplicationRequest,
    DeviceCheckRequest,
    DeviceCheckView,
    GrievanceContact,
    InterviewBrief,
    KycReadiness,
    LinkIssued,
    NextStep,
    ReasonView,
)
from app.core.states import TERMINAL, Event
from app.core.transitions import transition
from app.decision.explain import explain
from app.entry.consent import has_consent_from, require_consent
from app.entry.location import in_india
from app.providers.mocks import scenarios
from app.providers.registry import Providers

LINK_TTL = timedelta(days=7)
REF_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"
GRIEVANCE = GrievanceContact(
    name="Grievance Desk (fictional)", email="grievance@credivision.example", phone="1800-000-0000"
)

APPLICANT_STEP = {
    State.CREATED: NextStep.CONSENT,
    State.CONSENTED: NextStep.INTERVIEW,
    State.INTERVIEWING: NextStep.INTERVIEW,
    State.CONFIRMING: NextStep.CONFIRM,
    State.DOCUMENTS: NextStep.DOCUMENTS,
    State.COAPPLICANT_PENDING: NextStep.WAIT_COAPPLICANT,
    State.CHECKING: NextStep.WAIT_CHECKS,
    State.CREDIT_REVIEW: NextStep.WAIT_REVIEW,
    State.KYC_QUEUED: NextStep.KYC,
    State.KYC_IN_CALL: NextStep.KYC,
    State.AUDIT_QUEUED: NextStep.WAIT_AUDIT,
    State.OFFERED: NextStep.OFFER,
    State.ACCEPTED: NextStep.LOAN,
    State.DISBURSED_SIMULATED: NextStep.LOAN,
    State.ACTIVE: NextStep.LOAN,
    State.COOLING_OFF_EXITED: NextStep.LOAN,
    State.DECLINED: NextStep.CLOSED,
    State.WITHDRAWN: NextStep.CLOSED,
    State.EXPIRED: NextStep.CLOSED,
}
PATHS = {
    NextStep.CONSENT: "/apply/consent",
    NextStep.INTERVIEW: "/apply/interview",
    NextStep.CONFIRM: "/apply/confirm",
    NextStep.DOCUMENTS: "/apply/documents",
    NextStep.KYC: "/apply/kyc",
    NextStep.OFFER: "/apply/offer",
    NextStep.LOAN: "/apply/offer",
}


# --- Links -----------------------------------------------------------------------------------


def issue_link(db: Session, application: Application, person: Person, actor: Actor) -> LinkIssued:
    """Create a link and revoke earlier ones for the same person, with their sessions (ENT-04)."""
    if application.state in TERMINAL:
        raise invalid_transition(application.state.value, "ISSUE_LINK")
    db.execute(
        update(AccessLink)
        .where(AccessLink.person_id == person.id, AccessLink.revoked_at.is_(None))
        .values(revoked_at=now())
    )
    token = secrets.token_urlsafe(32)  # 256 bits
    link = AccessLink(
        application_id=application.id,
        person_id=person.id,
        role=person.role,
        token_hash=token_hash(token),
        expires_at=now() + LINK_TTL,
    )
    db.add(link)
    db.flush()
    if application.state == State.CREATED:
        application.expires_at = link.expires_at
    append_event(
        db,
        application.id,
        AuditEventType.LINK_ISSUED,
        actor,
        {"link_id": str(link.id), "role": person.role.value},
    )
    path = "a" if person.role == PersonRole.APPLICANT else "co"
    return LinkIssued(
        url=f"{get_settings().app_base_url}/{path}/{token}", expires_at=link.expires_at
    )


def create_application(
    db: Session, body: CreateApplicationRequest, actor: Actor
) -> tuple[Application, LinkIssued]:
    if body.scenario_id not in scenarios():
        raise validation("Choose one of the listed scenarios.", field="scenario_id")
    application = Application(
        public_ref="CV-" + "".join(secrets.choice(REF_ALPHABET) for _ in range(8)),
        product_code=body.product_code,
        language=body.language,
        scenario_id=body.scenario_id,
        expires_at=now() + LINK_TTL,
    )
    db.add(application)
    db.flush()
    person = Person(application_id=application.id, role=PersonRole.APPLICANT)
    db.add(person)
    db.flush()
    append_event(
        db,
        application.id,
        AuditEventType.APPLICATION_CREATED,
        actor,
        {"product_code": application.product_code.value, "scenario_id": body.scenario_id},
    )
    return application, issue_link(db, application, person, actor)


def exchange_link(db: Session, token: str, held_links: set[uuid.UUID]) -> AccessLink:
    """Use a link once. The browser that used it can open it again to resume (ENT-04)."""
    link = db.scalars(
        select(AccessLink).where(AccessLink.token_hash == token_hash(token)).with_for_update()
    ).one_or_none()
    if link is None:
        raise not_found()
    if link.id in held_links:
        return link
    if link.used_at is not None or link.revoked_at is not None:
        raise ApiError("LINK_USED", "This link was already used. Ask for a new one.", 410)
    if link.expires_at <= now():
        raise ApiError("LINK_EXPIRED", "This link has expired. Ask for a new one.", 410)
    link.used_at = now()
    append_event(
        db,
        link.application_id,
        AuditEventType.LINK_EXCHANGED,
        SYSTEM,
        {"link_id": str(link.id), "role": link.role.value},
    )
    return link


def person_of(db: Session, application: Application, role: PersonRole) -> Person | None:
    return db.scalars(
        select(Person).where(Person.application_id == application.id, Person.role == role)
    ).one_or_none()


def latest_snapshot(db: Session, application_id: uuid.UUID) -> FieldSnapshot | None:
    """The fields the applicant confirmed: {field_key: value}, as in fields.schema.json."""
    return db.scalars(
        select(FieldSnapshot)
        .where(FieldSnapshot.application_id == application_id)
        .order_by(FieldSnapshot.version.desc())
        .limit(1)
    ).one_or_none()


def invite_coapplicant(db: Session, me: Me) -> LinkIssued:
    if me.application.state != State.COAPPLICANT_PENDING:
        raise invalid_transition(me.application.state.value, "INVITE_COAPPLICANT")
    person = person_of(db, me.application, PersonRole.COAPPLICANT)
    if person is None:
        snapshot = latest_snapshot(db, me.application.id)
        person = Person(
            application_id=me.application.id,
            role=PersonRole.COAPPLICANT,
            full_name=snapshot.fields_json["coapplicant_name"] if snapshot else None,
        )
        db.add(person)
        db.flush()
    return issue_link(db, me.application, person, me.actor)


def expire_unopened(db: Session) -> int:
    """ENT-03. The worker calls this."""
    rows = db.scalars(
        select(Application)
        .where(Application.state == State.CREATED, Application.expires_at <= now())
        .with_for_update(skip_locked=True)
    ).all()
    for application in rows:
        transition(db, application, Event.LINK_EXPIRED, SYSTEM)
    return len(rows)


# --- The applicant's view --------------------------------------------------------------------


def masked(phone: str, email: str, pan: str) -> ContactView:
    name, _, domain = email.partition("@")
    return ContactView(
        phone_masked="*" * 6 + phone[-4:],
        email_masked=f"{name[:1]}***@{domain}",
        pan_masked="*" * 6 + pan[-4:],
    )


def contact_view(person: Person) -> ContactView | None:
    if not (person.phone_enc and person.email_enc and person.pan_enc):
        return None
    return masked(person.phone_enc, person.email_enc, person.pan_enc)


def has_document(db: Session, person: Person, kind: DocumentType) -> bool:
    return (
        db.scalar(
            select(Document.id).where(
                Document.person_id == person.id,
                Document.type == kind,
                Document.status == DocumentStatus.ACCEPTED,
            )
        )
        is not None
    )


def coapplicant_tasks(db: Session, application: Application, person: Person) -> CoapplicantTasks:
    return CoapplicantTasks(
        contact=person.pan_enc is not None,
        pan_document=has_document(db, person, DocumentType.PAN_CARD),
        # The income link is the last task. Answering it starts the checks.
        income_link=application.state != State.COAPPLICANT_PENDING,
    )


def next_step(db: Session, me: Me) -> NextStep:
    state = me.application.state
    if me.role == PersonRole.APPLICANT:
        step = APPLICANT_STEP[state]
        invited = person_of(db, me.application, PersonRole.COAPPLICANT) is not None
        if step == NextStep.WAIT_COAPPLICANT and not invited:
            return NextStep.INVITE_COAPPLICANT
        return step
    if state in TERMINAL:
        return NextStep.CLOSED
    if state != State.COAPPLICANT_PENDING:
        return NextStep.WAIT_CHECKS
    if not has_consent_from(db, me.person, Purpose.DATA_PROCESSING):
        return NextStep.CONSENT
    return NextStep.COAPPLICANT_TASKS


def next_path(db: Session, me: Me) -> str:
    if me.role == PersonRole.COAPPLICANT:
        return "/co/consent"
    return PATHS.get(next_step(db, me), "/apply/status")


def kyc_readiness(db: Session, application: Application) -> KycReadiness | None:
    waiting = KycReadiness(can_join=False, blocked_reason="WAITING_FOR_OFFICER")
    if application.state == State.KYC_QUEUED:
        return waiting
    if application.state != State.KYC_IN_CALL:
        return None
    session = db.scalars(
        select(KycSession).where(
            KycSession.application_id == application.id, KycSession.status == KycStatus.IN_CALL
        )
    ).one_or_none()
    if session is None:  # the call ended after this request read the application
        return waiting
    check = latest_device_check(db, application, SessionType.KYC)
    if check is None or check.created_at < session.created_at:
        return KycReadiness(can_join=False, blocked_reason="LOCATION_NEEDED")
    if check.result != DeviceCheckResult.OK:
        return KycReadiness(can_join=False, blocked_reason="LOCATION_REVIEW")
    return KycReadiness(can_join=True, blocked_reason=None)


def decline_reasons(db: Session, application: Application) -> list[ReasonView]:
    if application.state != State.DECLINED:
        return []
    review = db.scalars(
        select(Review)
        .where(Review.application_id == application.id, Review.outcome.in_(["REJECT", "FAIL"]))
        .order_by(Review.created_at.desc())
        .limit(1)
    ).one_or_none()
    decision = db.scalars(
        select(DecisionRow)
        .where(DecisionRow.application_id == application.id)
        .order_by(DecisionRow.created_at.desc())
        .limit(1)
    ).one_or_none()
    codes = review.reason_codes if review else decision.reason_codes if decision else []
    return explain(codes, application.language)


def application_view(db: Session, me: Me) -> ApplicationView:
    application = me.application
    mine = me.role == PersonRole.APPLICANT
    interview = db.scalars(
        select(InterviewSession)
        .where(InterviewSession.application_id == application.id)
        .order_by(InterviewSession.started_at.desc())
        .limit(1)
    ).one_or_none()
    other = person_of(db, application, PersonRole.COAPPLICANT)
    return ApplicationView(
        public_ref=application.public_ref,
        product_code=application.product_code,
        language=application.language,
        role=me.role,
        state=application.state,
        next_step=next_step(db, me),
        officer_handling=bool(
            {Flag.OFFICER_HANDLING, Flag.HUMAN_REQUESTED} & set(application.flags)
        ),
        demo_location_override=get_settings().demo_location_override,
        contact=contact_view(me.person),
        interview=InterviewBrief.model_validate(interview) if mine and interview else None,
        coapplicant=CoapplicantProgress(
            invited=other is not None,
            consented=other is not None and has_consent_from(db, other, Purpose.DATA_PROCESSING),
            completed=other is not None and application.state != State.COAPPLICANT_PENDING,
        )
        if mine
        else None,
        coapplicant_tasks=None if mine else coapplicant_tasks(db, application, me.person),
        kyc=kyc_readiness(db, application) if mine else None,
        decline_reasons=decline_reasons(db, application) if mine else [],
        grievance=GRIEVANCE,
    )


# --- Location, contact, withdrawal -----------------------------------------------------------


def latest_device_check(
    db: Session, application: Application, kind: SessionType
) -> DeviceCheck | None:
    return db.scalars(
        select(DeviceCheck)
        .where(DeviceCheck.application_id == application.id, DeviceCheck.session_type == kind)
        .order_by(DeviceCheck.created_at.desc())
        .limit(1)
    ).one_or_none()


def record_device_check(
    db: Session, me: Me, body: DeviceCheckRequest, ip: str, providers: Providers
) -> DeviceCheckView:
    require_consent(db, me.application.id, Purpose.LOCATION)
    override = get_settings().demo_location_override
    country = providers.ip_country.country(ip)
    if override:
        result = DeviceCheckResult.OK
    elif body.lat is None or body.lng is None:
        result = DeviceCheckResult.UNAVAILABLE
    elif country not in (None, "IN") or not in_india(body.lat, body.lng):
        result = DeviceCheckResult.LOCATION_REVIEW
    else:
        result = DeviceCheckResult.OK
    row = DeviceCheck(
        application_id=me.application.id,
        session_type=body.session_type,
        lat=body.lat,
        lng=body.lng,
        accuracy_m=body.accuracy_m,
        ip_country=country,
        result=result,
    )
    db.add(row)
    db.flush()
    if result != DeviceCheckResult.UNAVAILABLE:
        me.application.set_flag(Flag.LOCATION_REVIEW, result == DeviceCheckResult.LOCATION_REVIEW)
    append_event(
        db,
        me.application.id,
        AuditEventType.DEVICE_CHECKED,
        me.actor,
        {
            "check_id": str(row.id),
            "session_type": body.session_type.value,
            "result": result.value,
            "demo_override": override,
        },
    )
    return DeviceCheckView(result=result, demo_override=override)


def save_contact(db: Session, me: Me, body: ContactRequest) -> ContactView:
    require_person_consent(db, me)
    me.person.phone_enc = body.phone
    me.person.email_enc = body.email
    me.person.pan_enc = body.pan
    me.person.pan_last4 = body.pan[-4:]
    append_event(
        db, me.application.id, AuditEventType.CONTACT_SAVED, me.actor, {"role": me.role.value}
    )
    return masked(body.phone, body.email, body.pan)


def require_person_consent(db: Session, me: Me) -> None:
    """COA-01: nobody's data is used before that person agrees."""
    if not has_consent_from(db, me.person, Purpose.DATA_PROCESSING):
        raise ApiError("CONSENT_REQUIRED", "Give your consent first.", 403)


def withdraw_application(db: Session, me: Me) -> ApplicationView:
    transition(db, me.application, Event.WITHDRAWN, me.actor)
    return application_view(db, me)
