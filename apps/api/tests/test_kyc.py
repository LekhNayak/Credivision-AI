"""The officer KYC call (SDD 9.2)."""

import json
import uuid
from io import BytesIO

import pytest
from PIL import Image
from sqlalchemy import select

from app.core import enums as e
from app.core import models as m
from app.core.db import session_factory
from app.core.reasons import ChecklistItem
from app.kyc.rooms import on_room_event
from app.verification import synthetic
from tests.conftest import Client
from tests.test_entry import CONTACT
from tests.test_staff import case_in, claimed, error, url
from tests.test_verification import audit, open_case

ALL = {item.value: True for item in ChecklistItem}
PHOTO = synthetic.selfie()
CARD = synthetic.pan_card("Asha Rao", "2004-05-14", CONTACT["pan"])


@pytest.fixture
def officer(staff) -> Client:
    return staff("OFFICER")


@pytest.fixture
def queued(staff, db, officer):
    case = case_in(staff, db, e.State.KYC_QUEUED)
    claimed(officer, case)
    return case


def start(officer, case):
    return officer.post(url(case, "/kyc-sessions"))


def started(officer, case) -> dict:
    response = start(officer, case)
    assert response.status_code == 201, response.text
    return response.json()


def join(case):
    check = case.client.post(
        "/me/device-checks",
        json={"session_type": "KYC", "lat": 18.52, "lng": 73.85, "accuracy_m": 20},
    )
    assert check.status_code == 200, check.text
    return case.client.post("/me/kyc/join")


def capture(officer, session, kind, data):
    return officer.post(
        f"/staff/kyc-sessions/{session['id']}/captures",
        data={"type": kind},
        files={"file": ("frame.png", data, "image/png")},
    )


def captured(officer, session) -> None:
    for kind, data in (("KYC_CUSTOMER_PHOTO", PHOTO), ("KYC_PAN_IMAGE", CARD)):
        response = capture(officer, session, kind, data)
        assert response.status_code == 200, response.text


def complete(officer, session, outcome="PASS", checklist=ALL, reasons=None, notes=None):
    reasons = (
        reasons
        or {
            "PASS": ["CHECKLIST_COMPLETE"],
            "FAIL": ["PROMPTING_OBSERVED"],
            "DROPPED": ["CALL_DROPPED"],
        }[outcome]
    )
    return officer.post(
        f"/staff/kyc-sessions/{session['id']}/complete",
        json={
            "outcome": outcome,
            "checklist": checklist,
            "reason_codes": reasons,
            "notes": notes,
        },
    )


def row(db, session) -> m.KycSession:
    db.expire_all()
    return db.get_one(m.KycSession, uuid.UUID(session["id"]))


# --- Starting --------------------------------------------------------------------------------


def test_KYC_01_starting_needs_the_claim_and_a_queued_case(staff, db, officer):
    case = case_in(staff, db, e.State.KYC_QUEUED)
    assert error(start(officer, case)) == (409, "CLAIM_REQUIRED")
    claimed(officer, case)
    session = started(officer, case)
    assert session["status"] == "IN_CALL"
    assert session["officer_name"] == "Officer"
    assert session["livekit"]["simulated"] is True
    assert session["livekit"]["room_name"] == f"kyc-{session['id']}"
    assert session["recording"]["status"] == "NOT_RECORDED"
    assert session["applicant_joined"] is False
    assert len(session["checklist_items"]) == 10
    assert error(start(officer, case)) == (409, "INVALID_TRANSITION")


def test_KYC_01_no_call_without_the_applicants_consent(staff, db, officer):
    case = open_case(staff, db, e.State.KYC_QUEUED, refuse=["LOCATION", "VIDEO_RECORDING"])
    claimed(officer, case)
    response = start(officer, case)
    assert error(response) == (409, "APPLICANT_CONSENT_MISSING")
    assert set(response.json()["error"]["details"]["purposes"]) == {"LOCATION", "VIDEO_RECORDING"}


@pytest.mark.parametrize("language", ["en-IN", "hi-IN", "mr-IN"])
def test_KYC_03_at_least_three_varied_questions_and_a_random_phrase(staff, db, officer, language):
    seen_questions, seen_phrases = set(), set()
    for _ in range(4):
        case = case_in(staff, db, e.State.KYC_QUEUED)
        case.application.language = language
        db.commit()
        claimed(officer, case)
        session = started(officer, case)
        questions = session["questions"]
        assert len(set(questions)) == len(questions) >= 3
        assert not any("{" in q for q in questions)
        assert 3 <= len(session["phrase"].split()) <= 4
        assert session["phrase"].isascii() == (language == "en-IN")
        seen_questions.update(questions)
        seen_phrases.add(session["phrase"])
    assert len(seen_questions) > 3 and len(seen_phrases) > 1


