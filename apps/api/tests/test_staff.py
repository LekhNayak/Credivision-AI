"""Officer queues, claims, the case page, credit review and staff security (SDD 9.1, SEC-01)."""

import json
import re
import uuid
from datetime import timedelta

import pytest
import time_machine
from sqlalchemy import select

from app.core import enums as e
from app.core import models as m
from app.core.clock import now
from app.decision.service import decide
from app.main import app
from tests.conftest import Client
from tests.test_decision_engine import FIELDS, checks
from tests.test_entry import CONTACT, create, open_link
from tests.test_offers import in_parallel
from tests.test_verification import audit, open_case


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def case_in(staff, db, state: e.State, **checks_given):
    """A consented applicant with confirmed fields, placed in a state. A decision is made if
    checks are given (CREDIT_REVIEW)."""
    case = open_case(staff, db, e.State.CHECKING)
    case.person.full_name = "Asha Rao"
    db.add(m.FieldSnapshot(application_id=case.application.id, version=1, fields_json=FIELDS))
    db.commit()
    if checks_given:
        decide(db, case.application, checks(**checks_given))
        db.commit()
    db.expire_all()
    case.application.state = state
    db.commit()
    return case


def refer(staff, db):
    """A referred case that has terms."""
    return case_in(staff, db, e.State.CREDIT_REVIEW, pan="MISMATCH")


def url(case, tail: str = "") -> str:
    return f"/staff/applications/{case.application.id}{tail}"


def claimed(officer: Client, case) -> Client:
    response = officer.post(url(case, "/claim"))
    assert response.status_code == 200, response.text
    return officer


def approve(officer, case, **body):
    return officer.post(
        url(case, "/credit-review"),
        json={"outcome": "APPROVE", "reason_codes": ["IDENTITY_ACCEPTED"], "notes": "ok", **body},
    )


@pytest.fixture
def officer(staff) -> Client:
    return staff("OFFICER")


# --- Queues ----------------------------------------------------------------------------------


def test_OFF_01_queues_are_sorted_by_waiting_time_and_split_by_kind(staff, db, officer):
    newer = refer(staff, db)
    older = refer(staff, db)
    older.application.state_changed_at = now() - timedelta(hours=2)
    kyc = case_in(staff, db, e.State.KYC_QUEUED)
    in_call = case_in(staff, db, e.State.KYC_IN_CALL)
    returned = case_in(staff, db, e.State.KYC_QUEUED)
    returned.application.set_flag(e.Flag.KYC_RETURNED)
    human = case_in(staff, db, e.State.INTERVIEWING)
    human.application.set_flag(e.Flag.HUMAN_REQUESTED)
    late = case_in(staff, db, e.State.CHECKING)
    late.application.set_flag(e.Flag.HUMAN_REQUESTED)
    db.commit()

    def ids(kind):
        response = officer.get(f"/staff/queues/{kind}")
        assert response.status_code == 200, response.text
        return [item["id"] for item in response.json()["items"]]

    assert ids("CREDIT_REVIEW") == [str(older.application.id), str(newer.application.id)]
    assert set(ids("KYC")) == {str(kyc.application.id), str(in_call.application.id)}
    assert ids("KYC_RETURNED") == [str(returned.application.id)]
    assert ids("HUMAN_REQUEST") == [str(human.application.id)]
    item = officer.get("/staff/queues/CREDIT_REVIEW").json()["items"][0]
    assert item["applicant_name"] == "Asha Rao"
    assert item["claimed_by"] is None and item["claimed_by_me"] is False


def test_SEC_01_officers_and_auditors_see_only_their_queues(staff, db, officer):
    auditor = staff("AUDITOR")
    assert officer.get("/staff/queues/AUDIT").status_code == 403
    assert auditor.get("/staff/queues/AUDIT").status_code == 200
    for kind in ("CREDIT_REVIEW", "KYC", "KYC_RETURNED", "HUMAN_REQUEST"):
        assert auditor.get(f"/staff/queues/{kind}").status_code == 403


# --- Claims ----------------------------------------------------------------------------------


