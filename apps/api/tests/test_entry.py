"""ENT, CON, LOC and COA requirements (SDD section 6)."""

import re
from datetime import timedelta

import pytest
import time_machine
from sqlalchemy import select

from app.core.clock import now
from app.core.crypto import token_hash
from app.core.models import (
    AccessLink,
    Application,
    AuditEvent,
    Consent,
    DeviceCheck,
    FieldSnapshot,
    Person,
)
from tests.conftest import Client

APPLICANT = ["DATA_PROCESSING", "AI_INTERVIEW", "VIDEO_RECORDING", "LOCATION", "FACE_CHECK"]
COAPPLICANT = ["DATA_PROCESSING", "BUREAU_CHECK", "ACCOUNT_AGGREGATOR"]


def token_of(url: str) -> str:
    return url.rsplit("/", 1)[1]


def create(staff, **body) -> dict:
    response = staff("ADMIN").post("/staff/applications", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def open_link(url: str, role: str = "applicant") -> Client:
    client = Client(role)
    response = client.post("/links/exchange", json={"token": token_of(url)})
    assert response.status_code == 200, response.text
    return client


def consent(client: Client, purposes=APPLICANT, refuse=()):
    version = client.get("/me/consents").json()["text_version"]
    items = [{"purpose": p, "granted": p not in refuse} for p in purposes]
    return client.post(
        "/me/consents", json={"text_version": version, "language": "hi-IN", "items": items}
    )


@pytest.fixture
def created(staff) -> dict:
    return create(staff)


@pytest.fixture
def applicant(created) -> Client:
    return open_link(created["link"]["url"])


# --- Links -----------------------------------------------------------------------------------


def test_ENT_01_link_has_256_random_bits_and_only_the_hash_is_stored(created, db):
    token = token_of(created["link"]["url"])
    assert re.fullmatch(r"[A-Za-z0-9_-]{43,}", token)
    link = db.scalars(select(AccessLink)).one()
    assert link.token_hash == token_hash(token)
    stored = [str(v) for v in vars(link).values()] + [
        str(e.payload_json) for e in db.scalars(select(AuditEvent))
    ]
    assert not any(token in value for value in stored)


def test_ENT_01_only_an_admin_creates_applications(staff):
    for role in ("OFFICER", "AUDITOR"):
        assert staff(role).post("/staff/applications", json={}).status_code == 403


def test_SC_01_education_is_the_only_product(staff, created, db):
    assert db.scalars(select(Application)).one().product_code == "EDUCATION"
    bad = staff("ADMIN").post("/staff/applications", json={"product_code": "HOME"})
    assert bad.status_code == 422


def test_MOC_02_unknown_scenario_is_rejected(staff):
    bad = staff("ADMIN").post("/staff/applications", json={"scenario_id": "NOPE"})
    assert bad.status_code == 422


def test_ENT_02_exchange_sets_a_secure_http_only_cookie(created):
    client = Client()
    response = client.post("/links/exchange", json={"token": token_of(created["link"]["url"])})
    session, csrf = response.headers.get_list("set-cookie")
    assert "HttpOnly" in session and "Secure" in session and "SameSite=lax" in session
    assert "HttpOnly" not in csrf and "Secure" in csrf
    assert response.json() == {"role": "APPLICANT", "next_path": "/apply/consent"}
    assert client.get("/me/application").json()["next_step"] == "CONSENT"


def test_ENT_03_links_expire_after_seven_days(created, db):
    link = db.scalars(select(AccessLink)).one()
    assert timedelta(days=6, hours=23) < link.expires_at - now() <= timedelta(days=7)
    with time_machine.travel(now() + timedelta(days=7, seconds=1)):
        response = Client().post(
            "/links/exchange", json={"token": token_of(created["link"]["url"])}
        )
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "LINK_EXPIRED"
    assert created["public_ref"] not in response.text


def test_ENT_03_a_used_link_shows_no_applicant_data(created, applicant):
    response = Client().post("/links/exchange", json={"token": token_of(created["link"]["url"])})
    assert response.status_code == 410
    assert response.json()["error"]["code"] == "LINK_USED"
    assert created["public_ref"] not in response.text


def test_ENT_03_unknown_link_is_not_found():
    response = Client().post("/links/exchange", json={"token": "x" * 43})
    assert (response.status_code, response.json()["error"]["code"]) == (404, "NOT_FOUND")


def test_ENT_04_a_valid_cookie_resumes_with_the_same_link(created, applicant):
    consent(applicant)
    again = applicant.post("/links/exchange", json={"token": token_of(created["link"]["url"])})
    assert again.status_code == 200
    assert again.json()["next_path"] == "/apply/interview"


def test_ENT_04_a_replacement_link_revokes_the_old_link_and_session(created, applicant, staff):
    response = staff("ADMIN").post(
        f"/staff/applications/{created['id']}/links", json={"role": "APPLICANT"}
    )
    assert response.status_code == 201
    assert applicant.get("/me/application").status_code == 401
    assert open_link(response.json()["url"]).get("/me/application").status_code == 200


# --- Consent ---------------------------------------------------------------------------------


def test_CON_01_each_role_sees_its_own_separate_purposes(applicant):
    listed = applicant.get("/me/consents").json()
    assert listed["purposes"] == APPLICANT
    assert listed["required"] == ["DATA_PROCESSING"]
    assert listed["items"] == []


def test_CON_01_every_purpose_needs_an_answer(applicant):
    response = consent(applicant, APPLICANT[:-1])
    assert response.status_code == 422
    assert response.json()["error"]["details"]["missing"] == ["FACE_CHECK"]


def test_CON_01_a_role_cannot_answer_for_another_purpose(applicant):
    assert consent(applicant, [*APPLICANT, "BUREAU_CHECK"]).status_code == 422


def test_CON_02_an_outdated_consent_text_is_rejected(applicant):
    response = applicant.post(
        "/me/consents",
        json={
            "text_version": "old",
            "language": "en-IN",
            "items": [{"purpose": p, "granted": True} for p in APPLICANT],
        },
    )
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "CONSENT_TEXT_CHANGED"


def test_CON_06_the_on_screen_action_is_recorded_and_starts_the_journey(applicant, db):
    assert consent(applicant).status_code == 200
    rows = db.scalars(select(Consent)).all()
    assert {r.purpose for r in rows} == set(APPLICANT)
    assert {(r.method, r.language.value) for r in rows} == {("ON_SCREEN", "hi-IN")}
    view = applicant.get("/me/application").json()
    assert (view["state"], view["language"], view["next_step"]) == (
        "CONSENTED",
        "hi-IN",
        "INTERVIEW",
    )
    granted = db.scalars(select(AuditEvent).where(AuditEvent.event_type == "CONSENT_GRANTED")).all()
    assert len(granted) == 5


@pytest.mark.parametrize("refused", ["AI_INTERVIEW", "VIDEO_RECORDING", "FACE_CHECK", "LOCATION"])
def test_CON_03_an_optional_refusal_marks_officer_handling_and_does_not_block(applicant, refused):
    assert consent(applicant, refuse=[refused]).status_code == 200
    view = applicant.get("/me/application").json()
    assert view["officer_handling"] is True
    assert view["next_step"] == "INTERVIEW"


def test_CON_03_refusing_data_processing_explains_and_stays(applicant):
    response = consent(applicant, refuse=["DATA_PROCESSING"])
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "CONSENT_REQUIRED"
    assert applicant.get("/me/application").json()["state"] == "CREATED"


def test_CON_05_consent_can_be_viewed_and_withdrawn(applicant, db):
    consent(applicant)
    items = applicant.get("/me/consents").json()["items"]
    face = next(i for i in items if i["purpose"] == "FACE_CHECK")
    response = applicant.post(f"/me/consents/{face['id']}/withdraw")
    assert response.status_code == 200
    face = next(i for i in response.json()["items"] if i["purpose"] == "FACE_CHECK")
    assert face["withdrawn_at"] is not None
    assert db.scalar(select(AuditEvent).where(AuditEvent.event_type == "CONSENT_WITHDRAWN"))
    from app.entry.consent import has_consent

    application = db.scalars(select(Application)).one()
    assert has_consent(db, application.id, "FACE_CHECK") is False
    assert has_consent(db, application.id, "LOCATION") is True


def test_CON_05_withdrawing_data_processing_withdraws_the_application(applicant):
    consent(applicant)
    items = applicant.get("/me/consents").json()["items"]
    row = next(i for i in items if i["purpose"] == "DATA_PROCESSING")
    applicant.post(f"/me/consents/{row['id']}/withdraw")
    assert applicant.get("/me/application").json()["state"] == "WITHDRAWN"


@pytest.mark.parametrize("state", ["ACCEPTED", "DISBURSED_SIMULATED"])
def test_CON_05_consent_can_still_be_withdrawn_after_acceptance(applicant, db, state):
    consent(applicant)
    db.query(Application).update({"state": state})
    db.commit()
    items = applicant.get("/me/consents").json()["items"]
    row = next(i for i in items if i["purpose"] == "DATA_PROCESSING")
    response = applicant.post(f"/me/consents/{row['id']}/withdraw")
    assert response.status_code == 200
    row = next(i for i in response.json()["items"] if i["purpose"] == "DATA_PROCESSING")
    assert row["withdrawn_at"] is not None
    assert applicant.get("/me/application").json()["state"] == state  # the loan stays on record


# --- Location --------------------------------------------------------------------------------

MUMBAI = {"lat": 19.076, "lng": 72.8777, "accuracy_m": 20}


def check(client, place, session_type="INTERVIEW", **kw):
    return client.post("/me/device-checks", json={"session_type": session_type, **place}, **kw)


def test_LOC_01_location_is_stored_once_per_check(applicant, db):
    consent(applicant)
    assert check(applicant, MUMBAI).json() == {"result": "OK", "demo_override": False}
    row = db.scalars(select(DeviceCheck)).one()
    assert (row.lat, row.lng, row.result) == (19.076, 72.8777, "OK")


def test_CON_04_location_needs_location_consent(applicant):
    consent(applicant, refuse=["LOCATION"])
    response = check(applicant, MUMBAI)
    assert (response.status_code, response.json()["error"]["code"]) == (403, "CONSENT_REQUIRED")


@pytest.mark.parametrize(
    ("place", "result"),
    [
        ((28.6139, 77.2090), "OK"),  # Delhi
        ((22.5726, 88.3639), "OK"),  # Kolkata
        ((13.0827, 80.2707), "OK"),  # Chennai
        ((8.0883, 77.5385), "OK"),  # Kanyakumari
        ((11.6234, 92.7265), "OK"),  # Port Blair
        ((34.0837, 74.7973), "OK"),  # Srinagar
        ((27.0844, 93.6053), "OK"),  # Itanagar
        ((27.7172, 85.3240), "LOCATION_REVIEW"),  # Kathmandu
        ((23.8103, 90.4125), "LOCATION_REVIEW"),  # Dhaka
        ((6.9271, 79.8612), "LOCATION_REVIEW"),  # Colombo
        ((31.5204, 74.3587), "LOCATION_REVIEW"),  # Lahore
        ((51.5074, -0.1278), "LOCATION_REVIEW"),  # London
    ],
)
def test_LOC_02_a_place_outside_india_is_flagged(applicant, place, result):
    consent(applicant)
    body = check(applicant, {"lat": place[0], "lng": place[1], "accuracy_m": 30}).json()
    assert body["result"] == result


def test_LOC_02_a_foreign_ip_is_flagged(applicant, providers, db):
    consent(applicant)
    providers.ip_country = type("Abroad", (), {"country": lambda self, ip: "US"})()
    assert check(applicant, MUMBAI).json()["result"] == "LOCATION_REVIEW"
    assert db.scalars(select(Application)).one().flags == ["LOCATION_REVIEW"]


def test_LOC_02_a_new_good_check_clears_the_flag(applicant, db):
    consent(applicant)
    check(applicant, {"lat": 51.5, "lng": 0.0, "accuracy_m": 30})
    check(applicant, MUMBAI)
    assert db.scalars(select(Application)).one().flags == []


def test_LOC_02_the_demo_override_is_visible(applicant, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "demo_location_override", True)
    consent(applicant)
    body = check(applicant, {"lat": 51.5, "lng": 0.0, "accuracy_m": 30}).json()
    assert body == {"result": "OK", "demo_override": True}
    assert applicant.get("/me/application").json()["demo_location_override"] is True


def test_LOC_01_missing_coordinates_are_recorded_as_unavailable(applicant):
    consent(applicant)
    assert check(applicant, {}).json()["result"] == "UNAVAILABLE"


# --- Contact ---------------------------------------------------------------------------------

CONTACT = {"phone": "9000000001", "email": "asha@demo.example", "pan": "ABCZE1234F"}


def test_SEC_03_contact_is_encrypted_at_rest_and_masked_in_views(applicant, db, admin_engine):
    consent(applicant)
    response = applicant.put("/me/contact", json=CONTACT)
    assert response.json() == {
        "phone_masked": "******0001",
        "email_masked": "a***@demo.example",
        "pan_masked": "******234F",
    }
    person = db.scalars(select(Person)).one()
    assert (person.phone_enc, person.pan_enc) == (CONTACT["phone"], CONTACT["pan"])
    with admin_engine.connect() as conn:
        raw = str(conn.exec_driver_sql("SELECT * FROM people").all())
    assert not any(value in raw for value in CONTACT.values())


def test_section_14_1_a_real_pan_shape_is_refused(applicant):
    consent(applicant)
    response = applicant.put("/me/contact", json={**CONTACT, "pan": "ABCPE1234F"})
    assert response.status_code == 422
    assert "ABCPE1234F" not in response.text


# --- Co-applicant ----------------------------------------------------------------------------


@pytest.fixture
def coapplicant(applicant, db) -> Client:
    consent(applicant)
    db.query(Application).update({"state": "COAPPLICANT_PENDING"})
    db.commit()
    response = applicant.post("/me/coapplicant-link")
    assert response.status_code == 201, response.text
    assert "/co/" in response.json()["url"]
    return open_link(response.json()["url"], "coapplicant")


def test_COA_01_the_coapplicant_link_waits_for_the_right_step(applicant):
    consent(applicant)
    response = applicant.post("/me/coapplicant-link")
    assert (response.status_code, response.json()["error"]["code"]) == (409, "INVALID_TRANSITION")


def test_COA_01_the_coapplicant_gives_their_own_consent(coapplicant, applicant, db):
    listed = coapplicant.get("/me/consents").json()
    assert (listed["purposes"], listed["items"]) == (COAPPLICANT, [])
    assert consent(coapplicant, COAPPLICANT).status_code == 200
    people = {p.role.value: p.id for p in db.scalars(select(Person))}
    owners = {
        c.person_id for c in db.scalars(select(Consent).where(Consent.purpose == "BUREAU_CHECK"))
    }
    assert owners == {people["COAPPLICANT"]}
    progress = applicant.get("/me/application").json()["coapplicant"]
    assert progress == {"invited": True, "consented": True, "completed": False}


def test_COA_01_the_two_sessions_do_not_mix(coapplicant, applicant):
    assert coapplicant.get("/me/application").json()["role"] == "COAPPLICANT"
    assert coapplicant.post("/me/withdraw").status_code == 403
    coapplicant.role = "applicant"
    assert coapplicant.get("/me/application").status_code == 401


def test_COA_01_the_confirmed_name_reaches_the_coapplicant_record(applicant, db):
    consent(applicant)
    application = db.scalars(select(Application)).one()
    application.state = "COAPPLICANT_PENDING"
    snapshot = {"coapplicant_name": "Ravi Rao"}
    db.add(FieldSnapshot(application_id=application.id, version=1, fields_json=snapshot))
    db.commit()
    applicant.post("/me/coapplicant-link")
    names = {p.role.value: p.full_name for p in db.scalars(select(Person))}
    assert names["COAPPLICANT"] == "Ravi Rao"


def test_COA_01_a_second_invitation_replaces_the_first(coapplicant, applicant):
    assert applicant.post("/me/coapplicant-link").status_code == 201
    assert coapplicant.get("/me/application").status_code == 401


# --- Withdraw --------------------------------------------------------------------------------


def test_section_3_1_an_applicant_can_withdraw_once(applicant):
    assert applicant.post("/me/withdraw").json()["state"] == "WITHDRAWN"
    again = applicant.post("/me/withdraw")
    assert (again.status_code, again.json()["error"]["code"]) == (409, "INVALID_TRANSITION")


def test_ENT_03_an_unopened_application_expires(created, db):
    from app.entry.service import expire_unopened

    with time_machine.travel(now() + timedelta(days=8)):
        assert expire_unopened(db) == 1
        db.commit()
    assert db.scalars(select(Application)).one().state == "EXPIRED"


def test_VOI_05_language_can_be_changed(applicant):
    assert applicant.put("/me/language", json={"language": "mr-IN"}).json()["language"] == "mr-IN"