def test_KYC_08_a_dropped_call_gives_a_completely_new_session(staff, db, officer, queued):
    first = started(officer, queued)
    join(queued)
    response = complete(officer, first, "DROPPED", checklist={})
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "DROPPED" and response.json()["livekit"] is None
    assert response.json()["recording"]["status"] == "STORED"
    second = started(officer, queued)
    assert second["id"] != first["id"]
    assert second["livekit"]["room_name"] != first["livekit"]["room_name"]
    assert second["applicant_joined"] is False
    assert len(audit(db, queued.application, e.AuditEventType.KYC_DROPPED)) == 1
    assert db.scalars(select(m.Review)).all() == []


# --- Joining ---------------------------------------------------------------------------------


def test_KYC_02_joining_needs_a_fresh_location_and_starts_the_recording(db, officer, queued):
    assert error(queued.client.post("/me/kyc/join")) == (409, "INVALID_TRANSITION")
    session = started(officer, queued)
    refused = queued.client.post("/me/kyc/join")
    assert error(refused) == (409, "KYC_NOT_READY")
    assert refused.json()["error"]["details"]["reason"] == "LOCATION_NEEDED"
    response = join(queued)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["session_id"] == session["id"] and body["recording"] is True
    assert body["livekit"]["room_name"] == session["livekit"]["room_name"]
    saved = row(db, session)
    assert saved.started_at and saved.egress_id and saved.location_json["lat"] == 18.52
    again = queued.client.post("/me/kyc/join")
    assert again.status_code == 200
    assert again.json()["livekit"]["room_name"] == body["livekit"]["room_name"]
    assert row(db, session).egress_id == saved.egress_id
    seen = officer.get(f"/staff/kyc-sessions/{session['id']}").json()
    assert seen["applicant_joined"] is True and seen["location"]["result"] == "OK"
    assert seen["recording"]["status"] == "IN_PROGRESS"


def test_LOC_02_a_location_outside_india_blocks_the_call(officer, queued):
    started(officer, queued)
    queued.client.post(
        "/me/device-checks",
        json={"session_type": "KYC", "lat": 51.5, "lng": -0.1, "accuracy_m": 20},
    )
    response = queued.client.post("/me/kyc/join")
    assert response.json()["error"]["details"]["reason"] == "LOCATION_REVIEW"


def test_SEC_01_the_auditor_gets_no_room_token(staff, officer, queued):
    session = started(officer, queued)
    assert staff("AUDITOR").get(f"/staff/kyc-sessions/{session['id']}").json()["livekit"] is None
    other = staff("OFFICER", "second@demo.example")
    assert other.get(f"/staff/kyc-sessions/{session['id']}").json()["livekit"] is None


# --- Captures --------------------------------------------------------------------------------


def test_KYC_04_captures_are_clean_audited_and_compared(db, officer, queued, providers):
    session = started(officer, queued)
    join(queued)
    photo = capture(officer, session, "KYC_CUSTOMER_PHOTO", PHOTO).json()
    assert photo["customer_photo"]["sha256"] and photo["pan_image"] is None
    assert photo["liveness"]["simulated"] is True and photo["liveness"]["calibrated"] is False
    assert photo["face_match"]["result"]["reason"] == "NO_DOCUMENT_PHOTO"
    both = capture(officer, session, "KYC_PAN_IMAGE", CARD).json()
    assert both["pan_image"]["person_role"] == "APPLICANT"
    assert both["face_match"]["status"] == "OK"  # matched again with the card from the call
    saved = db.get_one(m.Document, uuid.UUID(both["pan_image"]["id"]))
    assert saved.storage_key.startswith("documents/") and providers.storage.get(saved.storage_key)
    assert len(audit(db, queued.application, e.AuditEventType.KYC_EVIDENCE_CAPTURED)) == 2


def test_DOC_04_a_bad_capture_is_422_with_the_reject_code(officer, queued):
    session = started(officer, queued)
    black = BytesIO()
    Image.new("RGB", (800, 600)).save(black, "PNG")
    response = capture(officer, session, "KYC_CUSTOMER_PHOTO", black.getvalue())
    assert response.status_code == 422
    assert response.json()["error"]["details"]["reject_code"] in ("POOR_LIGHT", "BLURRED")
    pdf = capture(officer, session, "KYC_PAN_IMAGE", b"%PDF-1.4")
    assert pdf.json()["error"]["details"]["reject_code"] == "UNSUPPORTED_TYPE"


def test_FAC_03_a_no_match_never_fails_the_session(officer, queued, providers):
    from app.core.interfaces import FaceMatchResult
    from app.providers.fakes import FakeFace

    providers.face = FakeFace(
        FaceMatchResult(result=e.FaceResult.NO_MATCH, score=0.1, model_version="fake-face-1")
    )
    session = started(officer, queued)
    join(queued)
    captured(officer, session)
    response = complete(officer, session)
    assert response.json()["status"] == "PASSED"


# --- Completing ------------------------------------------------------------------------------


