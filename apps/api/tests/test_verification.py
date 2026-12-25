"""Confirmation (SDD 8.1) and the helpers the other verification tests share."""

import json
import threading
from dataclasses import dataclass

import jsonschema
import pytest
from sqlalchemy import select

from app.core import enums as e
from app.core import models as m
from app.core.db import session_factory
from tests.conftest import ROOT, Client
from tests.test_entry import COAPPLICANT, CONTACT, consent, create, open_link

ANSWERS = {
    "applicant_name": "Asha Rao",
    "applicant_dob": "2004-05-14",
    "course_name": "M.Tech Computer Science",
    "institution_name": "Sahyadri Institute of Technology",
    "course_duration_months": 24,
    "course_cost_paise": 80_000_000,
    "requested_amount_paise": 50_000_000,
    "tenure_months": 60,
    "coapplicant_name": "Ravi Rao",
    "coapplicant_relation": "PARENT",
    "coapplicant_employment": "SALARIED",
    "coapplicant_income_monthly_paise": 6_000_000,
    "coapplicant_obligations_monthly_paise": 500_000,
}
CRITICAL = [
    "applicant_name",
    "applicant_dob",
    "course_cost_paise",
    "requested_amount_paise",
    "tenure_months",
    "coapplicant_name",
    "coapplicant_income_monthly_paise",
    "coapplicant_obligations_monthly_paise",
]
COAPPLICANT_CONTACT = {
    "phone": "9000000002",
    "email": "ravi@demo.example",
    "pan": "ABCZR5678K",
}


@dataclass
class Case:
    client: Client
    application: m.Application
    person: m.Person


def open_case(staff, db, state: e.State, *, refuse=(), contact=True, scenario="F1") -> Case:
    """An applicant with consent (and contact details), placed directly in a state."""
    created = create(staff, scenario_id=scenario)
    client = open_link(created["link"]["url"])
    assert consent(client, refuse=refuse).status_code == 200
    if contact:
        assert client.put("/me/contact", json=CONTACT).status_code == 200
    application = db.scalars(
        select(m.Application).where(m.Application.public_ref == created["public_ref"])
    ).one()
    application.state = state
    db.commit()
    person = db.scalars(select(m.Person).where(m.Person.application_id == application.id)).one()
    return Case(client, application, person)


def answer(db, application: m.Application, values=ANSWERS, **changes) -> None:
    """Add a version for each field, as the interview does."""
    for key, value in {**values, **changes}.items():
        old = db.scalars(
            select(m.FieldValue.version)
            .where(m.FieldValue.application_id == application.id, m.FieldValue.field_key == key)
            .order_by(m.FieldValue.version.desc())
        ).first()
        db.add(
            m.FieldValue(
                application_id=application.id,
                field_key=key,
                value_json={"value": value},
                status=e.FieldStatus.CANDIDATE if value is not None else e.FieldStatus.MANUAL,
                source=e.FieldSource.INTERVIEW,
                evidence_quote=f"said {value}",
                confidence=0.9,
                version=(old or 0) + 1,
            )
        )
    db.commit()


def confirm(client: Client, **changes):
    versions = {i["key"]: i["version"] for i in client.get("/me/fields").json()["items"]}
    critical = {k: versions[k] for k in CRITICAL} | changes
    return client.post(
        "/me/fields/confirm",
        json={
            "critical": {k: v for k, v in critical.items() if v is not None},
            "confirm_non_critical": True,
        },
    )


def join_coapplicant(
    case: Case, db, *, purposes=COAPPLICANT, refuse=(), contact: dict | None = COAPPLICANT_CONTACT
) -> Client:
    """Move the case to COAPPLICANT_PENDING and return the signed-in co-applicant."""
    db.expire_all()
    case.application.state = e.State.COAPPLICANT_PENDING
    db.commit()
    url = case.client.post("/me/coapplicant-link").json()["url"]
    client = open_link(url, "coapplicant")
    if purposes:
        assert consent(client, purposes, refuse).status_code == 200
        if contact:
            assert client.put("/me/contact", json=contact).status_code == 200
    return client


def audit(db, application: m.Application, kind: e.AuditEventType) -> list[dict]:
    db.expire_all()
    rows = db.scalars(
        select(m.AuditEvent)
        .where(m.AuditEvent.application_id == application.id, m.AuditEvent.event_type == kind)
        .order_by(m.AuditEvent.seq)
    )
    return [row.payload_json for row in rows]


@pytest.fixture
def case(staff, db) -> Case:
    case = open_case(staff, db, e.State.CONFIRMING)
    answer(db, case.application)
    return case


# --- The list --------------------------------------------------------------------------------


def test_CNF_01_every_field_is_listed_in_order_with_its_quote(case):
    items = case.client.get("/me/fields").json()["items"]
    assert [i["key"] for i in items] == list(ANSWERS)
    assert {i["key"]: i["value"] for i in items} == ANSWERS
    assert [i["key"] for i in items if i["critical"]] == CRITICAL
    assert items[0]["evidence_quote"] == "said Asha Rao"
    assert items[9]["options"] == ["PARENT", "SPOUSE", "SIBLING", "GUARDIAN", "OTHER"]
    assert (items[6]["min"], items[6]["max"]) == (10_000_000, 200_000_000)


