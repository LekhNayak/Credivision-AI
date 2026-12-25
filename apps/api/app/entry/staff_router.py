"""Staff sign-in and the admin's application links."""

import uuid

from fastapi import APIRouter, Response
from sqlalchemy import select

from app.core.auth import (
    AdminOnly,
    AnyStaff,
    end_staff_session,
    start_staff_session,
    verify_password,
)
from app.core.db import Db
from app.core.errors import ApiError, not_found
from app.core.idempotency import Idem
from app.core.models import Application, StaffUser
from app.core.redis import ClientIp, rate_limit
from app.core.schemas import (
    AdminApplication,
    AdminApplicationList,
    ApplicationCreated,
    CreateApplicationRequest,
    LinkIssued,
    LoginRequest,
    Ok,
    ReplaceLinkRequest,
    ScenarioView,
    StaffMe,
)
from app.entry import service
from app.providers.mocks import scenarios

router = APIRouter(prefix="/staff", tags=["staff access"])


@router.post("/login")
def staff_login(body: LoginRequest, response: Response, db: Db, ip: ClientIp) -> StaffMe:
    email = body.email.strip().lower()
    rate_limit("login-ip", 20, 60, ip)
    rate_limit("login-email", 10, 300, email)
    user = db.scalar(select(StaffUser).where(StaffUser.email == email))
    if not verify_password(user, body.password) or user is None:
        raise ApiError("UNAUTHENTICATED", "The email or password is wrong.", 401)
    start_staff_session(response, user)
    return StaffMe.model_validate(user)


@router.post("/logout")
def staff_logout(staff: AnyStaff, response: Response) -> Ok:
    staff.user.session_epoch += 1  # signs out every open session of this user
    end_staff_session(response)
    return Ok()


@router.get("/me")
def get_staff_me(staff: AnyStaff) -> StaffMe:
    return StaffMe.model_validate(staff.user)


@router.get("/applications")
def list_applications(staff: AdminOnly, db: Db) -> AdminApplicationList:
    rows = db.scalars(select(Application).order_by(Application.created_at.desc()).limit(200))
    return AdminApplicationList(
        items=[AdminApplication.model_validate(row) for row in rows],
        scenarios=[ScenarioView(id=k, label=v["label"]) for k, v in scenarios().items()],
    )


@router.post("/applications", status_code=201)
def create_application(
    body: CreateApplicationRequest, staff: AdminOnly, db: Db, idem: Idem
) -> ApplicationCreated:
    def work() -> ApplicationCreated:
        application, link = service.create_application(db, body, staff.actor)
        return ApplicationCreated(id=application.id, public_ref=application.public_ref, link=link)

    return idem.run(str(staff.user.id), ApplicationCreated, work, store=False)


@router.post("/applications/{application_id}/links", status_code=201)
def replace_link(
    application_id: uuid.UUID, body: ReplaceLinkRequest, staff: AdminOnly, db: Db, idem: Idem
) -> LinkIssued:
    def work() -> LinkIssued:
        application = db.get(Application, application_id)
        person = service.person_of(db, application, body.role) if application else None
        if application is None or person is None:
            raise not_found()
        return service.issue_link(db, application, person, staff.actor)

    return idem.run(str(staff.user.id), LinkIssued, work, store=False)