def test_KYC_09_passing_needs_every_item_both_captures_and_a_recording(db, officer, queued):
    session = started(officer, queued)
    partial = {**ALL, "NO_PROMPTING": False}
    partial.pop("DOB_MATCHES")
    response = complete(officer, session, checklist=partial)
    assert response.status_code == 422
    assert set(response.json()["error"]["details"]["missing"]) == {"NO_PROMPTING", "DOB_MATCHES"}
    response = complete(officer, session)
    assert error(response) == (409, "KYC_EVIDENCE_MISSING")
    assert set(response.json()["error"]["details"]["missing"]) == {
        "CUSTOMER_PHOTO",
        "PAN_IMAGE",
        "APPLICANT_JOINED",
        "RECORDING",
    }
    join(queued)
    captured(officer, session)
    db.refresh(queued.application)
    queued.application.set_flag(e.Flag.KYC_RETURNED)
    db.commit()
    response = complete(officer, session, notes="All fine")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "PASSED" and response.json()["ended_at"]
    assert response.json()["recording"]["sha256"]
    db.expire_all()
    assert queued.application.state == "AUDIT_QUEUED"
    assert queued.application.flags == []
    [review] = db.scalars(select(m.Review)).all()
    assert (review.type, review.outcome) == ("KYC", "PASS")
    assert review.checklist_json == ALL
    [payload] = audit(db, queued.application, e.AuditEventType.KYC_COMPLETED)
    assert "All fine" not in json.dumps(payload) and payload["outcome"] == "PASS"
    assert error(complete(officer, session)) == (409, "INVALID_TRANSITION")


def test_KYC_08_a_page_that_loads_while_the_call_drops_still_works(db, officer, queued):
    """The page reads the application, the call drops, then the page looks for the session."""
    session = started(officer, queued)
    row(db, session).status = "DROPPED"  # the case itself still says KYC_IN_CALL
    db.commit()
    response = queued.client.get("/me/application")
    assert response.status_code == 200, response.text
    assert response.json()["kyc"] == {"can_join": False, "blocked_reason": "WAITING_FOR_OFFICER"}


def test_CON_05_a_pass_needs_the_recording_consent_until_the_end(officer, queued):
    session = started(officer, queued)
    join(queued)
    captured(officer, session)
    items = queued.client.get("/me/consents").json()["items"]
    consent_id = next(i["id"] for i in items if i["purpose"] == "VIDEO_RECORDING")
    assert queued.client.post(f"/me/consents/{consent_id}/withdraw").status_code == 200
    assert error(complete(officer, session)) == (409, "APPLICANT_CONSENT_MISSING")
    assert complete(officer, session, "DROPPED").status_code == 200


def test_KYC_06_prompting_fails_the_session_with_notes(db, officer, queued):
    session = started(officer, queued)
    assert complete(officer, session, "FAIL", checklist={}).status_code == 422
    response = complete(officer, session, "FAIL", checklist={}, notes="Someone was reading out")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "FAILED"
    db.expire_all()
    assert queued.application.state == "DECLINED"
    [review] = db.scalars(select(m.Review)).all()
    assert review.reason_codes == ["PROMPTING_OBSERVED"]


def test_KYC_07_a_video_server_error_never_blocks_the_outcome(officer, queued, providers):
    def boom(*_):
        raise RuntimeError("down")

    session = started(officer, queued)
    join(queued)
    providers.video.stop_recording = boom
    providers.video.close_room = boom
    assert complete(officer, session, "DROPPED", checklist={}).status_code == 200


def test_OFF_06_only_the_leading_officer_can_capture_or_pass(staff, officer, queued):
    session = started(officer, queued)
    assert officer.post(url(queued, "/release")).status_code == 200
    other = staff("OFFICER", "second@demo.example")
    claimed(other, queued)
    assert error(capture(other, session, "KYC_CUSTOMER_PHOTO", PHOTO)) == (
        403,
        "NOT_SESSION_OFFICER",
    )
    assert error(complete(other, session)) == (403, "NOT_SESSION_OFFICER")
    assert complete(other, session, "DROPPED", checklist={}).status_code == 200


# --- Room events -----------------------------------------------------------------------------


def event(providers, room: str, name: str, identity: str = "") -> None:
    with session_factory().begin() as db:
        on_room_event(db, room, name, identity, providers)


@pytest.mark.parametrize("name", ["participant_left", "room_finished"])
def test_KYC_08_a_lost_connection_drops_the_session(db, officer, queued, providers, name):
    session = started(officer, queued)
    join(queued)
    room = session["livekit"]["room_name"]
    event(providers, room, "participant_left", f"officer-{uuid.uuid4()}")
    event(providers, "interview-x", name, f"applicant-{queued.person.id}")
    event(providers, room, "participant_joined", f"applicant-{queued.person.id}")
    assert row(db, session).status == "IN_CALL"
    identity = f"applicant-{queued.person.id}" if name == "participant_left" else ""
    event(providers, room, name, identity)
    event(providers, room, name, identity)
    assert row(db, session).status == "DROPPED"
    assert row(db, session).recording_sha256
    assert queued.application.state == "KYC_QUEUED"
    assert len(audit(db, queued.application, e.AuditEventType.KYC_DROPPED)) == 1