def test_CNF_01_missing_and_manual_fields_are_listed_too(staff, db):
    case = open_case(staff, db, e.State.CONFIRMING)
    answer(db, case.application, {"tenure_months": None})
    items = {i["key"]: i for i in case.client.get("/me/fields").json()["items"]}
    assert len(items) == 13
    missing = items["applicant_name"]
    assert (missing["status"], missing["version"], missing["value"]) == ("MISSING", 0, None)
    manual = items["tenure_months"]
    assert (manual["status"], manual["version"], manual["value"]) == ("MANUAL", 1, None)


def test_CNF_01_the_newest_version_is_the_current_value(case, db):
    answer(db, case.application, {"coapplicant_income_monthly_paise": 1_500_000})
    items = {i["key"]: i for i in case.client.get("/me/fields").json()["items"]}
    field = items["coapplicant_income_monthly_paise"]
    assert (field["value"], field["version"]) == (1_500_000, 2)


# --- Edits -----------------------------------------------------------------------------------


def test_CNF_02_an_edit_adds_a_version_with_its_source(case, db):
    r = case.client.patch("/me/fields/tenure_months", json={"value": 48, "version": 1})
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["value"], body["version"], body["source"]) == (48, 2, "APPLICANT_EDIT")
    assert (body["status"], body["evidence_quote"]) == ("CANDIDATE", None)
    rows = db.scalars(
        select(m.FieldValue)
        .where(m.FieldValue.field_key == "tenure_months")
        .order_by(m.FieldValue.version)
    ).all()
    assert [row.value_json["value"] for row in rows] == [60, 48]
    assert audit(db, case.application, e.AuditEventType.FIELD_EDITED) == [
        {"field_key": "tenure_months", "version": 2}
    ]


def test_CNF_02_a_missing_field_is_filled_from_version_zero(staff, db):
    case = open_case(staff, db, e.State.CONFIRMING)
    r = case.client.patch("/me/fields/applicant_name", json={"value": " Asha  Rao ", "version": 0})
    assert (r.status_code, r.json()["value"], r.json()["version"]) == (200, "Asha Rao", 1)


def test_CNF_02_an_old_version_is_a_conflict(case):
    path = "/me/fields/tenure_months"
    assert case.client.patch(path, json={"value": 48, "version": 1}).status_code == 200
    late = case.client.patch(path, json={"value": 36, "version": 1})
    assert (late.status_code, late.json()["error"]["code"]) == (409, "VERSION_CONFLICT")


def test_CNF_02_two_racing_edits_have_one_winner(case):
    codes: list[int] = []

    def edit(value: int) -> None:
        client = Client()
        client.cookies.update(dict(case.client.cookies))
        r = client.patch("/me/fields/tenure_months", json={"value": value, "version": 1})
        codes.append(r.status_code)

    threads = [threading.Thread(target=edit, args=(v,)) for v in (36, 48)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(codes) == [200, 409]


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("tenure_months", 6),
        ("tenure_months", "sixty"),
        ("applicant_dob", "2015-01-01"),
        ("coapplicant_relation", "COUSIN"),
        ("applicant_name", "A"),
    ],
)
def test_CNF_02_an_invalid_value_is_refused_and_not_echoed(case, key, value):
    r = case.client.patch(f"/me/fields/{key}", json={"value": value, "version": 1})
    assert (r.status_code, r.json()["error"]["code"]) == (422, "VALIDATION_ERROR")
    assert r.json()["error"]["details"] == {"field": key}


def test_CNF_02_an_unknown_field_is_not_found(case):
    assert (
        case.client.patch("/me/fields/is_admin", json={"value": 1, "version": 0}).status_code == 404
    )


@pytest.mark.parametrize("state", [e.State.INTERVIEWING, e.State.DOCUMENTS, e.State.CHECKING])
def test_CNF_02_edits_are_only_open_while_confirming(case, db, state):
    case.application.state = state
    db.commit()
    r = case.client.patch("/me/fields/tenure_months", json={"value": 48, "version": 1})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "INVALID_TRANSITION")


# --- Confirmation ----------------------------------------------------------------------------


def test_CNF_03_each_critical_field_must_be_named_with_its_current_version(case, db):
    answer(db, case.application, {"tenure_months": 48})
    r = confirm(case.client, applicant_dob=None, tenure_months=1)
    assert r.status_code == 422
    assert r.json()["error"]["details"] == {"missing": ["applicant_dob", "tenure_months"]}
    db.expire_all()
    assert case.application.state == e.State.CONFIRMING
    assert db.scalars(select(m.FieldSnapshot)).all() == []
    assert not db.scalars(select(m.FieldValue).filter_by(status=e.FieldStatus.CONFIRMED)).all()


