"""Sessions, CSRF and role checks (SEC-01, SEC-02, SEC-08).

Each role has its own cookie, so one demo browser can hold all three. The cookie is signed.
Every request also re-checks the database, so a revoked link or a signed-out user stops at once.
"""

import hmac
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, Header, Request, Response
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import csrf_for, sign, unsign
from app.core.db import Db
from app.core.enums import ActorType, PersonRole, StaffRole
from app.core.errors import forbidden, unauthenticated
from app.core.models import AccessLink, Application, Person, StaffUser

ME_TTL = 30 * 24 * 3600
STAFF_TTL = 8 * 3600
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_hasher = PasswordHasher()  # Argon2id by default


@dataclass(frozen=True)
class Actor:
    type: ActorType
    id: str | None = None


SYSTEM = Actor(ActorType.SYSTEM)


@dataclass(frozen=True)
class Me:
    """A signed-in applicant or co-applicant."""

    application: Application
    person: Person
    role: PersonRole

    @property
    def actor(self) -> Actor:
        return Actor(ActorType(self.role.value), str(self.person.id))


@dataclass(frozen=True)
class Staff:
    user: StaffUser

    @property
    def actor(self) -> Actor:
        return Actor(ActorType.STAFF, str(self.user.id))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


_DUMMY_HASH = hash_password(uuid.uuid4().hex)


def verify_password(user: StaffUser | None, password: str) -> bool:
    """Takes the same time for an unknown email, so accounts can't be guessed."""
    try:
        _hasher.verify(user.password_hash if user else _DUMMY_HASH, password)
    except VerifyMismatchError:
        return False
    return user is not None and user.active


def _set_cookies(response: Response, name: str, value: str, ttl: int) -> None:
    response.set_cookie(
        f"cv_{name}", value, max_age=ttl, secure=True, httponly=True, samesite="lax", path="/"
    )
    # Readable by the page, which echoes it in X-CSRF-Token.
    response.set_cookie(
        f"cv_{name}_csrf", csrf_for(value), max_age=ttl, secure=True, samesite="lax", path="/"
    )


def start_me_session(response: Response, link: AccessLink) -> None:
    value = sign({"link": str(link.id)}, "me", ME_TTL)
    _set_cookies(response, link.role.value.lower(), value, ME_TTL)


def start_staff_session(response: Response, user: StaffUser) -> None:
    value = sign({"user": str(user.id), "epoch": user.session_epoch}, "staff", STAFF_TTL)
    _set_cookies(response, "staff", value, STAFF_TTL)


def end_staff_session(response: Response) -> None:
    for name in ("cv_staff", "cv_staff_csrf"):
        response.delete_cookie(name, path="/", secure=True, samesite="lax")


def _read_cookie(
    request: Request, name: str, purpose: str, *, csrf: bool = True
) -> dict[str, object] | None:
    raw = request.cookies.get(f"cv_{name}")
    data = unsign(raw, purpose) if raw else None
    if data is None or raw is None:
        return None
    if csrf and request.method not in SAFE_METHODS:
        sent = request.headers.get("x-csrf-token", "")
        if not hmac.compare_digest(sent.encode(), csrf_for(raw).encode()):
            raise forbidden("Reload the page and try again.", "CSRF_FAILED")
    return data


def current_link(
    request: Request, db: Session, role: PersonRole, *, csrf: bool = True
) -> AccessLink | None:
    data = _read_cookie(request, role.value.lower(), "me", csrf=csrf)
    link = db.get(AccessLink, uuid.UUID(str(data["link"]))) if data else None
    return link if link and link.revoked_at is None and link.role == role else None


def get_me(
    request: Request,
    db: Db,
    x_session_role: Annotated[
        PersonRole, Header(description="Which /me cookie to use")
    ] = PersonRole.APPLICANT,
) -> Me:
    link = current_link(request, db, x_session_role)
    if link is None:
        raise unauthenticated()
    application = db.get_one(Application, link.application_id)
    return Me(application, db.get_one(Person, link.person_id), link.role)


AnyMe = Annotated[Me, Depends(get_me)]


def _only(role: PersonRole) -> Callable[[AnyMe], Me]:
    def check(me: AnyMe) -> Me:
        if me.role != role:
            raise forbidden()
        return me

    return check


ApplicantMe = Annotated[Me, Depends(_only(PersonRole.APPLICANT))]
CoapplicantMe = Annotated[Me, Depends(_only(PersonRole.COAPPLICANT))]


def get_staff(request: Request, db: Db) -> Staff:
    data = _read_cookie(request, "staff", "staff")
    user = db.get(StaffUser, uuid.UUID(str(data["user"]))) if data else None
    if not data or user is None or not user.active or user.session_epoch != data["epoch"]:
        raise unauthenticated()
    return Staff(user)


AnyStaff = Annotated[Staff, Depends(get_staff)]


def _staff_only(*roles: StaffRole) -> Callable[[AnyStaff], Staff]:
    def check(staff: AnyStaff) -> Staff:
        if staff.user.role not in roles:
            raise forbidden()
        return staff

    return check


OfficerOnly = Annotated[Staff, Depends(_staff_only(StaffRole.OFFICER))]
AuditorOnly = Annotated[Staff, Depends(_staff_only(StaffRole.AUDITOR))]
AdminOnly = Annotated[Staff, Depends(_staff_only(StaffRole.ADMIN))]
OfficerOrAuditor = Annotated[Staff, Depends(_staff_only(StaffRole.OFFICER, StaffRole.AUDITOR))]


def require_service_token(authorization: Annotated[str, Header()] = "") -> None:
    expected = f"Bearer {get_settings().internal_service_token.get_secret_value()}"
    if not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise unauthenticated()
