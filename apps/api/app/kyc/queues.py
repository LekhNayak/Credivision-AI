"""Officer and auditor queues, oldest first (OFF-01)."""

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from app.core.auth import Staff
from app.core.enums import Flag, PersonRole, QueueType, StaffRole, State
from app.core.errors import forbidden
from app.core.models import Application, Person, StaffUser
from app.core.schemas import QueueItem, QueueView
from app.kyc.cases import holder

BEFORE_CHECKING = [
    State.CREATED,
    State.CONSENTED,
    State.INTERVIEWING,
    State.CONFIRMING,
    State.DOCUMENTS,
    State.COAPPLICANT_PENDING,
]


def _filters(kind: QueueType) -> list[ColumnElement[bool]]:
    returned = Application.flags.contains([Flag.KYC_RETURNED.value])
    if kind == QueueType.CREDIT_REVIEW:
        return [Application.state == State.CREDIT_REVIEW]
    if kind == QueueType.KYC:
        # A call in progress stays listed, so the officer can get back after a reload.
        return [
            (Application.state == State.KYC_IN_CALL)
            | ((Application.state == State.KYC_QUEUED) & ~returned)
        ]
    if kind == QueueType.KYC_RETURNED:
        return [Application.state == State.KYC_QUEUED, returned]
    if kind == QueueType.HUMAN_REQUEST:
        return [
            Application.state.in_(BEFORE_CHECKING),
            Application.flags.overlap([Flag.HUMAN_REQUESTED.value, Flag.OFFICER_HANDLING.value]),
        ]
    return [Application.state == State.AUDIT_QUEUED]


def get_queue(db: Session, kind: QueueType, staff: Staff) -> QueueView:
    wanted = StaffRole.AUDITOR if kind == QueueType.AUDIT else StaffRole.OFFICER
    if staff.user.role != wanted:
        raise forbidden()
    rows = db.execute(
        select(Application, Person.full_name)
        .outerjoin(
            Person,
            (Person.application_id == Application.id) & (Person.role == PersonRole.APPLICANT),
        )
        .where(*_filters(kind))
        .order_by(Application.state_changed_at)
    ).all()
    holders = {row.id: holder(row) for row, _ in rows}
    names = dict(
        db.execute(
            select(StaffUser.id, StaffUser.display_name).where(
                StaffUser.id.in_([who for who in holders.values() if who])
            )
        ).all()
    )
    return QueueView(
        type=kind,
        items=[
            QueueItem(
                id=row.id,
                public_ref=row.public_ref,
                state=row.state,
                language=row.language,
                applicant_name=name,
                waiting_since=row.state_changed_at,
                flags=row.flags,
                claimed_by=names.get(holders[row.id]),  # type: ignore[arg-type]
                claimed_by_me=holders[row.id] == staff.user.id,
            )
            for row, name in rows
        ],
    )
