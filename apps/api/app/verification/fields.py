"""What the applicant sees, edits and confirms (CNF-01 to CNF-05)."""

import uuid
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import append_event
from app.core.auth import Me
from app.core.enums import AuditEventType, FieldSource, FieldStatus, State
from app.core.errors import conflict, invalid_transition, not_found, validation
from app.core.models import Application, FieldSnapshot, FieldValue
from app.core.schemas import (
    ApplicationView,
    ConfirmRequest,
    FieldList,
    FieldPatch,
    FieldView,
)
from app.core.states import Event
from app.core.transitions import transition
from app.entry.service import application_view, latest_snapshot
from app.products import FieldDef, FieldError, load_product, validate_value


def current_values(db: Session, application_id: uuid.UUID) -> dict[str, FieldValue]:
    """The newest version of each field."""
    rows = db.scalars(
        select(FieldValue)
        .where(FieldValue.application_id == application_id)
        .order_by(FieldValue.version)
    )
    return {row.field_key: row for row in rows}


def field_view(field: FieldDef, row: FieldValue | None) -> FieldView:
    return FieldView(
        **field.model_dump(),
        status=row.status if row else FieldStatus.MISSING,
        value=row.value_json.get("value") if row else None,
        source=row.source if row else None,
        source_turn_id=row.source_turn_id if row else None,
        evidence_quote=row.evidence_quote if row else None,
        confidence=row.confidence if row else None,
        version=row.version if row else 0,
    )


def list_fields(db: Session, application: Application) -> FieldList:
    """Every field of the product, in order, whether or not it has a value."""
    rows = current_values(db, application.id)
    return FieldList(
        items=[
            field_view(field, rows.get(field.key))
            for field in load_product(application.product_code).fields
        ]
    )


def _lock_while_confirming(db: Session, application: Application, action: str) -> None:
    """Edits and the confirmation take turns, so nothing changes under a snapshot."""
    db.refresh(application, with_for_update=True)
    if application.state != State.CONFIRMING:
        raise invalid_transition(application.state.value, action)


def edit_field(db: Session, me: Me, key: str, body: FieldPatch) -> FieldView:
    _lock_while_confirming(db, me.application, "EDIT_FIELD")
    product = load_product(me.application.product_code)
    try:
        field = product.field(key)
    except FieldError:
        raise not_found() from None
    try:
        value = validate_value(key, body.value, product=product.product_code)
    except FieldError as error:
        raise validation(str(error), field=key) from None
    old = current_values(db, me.application.id).get(key)
    if body.version != (old.version if old else 0):
        raise conflict("VERSION_CONFLICT", "This answer changed. Reload it.")
    row = FieldValue(
        application_id=me.application.id,
        field_key=key,
        value_json={"value": value},
        status=FieldStatus.CANDIDATE,
        source=FieldSource.APPLICANT_EDIT,
        version=body.version + 1,
    )
    db.add(row)
    append_event(
        db,
        me.application.id,
        AuditEventType.FIELD_EDITED,
        me.actor,
        {"field_key": key, "version": row.version},
    )
    return field_view(field, row)


def confirm_fields(db: Session, me: Me, body: ConfirmRequest) -> ApplicationView:
    application = me.application
    _lock_while_confirming(db, application, Event.FIELDS_CONFIRMED.value)
    product = load_product(application.product_code)
    rows = current_values(db, application.id)
    clean: dict[str, str | int] = {}
    invalid: list[str] = []
    for field in product.fields:
        value = rows[field.key].value_json.get("value") if field.key in rows else None
        try:
            clean[field.key] = validate_value(field.key, value, product=product.product_code)
        except FieldError:
            invalid.append(field.key)
    if invalid:
        raise validation("Some answers are missing or not valid.", invalid=invalid)
    if missing := [
        field.key
        for field in product.fields
        if field.critical and body.critical.get(field.key) != rows[field.key].version
    ]:
        raise validation("Confirm each important answer.", missing=missing)

    for row in rows.values():
        row.status = FieldStatus.CONFIRMED
    last = latest_snapshot(db, application.id)
    snapshot = FieldSnapshot(
        application_id=application.id, version=last.version + 1 if last else 1, fields_json=clean
    )
    db.add(snapshot)
    me.person.full_name = str(clean["applicant_name"])
    me.person.dob = date.fromisoformat(str(clean["applicant_dob"]))
    db.flush()
    transition(
        db,
        application,
        Event.FIELDS_CONFIRMED,
        me.actor,
        {"version": snapshot.version, "snapshot_id": str(snapshot.id)},
    )
    return application_view(db, me)
