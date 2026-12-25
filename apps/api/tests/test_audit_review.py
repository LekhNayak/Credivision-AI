"""The auditor (SDD 9.3)."""

import json

import pytest
from sqlalchemy import select

from app.core import enums as e
from app.core import models as m
from app.providers.video import FakeVideo
from tests.conftest import Client
from tests.test_kyc import captured, complete, join, row, started
from tests.test_staff import case_in, claimed, error, url
from tests.test_verification import audit


@pytest.fixture
def officer(staff) -> Client:
    return staff("OFFICER")


def passed(staff, db, officer):
    """A case that went through the whole call and waits for the auditor."""
    case = case_in(staff, db, e.State.CREDIT_REVIEW, pan="MISMATCH")
    claimed(officer, case)
    approved = officer.post(
        url(case, "/credit-review"),
        json={"outcome": "APPROVE", "reason_codes": ["IDENTITY_ACCEPTED"], "notes": "ok"},
    )
    assert approved.status_code == 200, approved.text
    session = started(officer, case)
    join(case)
    captured(officer, session)
    assert complete(officer, session).status_code == 200
    db.expire_all()
    return case, session


def review(client, case, outcome="PASS", reasons=None, notes=None):
    reasons = reasons or (["SESSION_ACCEPTED"] if outcome == "PASS" else ["RECORDING_UNCLEAR"])
    return client.post(
        url(case, "/audit-review"),
        json={"outcome": outcome, "reason_codes": reasons, "notes": notes},
    )


def test_AUD_02_the_auditor_sees_recording_checklist_officer_and_checks(staff, db, officer):
    case, session = passed(staff, db, officer)
    auditor = staff("AUDITOR")
    queue = auditor.get("/staff/queues/AUDIT").json()["items"]
    assert [item["id"] for item in queue] == [str(case.application.id)]
    view = auditor.get(url(case)).json()
    kyc = next(r for r in view["reviews"] if r["type"] == "KYC")
    assert kyc["reviewer_name"] == "Officer" and len(kyc["checklist"]) == 10
    assert view["kyc_sessions"][0]["officer_name"] == "Officer"
    assert {c["type"] for c in view["checks"]} >= {"FACE_MATCH", "LIVENESS"}
    link = auditor.get(f"/staff/kyc-sessions/{session['id']}/recording")
    assert link.status_code == 200, link.text
    assert "recordings/" not in link.text
    assert auditor.get(link.json()["url"]).content.startswith(b"SIMULATED")
    assert auditor.get(url(case, "/audit/verify")).json()["ledger_backend"] == "fake"


def test_AUD_01_an_officer_who_became_auditor_cannot_audit_their_own_case(staff, db, officer):
    case, _ = passed(staff, db, officer)
    user = db.scalar(select(m.StaffUser).where(m.StaffUser.email == "officer@demo.example"))
    user.role = e.StaffRole.AUDITOR
    db.commit()
    for outcome in ("PASS", "RETURN"):
        assert error(review(officer, case, outcome, notes="x")) == (403, "SAME_PERSON")
    db.expire_all()
    assert case.application.state == "AUDIT_QUEUED"


def test_AUD_01_a_credit_reviewer_cannot_audit_either(staff, db, officer):
    case, _ = passed(staff, db, officer)
    second = staff("AUDITOR", "second@demo.example")
    credit = db.scalar(select(m.Review).where(m.Review.type == e.ReviewType.CREDIT))
    user = db.scalar(select(m.StaffUser).where(m.StaffUser.email == "second@demo.example"))
    credit.reviewer_id = user.id
    db.commit()
    assert error(review(second, case)) == (403, "SAME_PERSON")


def test_AUD_03_a_pass_releases_the_offer_in_the_same_transaction(staff, db, officer):
    case, _ = passed(staff, db, officer)
    assert case.client.get("/me/offer").status_code == 404
    response = review(staff("AUDITOR"), case)
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "OFFERED"
    assert case.client.get("/me/offer").status_code == 200
    [payload] = audit(db, case.application, e.AuditEventType.AUDIT_COMPLETED)
    assert payload["outcome"] == "PASS"
    assert len(audit(db, case.application, e.AuditEventType.OFFER_ISSUED)) == 1


def test_AUD_03_no_pass_and_no_offer_before_the_recording_is_stored(staff, db, officer, providers):
    class SlowVideo(FakeVideo):
        simulated = False  # a real recording is hashed only when the server says it is ready

    providers.video = SlowVideo(providers.storage)
    case, _ = passed(staff, db, officer)
    assert error(review(staff("AUDITOR"), case)) == (409, "RECORDING_PENDING")
    db.expire_all()
    assert case.application.state == "AUDIT_QUEUED"
    assert db.scalars(select(m.Offer)).all() == []


def test_AUD_04_a_return_needs_a_reason_and_makes_a_new_kyc_task(staff, db, officer):
    case, first = passed(staff, db, officer)
    auditor = staff("AUDITOR")
    assert review(auditor, case, "RETURN").status_code == 422
    response = review(auditor, case, "RETURN", notes="The face is too dark")
    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["state"], body["claimed_by"]) == ("KYC_QUEUED", None)
    assert "KYC_RETURNED" in body["flags"]
    queue = officer.get("/staff/queues/KYC_RETURNED").json()["items"]
    assert [item["id"] for item in queue] == [str(case.application.id)]
    [payload] = audit(db, case.application, e.AuditEventType.AUDIT_COMPLETED)
    assert "too dark" not in json.dumps(payload)
    claimed(officer, case)
    assert started(officer, case)["id"] != first["id"]
    assert row(db, first).status == "PASSED"


def test_section_14_3_staff_audit_payloads_hold_no_names_notes_or_values(staff, db, officer):
    case, _ = passed(staff, db, officer)
    assert review(staff("AUDITOR"), case, notes="Looks right for Asha").status_code == 200
    db.expire_all()
    stored = json.dumps([row_.payload_json for row_ in db.scalars(select(m.AuditEvent))])
    for secret in ("Asha", "Ravi", "Looks right", "ABCZE1234F", "9000000001", "documents/"):
        assert secret not in stored


def test_section_3_1_only_a_case_in_the_audit_queue_can_be_reviewed(staff, db):
    case = case_in(staff, db, e.State.KYC_QUEUED)
    assert error(review(staff("AUDITOR"), case)) == (409, "INVALID_TRANSITION")