def test_OFF_06_a_claimed_case_is_locked_until_15_minutes_without_activity(staff, db, officer):
    case = refer(staff, db)
    other = staff("OFFICER", "second@demo.example")
    first = claimed(officer, case).get(url(case)).json()
    assert first["claimed_by_me"] is True and first["claimed_by"] == "Officer"
    assert error(other.post(url(case, "/claim"))) == (409, "CASE_CLAIMED")
    assert other.get(url(case)).json()["claimed_by_me"] is False
    with time_machine.travel(now() + timedelta(minutes=14), tick=False):
        assert officer.get(url(case)).status_code == 200  # activity refreshes the claim
    with time_machine.travel(now() + timedelta(minutes=28), tick=False):
        assert error(other.post(url(case, "/claim"))) == (409, "CASE_CLAIMED")
    with time_machine.travel(now() + timedelta(minutes=30), tick=False):
        assert error(approve(officer, case)) == (409, "CLAIM_REQUIRED")
        assert other.post(url(case, "/claim")).json()["claimed_by_me"] is True
    events = audit(db, case.application, e.AuditEventType.CASE_CLAIMED)
    assert len(events) == 2


def test_OFF_06_release_frees_the_case_and_is_audited(staff, db, officer):
    case = refer(staff, db)
    other = staff("OFFICER", "second@demo.example")
    claimed(officer, case)
    assert error(other.post(url(case, "/release"))) == (409, "CLAIM_REQUIRED")
    assert officer.post(url(case, "/release")).json()["claimed_by"] is None
    assert other.post(url(case, "/claim")).status_code == 200
    assert len(audit(db, case.application, e.AuditEventType.CASE_RELEASED)) == 1


def test_OFF_06_two_officers_cannot_both_win(staff, db):
    case = refer(staff, db)
    officers = [staff("OFFICER", f"o{n}@demo.example") for n in range(2)]
    codes = in_parallel(lambda n: officers[n].post(url(case, "/claim")).status_code, 2)
    assert sorted(codes) == [200, 409]
    assert len(audit(db, case.application, e.AuditEventType.CASE_CLAIMED)) == 1


def test_OFF_06_actions_need_the_claim(staff, db, officer):
    case = refer(staff, db)
    for response in (
        approve(officer, case),
        officer.post(url(case, "/checks/retry")),
        officer.post(
            url(case, "/reveal"),
            json={"person_role": "APPLICANT", "field": "PAN", "reason": "VERIFY_IDENTITY"},
        ),
    ):
        assert error(response) == (409, "CLAIM_REQUIRED")


# --- Case page -------------------------------------------------------------------------------


def test_OFF_02_the_case_page_has_everything_and_masks_values(staff, db, officer):
    case = refer(staff, db)
    interview = m.InterviewSession(application_id=case.application.id, mode=e.InterviewMode.CHAT)
    db.add(interview)
    db.flush()
    turn = m.TranscriptTurn(
        session_id=interview.id,
        seq=1,
        speaker=e.Speaker.APPLICANT,
        text="My name is Asha Rao",
        language=e.Language.EN,
    )
    db.add(turn)
    db.flush()
    db.add(
        m.FieldValue(
            application_id=case.application.id,
            field_key="applicant_name",
            value_json={"value": "Asha Rao"},
            status=e.FieldStatus.CONFIRMED,
            source=e.FieldSource.INTERVIEW,
            source_turn_id=turn.id,
            evidence_quote="Asha Rao",
            version=1,
        )
    )
    db.add(
        m.Document(
            application_id=case.application.id,
            person_id=case.person.id,
            type=e.DocumentType.PAN_CARD,
            storage_key="documents/x.png",
            sha256="a" * 64,
            mime="image/png",
            size=1,
            status=e.DocumentStatus.ACCEPTED,
            extracted_json={"name": "Asha Rao", "pan_enc": "SECRET", "pan_last4": "234F"},
        )
    )
    for status in ("UNAVAILABLE", "OK"):
        db.add(
            m.Check(
                application_id=case.application.id,
                type=e.CheckType.PAN,
                subject_role=e.PersonRole.APPLICANT,
                provider="MockPan",
                status=e.CheckStatus(status),
                result_json={"simulated": True},
                created_at=now() + timedelta(seconds=status == "OK"),
            )
        )
    db.commit()
    response = officer.get(url(case))
    assert response.status_code == 200, response.text
    view = response.json()
    name = next(f for f in view["fields"] if f["key"] == "applicant_name")
    assert name["source_turn_id"] == view["transcript"][0]["id"]
    assert view["documents"][0]["extracted"] == {"name": "Asha Rao", "pan_last4": "234F"}
    assert [(c["status"], c["simulated"], c["calibrated"]) for c in view["checks"]] == [
        ("OK", True, None)
    ]
    assert view["decisions"][-1]["outcome"] == "REFER"
    assert view["decisions"][-1]["reasons"][0]["message"].isascii()
    assert view["decisions"][-1]["terms"]["offer_amount_paise"] > 0
    contact = view["people"][0]["contact"]
    assert contact["pan_masked"] == "******" + CONTACT["pan"][-4:]
    assert CONTACT["pan"] not in response.text and CONTACT["phone"] not in response.text
    assert "SECRET" not in response.text and "storage_key" not in response.text
    decided = next(t for t in view["timeline"] if t["event_type"] == "DECISION_MADE")
    assert decided["ledger_status"] == "PENDING"