def test_CNF_03_confirm_all_cannot_be_left_out(case):
    r = case.client.post("/me/fields/confirm", json={"critical": {}, "confirm_non_critical": False})
    assert r.status_code == 422


@pytest.mark.parametrize(
    ("key", "value"), [("course_name", None), ("tenure_months", None), ("course_name", "x")]
)
def test_CNF_04_every_field_needs_a_valid_value(case, db, key, value):
    answer(db, case.application, {key: value})
    r = confirm(case.client)
    assert (r.status_code, r.json()["error"]["details"]) == (422, {"invalid": [key]})


def test_CNF_04_a_field_nobody_answered_blocks_confirmation(staff, db):
    case = open_case(staff, db, e.State.CONFIRMING)
    answer(db, case.application, {k: v for k, v in ANSWERS.items() if k != "course_name"})
    r = confirm(case.client)
    assert (r.status_code, r.json()["error"]["details"]) == (422, {"invalid": ["course_name"]})


def test_CNF_04_only_current_versions_become_confirmed(case, db):
    case.client.patch("/me/fields/tenure_months", json={"value": 48, "version": 1})
    assert confirm(case.client).status_code == 200
    rows = db.scalars(select(m.FieldValue).order_by(m.FieldValue.field_key, m.FieldValue.version))
    status = {(row.field_key, row.version): row.status for row in rows}
    assert status.pop(("tenure_months", 1)) == "CANDIDATE"
    assert len(status) == 13 and set(status.values()) == {"CONFIRMED"}


def test_CNF_05_confirmation_stores_one_snapshot_and_moves_on(case, db):
    r = confirm(case.client)
    assert (r.status_code, r.json()["state"], r.json()["next_step"]) == (
        200,
        "DOCUMENTS",
        "DOCUMENTS",
    )
    snapshot = db.scalars(select(m.FieldSnapshot)).one()
    assert snapshot.fields_json == ANSWERS
    schema = json.loads((ROOT / "contracts/fields.schema.json").read_text("utf-8"))
    jsonschema.validate(snapshot.fields_json, schema)
    [event] = audit(db, case.application, e.AuditEventType.FIELDS_CONFIRMED)
    assert event == {
        "event": "FIELDS_CONFIRMED",
        "from": "CONFIRMING",
        "to": "DOCUMENTS",
        "version": 1,
        "snapshot_id": str(snapshot.id),
    }
    person = db.get_one(m.Person, case.person.id)
    assert (person.full_name, person.dob.isoformat()) == ("Asha Rao", "2004-05-14")


def test_CNF_05_confirming_twice_changes_nothing(case, db):
    key = {"Idempotency-Key": "confirm-once"}
    versions = dict.fromkeys(CRITICAL, 1)
    body = {"critical": versions, "confirm_non_critical": True}
    first = case.client.post("/me/fields/confirm", json=body, headers=key)
    again = case.client.post("/me/fields/confirm", json=body, headers=key)
    assert first.json() == again.json()
    other = case.client.post("/me/fields/confirm", json=body)
    assert (other.status_code, other.json()["error"]["code"]) == (409, "INVALID_TRANSITION")
    assert len(db.scalars(select(m.FieldSnapshot)).all()) == 1


def test_CNF_05_an_edit_racing_a_confirmation_never_slips_in(case, db):
    """Either the edit lands first and the confirmation is stale, or the edit is too late."""
    results: dict[str, int] = {}

    def run(name: str, call) -> None:
        client = Client()
        client.cookies.update(dict(case.client.cookies))
        results[name] = call(client).status_code

    body = {"critical": dict.fromkeys(CRITICAL, 1), "confirm_non_critical": True}
    threads = [
        threading.Thread(
            target=run,
            args=(
                "edit",
                lambda c: c.patch("/me/fields/tenure_months", json={"value": 48, "version": 1}),
            ),
        ),
        threading.Thread(
            target=run, args=("confirm", lambda c: c.post("/me/fields/confirm", json=body))
        ),
    ]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert results in ({"edit": 200, "confirm": 422}, {"edit": 409, "confirm": 200})


def test_SEC_01_fields_belong_to_one_application(case, staff, db):
    other = open_case(staff, db, e.State.CONFIRMING)
    items = other.client.get("/me/fields").json()["items"]
    assert {i["status"] for i in items} == {"MISSING"}
    other.client.patch("/me/fields/tenure_months", json={"value": 12, "version": 0})
    with session_factory()() as fresh:
        mine = fresh.scalars(
            select(m.FieldValue).where(
                m.FieldValue.application_id == case.application.id,
                m.FieldValue.field_key == "tenure_months",
            )
        ).one()
    assert mine.value_json == {"value": 60}


def test_SEC_01_a_coapplicant_cannot_read_or_change_fields(case, db):
    answer(db, case.application)
    confirm(case.client)
    other = join_coapplicant(case, db)
    assert other.get("/me/fields").status_code == 403
    r = other.patch("/me/fields/tenure_months", json={"value": 12, "version": 1})
    assert r.status_code == 403
