"""Applicant and co-applicant entry endpoints (SDD section 6)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from app.core.auth import AnyMe, ApplicantMe, Me, current_link, start_me_session
from app.core.db import Db
from app.core.enums import PersonRole
from app.core.idempotency import Idem
from app.core.models import Application, Person
from app.core.redis import ClientIp, rate_limit
from app.core.schemas import (
    ApplicationView,
    ConsentList,
    ConsentRequest,
    ContactRequest,
    ContactView,
    DeviceCheckRequest,
    DeviceCheckView,
    LanguageRequest,
    LinkExchangeRequest,
    LinkIssued,
    SessionInfo,
)
from app.entry import consent, service
from app.providers.registry import Providers, get_providers

router = APIRouter(tags=["entry"])
Adapters = Annotated[Providers, Depends(get_providers)]


@router.post("/links/exchange")
def exchange_link(
    body: LinkExchangeRequest, request: Request, response: Response, db: Db, ip: ClientIp
) -> SessionInfo:
    rate_limit("link", 20, 60, ip)
    mine = [current_link(request, db, role, csrf=False) for role in PersonRole]
    link = service.exchange_link(db, body.token, {held.id for held in mine if held})
    start_me_session(response, link)
    me = Me(
        db.get_one(Application, link.application_id), db.get_one(Person, link.person_id), link.role
    )
    return SessionInfo(role=link.role, next_path=service.next_path(db, me))


@router.get("/me/application")
def get_my_application(me: AnyMe, db: Db) -> ApplicationView:
    return service.application_view(db, me)


@router.put("/me/language")
def set_language(body: LanguageRequest, me: ApplicantMe, db: Db) -> ApplicationView:
    me.application.language = body.language
    return service.application_view(db, me)


@router.get("/me/consents")
def list_my_consents(me: AnyMe, db: Db) -> ConsentList:
    return consent.list_consents(db, me)


@router.post("/me/consents")
def give_consents(body: ConsentRequest, me: AnyMe, db: Db, idem: Idem) -> ConsentList:
    return idem.run(
        str(me.person.id),
        ConsentList,
        lambda: consent.record_consents(db, me, body.text_version, body.language, body.items),
    )


@router.post("/me/consents/{consent_id}/withdraw")
def withdraw_consent(
    consent_id: uuid.UUID, me: AnyMe, db: Db, providers: Adapters, idem: Idem
) -> ConsentList:
    return idem.run(
        str(me.person.id),
        ConsentList,
        lambda: consent.withdraw_consent(db, me, consent_id, providers),
    )


@router.post("/me/device-checks")
def check_device(
    body: DeviceCheckRequest,
    me: ApplicantMe,
    db: Db,
    ip: ClientIp,
    providers: Adapters,
    idem: Idem,
) -> DeviceCheckView:
    return idem.run(
        str(me.person.id),
        DeviceCheckView,
        lambda: service.record_device_check(db, me, body, ip, providers),
    )


@router.put("/me/contact")
def save_contact(body: ContactRequest, me: AnyMe, db: Db) -> ContactView:
    return service.save_contact(db, me, body)


@router.post("/me/coapplicant-link", status_code=201)
def invite_coapplicant(me: ApplicantMe, db: Db, idem: Idem) -> LinkIssued:
    return idem.run(
        str(me.person.id), LinkIssued, lambda: service.invite_coapplicant(db, me), store=False
    )


@router.post("/me/withdraw")
def withdraw_application(me: ApplicantMe, db: Db, idem: Idem) -> ApplicationView:
    return idem.run(
        str(me.person.id), ApplicationView, lambda: service.withdraw_application(db, me)
    )