# --- Credit review ---------------------------------------------------------------------------


def test_OFF_05_approving_a_refer_keeps_the_calculated_terms(staff, db, officer):
    case = refer(staff, db)
    claimed(officer, case)
    assert error(approve(officer, case, notes=None)) == (422, "VALIDATION_ERROR")
    assert error(approve(officer, case, notes="  ")) == (422, "VALIDATION_ERROR")
    assert approve(officer, case, amount=1).status_code == 422  # no amount can be sent
    response = approve(officer, case, notes="Checked the card by hand")
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "KYC_QUEUED"
    [review] = db.scalars(select(m.Review)).all()
    assert (review.type, review.outcome) == ("CREDIT", "APPROVE")
    [payload] = audit(db, case.application, e.AuditEventType.CREDIT_REVIEWED)
    assert payload["review_id"] == str(review.id)
    assert payload["reason_codes"] == ["IDENTITY_ACCEPTED"]
    assert "by hand" not in json.dumps(payload)


def test_OFF_04_reasons_are_always_required_and_rejecting_needs_notes(staff, db, officer):
    case = refer(staff, db)
    claimed(officer, case)
    assert approve(officer, case, reason_codes=[]).status_code == 422
    assert approve(officer, case, outcome="REJECT", notes=None).status_code == 422
    response = approve(officer, case, outcome="REJECT", reason_codes=["UNRESOLVED_MISMATCH"])
    assert response.json()["state"] == "DECLINED"


def test_OFF_05_a_hard_decline_can_only_be_rejected(staff, db, officer):
    case = refer(staff, db)
    decide(db, case.application, checks(bureau_score=600))  # a retry that now declines
    db.commit()
    claimed(officer, case)
    assert error(approve(officer, case)) == (409, "HARD_DECLINE")
    assert approve(officer, case, outcome="REJECT").status_code == 200


def test_section_10_2_no_approval_without_terms(staff, db, officer):
    case = case_in(
        staff, db, e.State.CREDIT_REVIEW, income="UNAVAILABLE", verified_income_monthly_paise=None
    )
    claimed(officer, case)
    assert error(approve(officer, case)) == (409, "NO_TERMS")


def test_section_3_1_credit_review_needs_the_credit_review_state(staff, db, officer):
    case = case_in(staff, db, e.State.KYC_QUEUED)
    claimed(officer, case)
    assert error(approve(officer, case)) == (409, "INVALID_TRANSITION")
    assert error(officer.post(url(case, "/checks/retry"))) == (409, "INVALID_TRANSITION")


def test_section_10_2_a_retry_adds_a_decision_and_keeps_the_state(staff, db, officer):
    case = refer(staff, db)
    claimed(officer, case)
    response = officer.post(url(case, "/checks/retry"))
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "CREDIT_REVIEW"
    assert len(response.json()["decisions"]) == 2


# --- Reveal ----------------------------------------------------------------------------------


def test_OFF_07_revealing_is_audited_without_the_value_and_never_stored(staff, db, officer):
    case = refer(staff, db)
    claimed(officer, case)
    body = {"person_role": "APPLICANT", "field": "PAN", "reason": "VERIFY_IDENTITY"}
    key = {"Idempotency-Key": "reveal-key-1"}
    response = officer.post(url(case, "/reveal"), json=body, headers=key)
    assert response.json() == {"value": CONTACT["pan"]}
    assert error(officer.post(url(case, "/reveal"), json=body, headers=key)) == (
        409,
        "ALREADY_PROCESSED",
    )
    [payload] = audit(db, case.application, e.AuditEventType.SENSITIVE_REVEALED)
    assert payload == {"field": "PAN", "role": "APPLICANT", "reason": "VERIFY_IDENTITY"}
    stored = db.scalars(select(m.IdempotencyKey.response_json)).all()
    assert CONTACT["pan"] not in json.dumps(stored)
    free_text = officer.post(url(case, "/reveal"), json={**body, "reason": "she asked"})
    assert free_text.status_code == 422
    missing = officer.post(url(case, "/reveal"), json={**body, "person_role": "COAPPLICANT"})
    assert missing.status_code == 404


# --- Links and metrics -----------------------------------------------------------------------


def document_of(db, case, key: str | None) -> m.Document:
    row = m.Document(
        application_id=case.application.id,
        person_id=case.person.id,
        type=e.DocumentType.PAN_CARD,
        storage_key=key,
        sha256="a" * 64,
        mime="image/png",
        size=1,
        status=e.DocumentStatus.ACCEPTED,
    )
    db.add(row)
    db.commit()
    return row


def test_SEC_05_document_links_are_signed_short_lived_and_hide_the_key(
    staff, db, officer, providers
):
    case = refer(staff, db)
    providers.storage.put("documents/link-test.png", b"bytes", "image/png")
    row = document_of(db, case, "documents/link-test.png")
    response = officer.get(f"/staff/documents/{row.id}/url")
    assert response.status_code == 200, response.text
    assert "link-test" not in response.text
    assert Client().get(response.json()["url"]).content == b"bytes"
    with time_machine.travel(now() + timedelta(seconds=301)):
        assert Client().get(response.json()["url"]).status_code == 404
    deleted = document_of(db, case, None)
    assert officer.get(f"/staff/documents/{deleted.id}/url").status_code == 404
    assert officer.get(f"/staff/documents/{uuid.uuid4()}/url").status_code == 404
    assert staff("ADMIN").get(f"/staff/documents/{row.id}/url").status_code == 403


def test_section_15_2_metrics_count_cases_and_report_health(staff, db):
    refer(staff, db)
    response = staff("ADMIN").get("/staff/metrics")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["applications_by_state"] == {"CREDIT_REVIEW": 1}
    assert body["decisions_by_outcome"] == {"REFER": 1}
    assert body["outbox_by_status"]["PENDING"] >= 1
    assert body["health"]["status"] == "ok"


# --- Every staff route -----------------------------------------------------------------------

ROLES = ("OFFICER", "AUDITOR", "ADMIN")
ALLOWED = {
    "GET /staff/me": set(ROLES),
    "POST /staff/logout": set(ROLES),
    "GET /staff/applications": {"ADMIN"},
    "POST /staff/applications": {"ADMIN"},
    "POST /staff/applications/{}/links": {"ADMIN"},
    "GET /staff/queues/{}": {"OFFICER", "AUDITOR"},
    "GET /staff/applications/{}": {"OFFICER", "AUDITOR"},
    "GET /staff/applications/{}/audit/verify": {"OFFICER", "AUDITOR"},
    "POST /staff/applications/{}/claim": {"OFFICER"},
    "POST /staff/applications/{}/release": {"OFFICER"},
    "POST /staff/applications/{}/checks/retry": {"OFFICER"},
    "POST /staff/applications/{}/credit-review": {"OFFICER"},
    "POST /staff/applications/{}/reveal": {"OFFICER"},
    "POST /staff/applications/{}/kyc-sessions": {"OFFICER"},
    "POST /staff/applications/{}/audit-review": {"AUDITOR"},
    "GET /staff/documents/{}/url": {"OFFICER", "AUDITOR"},
    "GET /staff/kyc-sessions/{}": {"OFFICER", "AUDITOR"},
    "GET /staff/kyc-sessions/{}/recording": {"OFFICER", "AUDITOR"},
    "POST /staff/kyc-sessions/{}/captures": {"OFFICER"},
    "POST /staff/kyc-sessions/{}/complete": {"OFFICER"},
    "POST /staff/ledger/retry": {"ADMIN"},
    "GET /staff/metrics": {"ADMIN"},
}


def staff_routes() -> list[tuple[str, str]]:
    found = []
    for path, operations in app.openapi()["paths"].items():
        short = path.removeprefix("/api/v1")
        if short.startswith("/staff") and short != "/staff/login":
            found += [(method.upper(), short) for method in operations]
    return found


def test_SEC_01_the_role_table_lists_every_staff_route():
    assert {f"{m_} {re.sub(r'{[^}]+}', '{}', p)}" for m_, p in staff_routes()} == set(ALLOWED)


@pytest.mark.parametrize(("method", "path"), staff_routes())
def test_SEC_01_every_staff_route_checks_the_session_and_the_role(staff, method, path):
    allowed = ALLOWED[f"{method} {re.sub(r'{[^}]+}', '{}', path)}"]
    target = re.sub(r"{type}", "KYC", path)
    target = re.sub(r"{[^}]+}", str(uuid.uuid4()), target)
    anonymous = Client("staff")
    assert error(anonymous.request(method, target)) == (401, "UNAUTHENTICATED")
    applicant = open_link(create(staff)["link"]["url"])
    assert applicant.request(method, f"/api/v1{target}").status_code == 401
    for role in ROLES:
        if role not in allowed:
            assert error(staff(role).request(method, target)) == (403, "FORBIDDEN"), role
