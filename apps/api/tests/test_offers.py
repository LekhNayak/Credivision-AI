"""Offer, acceptance, simulated disbursal and cooling-off (SDD section 11)."""

import json
import threading
from datetime import datetime, timedelta

import jsonschema
import pytest
import time_machine
from pydantic import ValidationError
from sqlalchemy import select

from app.audit.service import hashed_event
from app.core import enums as e
from app.core import models as m
from app.core.auth import SYSTEM
from app.core.clock import IST
from app.core.db import session_factory
from app.core.errors import ApiError
from app.core.schemas import KeyFactStatement, Terms
from app.core.states import Event
from app.core.transitions import transition
from app.decision import maths
from app.decision.policy import Policy, load_policy
from app.decision.service import decide, latest_decision
from app.offers.service import issue_offer, run_due, valid_until
from tests.conftest import ROOT, Client
from tests.test_decision_engine import FIELDS, checks, declared
from tests.test_decision_service import make_application
from tests.test_entry import create, open_link

POLICY = load_policy("edu-demo-1.0")
SECOND = timedelta(seconds=1)


def ist(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=IST)


def offer_for(db, application, **check_changes) -> m.Offer:
    """Decide, then do what the auditor's PASS does: AUDIT_PASSED and the offer together."""
    decide(db, application, checks(**check_changes))
    application.state = e.State.AUDIT_QUEUED
    transition(db, application, Event.AUDIT_PASSED, SYSTEM)
    offer = issue_offer(db, application, SYSTEM)
    db.commit()
    return offer


@pytest.fixture
def offered(staff, db):
    """offered(...) returns a signed-in applicant with an offer, and the application."""

    def make(fields=None, language="en-IN", **check_changes) -> tuple[Client, m.Application]:
        created = create(staff, language=language)
        client = open_link(created["link"]["url"])
        application = db.get_one(m.Application, created["id"])
        application.state = e.State.CHECKING
        db.add(
            m.FieldSnapshot(
                application_id=application.id, version=1, fields_json={**FIELDS, **(fields or {})}
            )
        )
        offer_for(db, application, **check_changes)
        return client, application

    return make


def tick() -> int:
    """What the worker does every two seconds."""
    with session_factory().begin() as db:
        return run_due(db)


def state_of(db, application) -> str:
    db.expire_all()
    return db.get_one(m.Application, application.id).state


def events(db, kind: str) -> list[m.AuditEvent]:
    return list(db.scalars(select(m.AuditEvent).where(m.AuditEvent.event_type == kind)))


def accept(client: Client) -> None:
    assert client.post("/me/offer/acknowledge").status_code == 200
    assert client.post("/me/offer/accept").status_code == 200


def error(response) -> tuple[int, str]:
    return response.status_code, response.json()["error"]["code"]


def in_parallel(work, count: int) -> list:
    results, barrier = [], threading.Barrier(count)

    def run(n: int) -> None:
        barrier.wait()
        results.append(work(n))

    threads = [threading.Thread(target=run, args=(n,)) for n in range(count)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    return results


# --- Issuing ---------------------------------------------------------------------------------


def test_OFR_01_the_kfs_has_every_required_item(db):
    application = make_application(db)
    offer = offer_for(db, application)
    kfs = KeyFactStatement.model_validate(offer.kfs_json)
    terms = kfs.terms
    assert kfs.proposal_no == offer.proposal_no and len(kfs.proposal_no) >= 10
    assert (kfs.borrower_name, kfs.coapplicant_name) == ("Asha Rao", "Ravi Rao")
    assert "fictional" in kfs.lender_name and kfs.simulated is True
    assert (terms.offer_amount_paise, terms.tenure_months) == (50000000, 60)
    assert (terms.annual_rate_bps, terms.apr_bps, terms.emi_paise) == (1100, 1152, 1087121)
    assert (terms.processing_fee_paise, terms.fee_tax_paise) == (500000, 90000)
    assert (terms.total_interest_paise, terms.total_payable_paise) == (15227270, 65227270)
    assert terms.net_disbursed_paise == 49410000
    assert kfs.cooling_off_days == 3
    assert kfs.grievance.name and kfs.grievance.email and kfs.grievance.phone
    assert len(kfs.schedule) == 60 and kfs.schedule[-1].closing_paise == 0
    assert sum(row.instalment_paise for row in kfs.schedule) == terms.total_payable_paise
    assert offer.terms_json == terms.model_dump()


def test_AUD_03_one_offer_from_the_latest_decision(db):
    application = make_application(db)
    decide(db, application, checks(bureau="UNAVAILABLE"))  # 14%
    offer = offer_for(db, application, bureau_score=720)  # the officer's retry: 12.5%
    assert offer.decision_id == latest_decision(db, application.id).id
    assert Terms(**offer.terms_json).annual_rate_bps == 1250
    assert issue_offer(db, application, SYSTEM).id == offer.id
    db.commit()
    assert len(db.scalars(select(m.Offer)).all()) == 1
    [event] = events(db, "OFFER_ISSUED")
    assert event.payload_json == {
        "decision_id": str(offer.decision_id),
        "offer_id": str(offer.id),
        "proposal_no": offer.proposal_no,
    }


def test_OFR_01_proposal_numbers_are_unique(db):
    numbers = {offer_for(db, make_application(db)).proposal_no for _ in range(5)}
    assert len(numbers) == 5


def test_AUD_03_no_offer_before_the_audit_passes(db):
    application = make_application(db)
    decide(db, application, checks())
    with pytest.raises(ApiError) as caught:
        issue_offer(db, application, SYSTEM)
    assert caught.value.code == "INVALID_TRANSITION"


@pytest.mark.parametrize(
    "given",
    [{"income": "UNAVAILABLE", "verified_income_monthly_paise": None}, {"bureau_score": 600}],
)
def test_section_10_2_no_offer_without_terms(db, given):
    application = make_application(db, state=e.State.CREDIT_REVIEW)
    with pytest.raises(ApiError) as caught:
        offer_for(db, application, **given)
    assert (caught.value.status, caught.value.code) == (409, "NO_TERMS")
    db.rollback()
    assert db.scalars(select(m.Offer)).all() == []


# --- Validity (OFR-03) -----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("issued", "last_day"),
    [
        ("2027-01-04T10:00", "2027-01-07"),  # Monday: Tue, Wed, Thu
        ("2027-01-04T23:59", "2027-01-07"),
        ("2027-01-05T00:00", "2027-01-08"),  # the IST date counts, not the UTC date
        ("2027-01-08T10:00", "2027-01-13"),  # Friday: Mon, Tue, Wed
        ("2027-01-09T10:00", "2027-01-13"),  # Saturday
        ("2026-12-24T10:00", "2026-12-30"),  # Christmas and a weekend
        ("2027-01-22T10:00", "2027-01-28"),  # Republic Day on Tuesday
        ("2027-03-22T10:00", "2027-03-29"),  # Holi on Tuesday, Good Friday, and a weekend
    ],
)
def test_OFR_03_valid_to_the_end_of_the_third_working_day_in_india(issued, last_day):
    assert valid_until(ist(issued), POLICY) == ist(f"{last_day}T23:59:59")


def test_OFR_03_the_holiday_list_and_the_number_of_days_are_configurable():
    changed = POLICY.model_copy(
        update={
            "holidays": frozenset({ist("2027-01-05T00:00").date()}),
            "kfs_validity_working_days": 5,
        }
    )
    # Not Tuesday the 5th: Wed, Thu, Fri, Mon, Tue
    assert valid_until(ist("2027-01-04T10:00"), changed) == ist("2027-01-12T23:59:59")


# --- Reading ---------------------------------------------------------------------------------


def test_OFR_01_the_applicant_reads_the_offer(offered):
    client, _ = offered()
    body = client.get("/me/offer").json()
    assert body["kfs"]["terms"]["offer_amount_paise"] == 50000000
    assert body["explanation"] == []
    assert body["acknowledged_at"] is body["accepted_at"] is body["loan"] is None


def test_section_15_2_no_offer_is_404(staff):
    client = open_link(create(staff)["link"]["url"])
    for response in (
        client.get("/me/offer"),
        client.get("/me/offer/kfs.pdf"),
        client.post("/me/offer/acknowledge"),
        client.post("/me/offer/accept"),
        client.post("/me/loan/cooling-off-exit"),
    ):
        assert error(response) == (404, "NOT_FOUND")


def test_SEC_01_only_the_applicant_sees_the_offer(offered, db):
    client, application = offered()
    application.state = e.State.COAPPLICANT_PENDING  # only to create the link
    db.commit()
    link = client.post("/me/coapplicant-link").json()["url"]
    application.state = e.State.OFFERED
    db.commit()
    coapplicant = open_link(link, "coapplicant")
    assert error(coapplicant.get("/me/offer")) == (403, "FORBIDDEN")
    assert error(coapplicant.post("/me/offer/accept")) == (403, "FORBIDDEN")
    assert error(Client().get("/me/offer")) == (401, "UNAUTHENTICATED")


@pytest.mark.parametrize(
    ("fields", "check_changes", "codes"),
    [
        (
            {
                "requested_amount_paise": 100000000,
                "course_cost_paise": 120000000,
                **declared(5000000, 1000000),
            },
            {
                "bureau_score": 720,
                "verified_income_monthly_paise": 5000000,
                "bureau_obligations_monthly_paise": 1000000,
            },
            ["OFFER_LIMITED_BY_CAPACITY"],
        ),
        ({"course_cost_paise": 40000000}, {}, ["OFFER_LIMITED_BY_COURSE_COST"]),
        ({"requested_amount_paise": 33333300}, {}, ["OFFER_ROUNDED_DOWN"]),
        (
            {
                "requested_amount_paise": 250000000,
                "course_cost_paise": 300000000,
                **declared(50000000, 500000),
            },
            {"verified_income_monthly_paise": 50000000},
            ["OFFER_LIMITED_BY_PRODUCT_MAX"],
        ),
    ],
)
def test_section_10_7_a_lower_offer_says_why(offered, fields, check_changes, codes):
    client, _ = offered(fields, **check_changes)
    explanation = client.get("/me/offer").json()["explanation"]
    assert [item["code"] for item in explanation] == codes
    assert "less than you asked for" in explanation[0]["message"]


def test_OFR_02_the_explanation_follows_the_applicants_language(offered):
    client, _ = offered({"course_cost_paise": 40000000}, language="hi-IN")
    body = client.get("/me/offer").json()
    assert body["kfs"]["language"] == "hi-IN"
    assert "कोर्स की लागत" in body["explanation"][0]["message"]
    client.put("/me/language", json={"language": "mr-IN"})
    assert "अभ्यासक्रमाच्या" in client.get("/me/offer").json()["explanation"][0]["message"]


# --- Acknowledge and accept (OFR-02, OFR-06) -------------------------------------------------


def test_OFR_02_accepting_needs_a_separate_acknowledgement(offered, db):
    client, application = offered()
    assert error(client.post("/me/offer/accept")) == (409, "OFFER_NOT_ACKNOWLEDGED")
    first = client.post("/me/offer/acknowledge").json()
    assert first["acknowledged_at"] and first["accepted_at"] is None
    assert state_of(db, application) == "OFFERED"
    again = client.post("/me/offer/acknowledge").json()
    assert again["acknowledged_at"] == first["acknowledged_at"]
    [event] = events(db, "OFFER_ACKNOWLEDGED")
    offer = db.scalars(select(m.Offer)).one()
    assert event.payload_json == {"language": "en-IN", "offer_id": str(offer.id)}


def test_OFR_06_accepting_twice_changes_nothing_the_second_time(offered, db):
    client, application = offered()
    accept(client)
    first = client.get("/me/offer").json()
    assert first["accepted_at"] and state_of(db, application) == "ACCEPTED"
    again = client.post("/me/offer/accept")
    assert (again.status_code, again.json()) == (200, first)
    assert len(events(db, "OFFER_ACCEPTED")) == 1


@pytest.mark.parametrize("same_key", [False, True])
def test_OFR_06_parallel_accepts_create_one_loan(offered, db, same_key):
    client, application = offered()
    client.post("/me/offer/acknowledge")

    def press(n: int) -> int:
        browser = Client()
        browser.cookies.update(dict(client.cookies))
        key = "same-key-accept" if same_key else f"accept-{n}-key"
        return browser.post("/me/offer/accept", headers={"Idempotency-Key": key}).status_code

    assert in_parallel(press, 4) == [200] * 4
    assert len(events(db, "OFFER_ACCEPTED")) == 1
    # Several workers may tick at the same moment.
    assert sum(in_parallel(lambda _: tick(), 4)) == 1
    assert len(db.scalars(select(m.Loan)).all()) == 1
    assert state_of(db, application) == "DISBURSED_SIMULATED"
    assert client.post("/me/offer/accept").json()["loan"] is not None
    assert len(db.scalars(select(m.Loan)).all()) == 1


def test_section_3_1_a_withdrawn_application_cannot_accept(offered, db):
    client, application = offered()
    client.post("/me/offer/acknowledge")
    assert client.post("/me/withdraw").status_code == 200
    assert error(client.post("/me/offer/accept")) == (409, "INVALID_TRANSITION")
    assert state_of(db, application) == "WITHDRAWN"
    assert tick() == 0


def test_OFR_03_an_offer_can_be_accepted_until_its_last_second(offered, db):
    client, application = offered()
    last = db.scalars(select(m.Offer)).one().valid_until
    with time_machine.travel(last, tick=False):
        assert tick() == 0
        accept(client)
    assert state_of(db, application) == "ACCEPTED"


def test_OFR_03_an_expired_offer_cannot_be_acknowledged_or_accepted(offered, db):
    client, application = offered()
    client.post("/me/offer/acknowledge")
    last = db.scalars(select(m.Offer)).one().valid_until
    with time_machine.travel(last + SECOND, tick=False):
        # The worker has not run yet, so the state is still OFFERED.
        assert error(client.post("/me/offer/accept")) == (409, "OFFER_EXPIRED")
        assert state_of(db, application) == "OFFERED"
        assert tick() == 1
        assert state_of(db, application) == "EXPIRED"
        assert error(client.post("/me/offer/accept")) == (409, "INVALID_TRANSITION")
        assert tick() == 0


def test_OFR_03_an_unread_offer_that_expired_cannot_be_acknowledged(offered, db):
    client, _ = offered()
    last = db.scalars(select(m.Offer)).one().valid_until
    with time_machine.travel(last + SECOND, tick=False):
        assert error(client.post("/me/offer/acknowledge")) == (409, "OFFER_EXPIRED")


def test_OFR_04_nothing_changes_the_stored_terms(offered, db):
    client, _ = offered()
    offer = db.scalars(select(m.Offer)).one()
    before = json.dumps([offer.terms_json, offer.kfs_json, offer.proposal_no], sort_keys=True)
    client.put("/me/language", json={"language": "hi-IN"})
    accept(client)
    tick()
    client.post("/me/loan/cooling-off-exit")
    db.expire_all()
    offer = db.scalars(select(m.Offer)).one()
    after = json.dumps([offer.terms_json, offer.kfs_json, offer.proposal_no], sort_keys=True)
    assert after == before


# --- Simulated disbursal and cooling-off (OFR-07 to OFR-09) ----------------------------------


@pytest.fixture
def disbursed(offered, db):
    """A loan disbursed at 10:00 IST on Monday 4 January 2027."""
    with time_machine.travel(ist("2027-01-04T10:00"), tick=False):
        client, application = offered()
        accept(client)
        assert client.get("/me/offer").json()["loan"] is None
        assert tick() == 1
    return client, application


def test_OFR_09_disbursal_is_simulated_and_opens_the_window(disbursed, db):
    client, application = disbursed
    assert state_of(db, application) == "DISBURSED_SIMULATED"
    with time_machine.travel(ist("2027-01-04T10:00"), tick=False):
        loan = client.get("/me/offer").json()["loan"]
    assert loan["simulated"] is True
    assert datetime.fromisoformat(loan["disbursed_at"]) == ist("2027-01-04T10:00")
    assert datetime.fromisoformat(loan["cooling_off_until"]) == ist("2027-01-07T23:59:59")
    assert loan["exited_at"] is loan["exit_amount_paise"] is None
    disbursal = events(db, "STATE_CHANGED")[-1].payload_json
    assert disbursal["event"] == "DISBURSED" and disbursal["simulated"] is True


def test_OFR_07_the_window_length_is_configurable_and_at_least_one_day(offered, db, monkeypatch):
    assert POLICY.cooling_off_days == 3
    with pytest.raises(ValidationError):
        Policy.model_validate({**POLICY.model_dump(), "cooling_off_days": 0})
    one_day = Policy.model_validate({**POLICY.model_dump(), "cooling_off_days": 1})
    monkeypatch.setattr("app.offers.service.load_policy", lambda version: one_day)
    with time_machine.travel(ist("2027-01-04T10:00"), tick=False):
        client, _ = offered()
        accept(client)
        tick()
        body = client.get("/me/offer").json()
    assert body["kfs"]["cooling_off_days"] == 1
    assert datetime.fromisoformat(body["loan"]["cooling_off_until"]) == ist("2027-01-05T23:59:59")


@pytest.mark.parametrize(
    ("at", "amount"),
    [
        ("2027-01-04T10:00", 50000000),  # the same day: no charge
        ("2027-01-04T23:59:59", 50000000),
        ("2027-01-05T00:00", 50015781),  # 5,00,000 x 11.52% x 1/365 = 157.81
        ("2027-01-06T12:00", 50031562),
        ("2027-01-07T00:00", 50047342),
        ("2027-01-07T23:59:59", 50047342),  # the last second of the window
    ],
)
def test_OFR_08_exit_costs_principal_plus_apr_for_the_days_used(disbursed, db, at, amount):
    client, application = disbursed
    with time_machine.travel(ist(at), tick=False):
        assert tick() == 0
        assert client.get("/me/offer").json()["loan"]["exit_quote_paise"] == amount
        response = client.post("/me/loan/cooling-off-exit")
        assert response.status_code == 200
        loan = response.json()["loan"]
        assert (loan["exit_amount_paise"], loan["exit_quote_paise"]) == (amount, None)
        assert datetime.fromisoformat(loan["exited_at"]) == ist(at)
    assert state_of(db, application) == "COOLING_OFF_EXITED"
    [event] = events(db, "COOLING_OFF_EXITED")
    assert event.payload_json == {
        "loan_id": str(db.scalars(select(m.Loan.id)).one()),
        "event": "COOLING_OFF_EXITED",
        "from": "DISBURSED_SIMULATED",
        "to": "COOLING_OFF_EXITED",
    }
    # Pressing the button again changes nothing, whenever it happens.
    with time_machine.travel(ist("2027-01-09T10:00"), tick=False):
        again = client.post("/me/loan/cooling-off-exit").json()["loan"]
        assert again == loan
        assert tick() == 0


def test_OFR_08_the_window_closes_after_its_last_second(disbursed, db):
    client, application = disbursed
    with time_machine.travel(ist("2027-01-08T00:00"), tick=False):
        # The worker has not run yet.
        assert client.get("/me/offer").json()["loan"]["exit_quote_paise"] is None
        assert error(client.post("/me/loan/cooling-off-exit")) == (409, "COOLING_OFF_ENDED")
        assert tick() == 1
        assert state_of(db, application) == "ACTIVE"
        assert error(client.post("/me/loan/cooling-off-exit")) == (409, "COOLING_OFF_ENDED")
        assert tick() == 0
    assert db.scalars(select(m.Loan)).one().exited_at is None


def test_OFR_08_there_is_nothing_to_exit_before_disbursal(offered):
    client, _ = offered()
    assert error(client.post("/me/loan/cooling-off-exit")) == (409, "INVALID_TRANSITION")
    accept(client)
    assert error(client.post("/me/loan/cooling-off-exit")) == (409, "INVALID_TRANSITION")


def test_OFR_08_parallel_exits_are_one_exit(disbursed, db):
    client, _ = disbursed
    with time_machine.travel(ist("2027-01-05T10:00"), tick=False):

        def press(n: int) -> int:
            browser = Client()
            browser.cookies.update(dict(client.cookies))
            return browser.post("/me/loan/cooling-off-exit").json()["loan"]["exit_amount_paise"]

        assert in_parallel(press, 3) == [50015781] * 3
    assert len(events(db, "COOLING_OFF_EXITED")) == 1


@pytest.mark.parametrize(("days", "extra"), [(0, 0), (1, 15781), (365, 5760000)])
def test_OFR_08_the_365_day_basis(days, extra):
    assert maths.exit_amount(50000000, 1152, days) == 50000000 + extra


# --- Audit -----------------------------------------------------------------------------------


def test_section_14_3_offer_events_have_no_amounts_or_names(disbursed, db):
    client, _ = disbursed
    with time_machine.travel(ist("2027-01-05T10:00"), tick=False):
        client.post("/me/loan/cooling-off-exit")
    schema = json.loads((ROOT / "contracts/events.schema.json").read_text("utf-8"))
    rows = db.scalars(select(m.AuditEvent)).all()
    assert {"OFFER_ISSUED", "OFFER_ACKNOWLEDGED", "OFFER_ACCEPTED"} <= {r.event_type for r in rows}
    for row in rows:
        jsonschema.Draft202012Validator(schema).validate(hashed_event(row))
        text = json.dumps(row.payload_json)
        assert "Rao" not in text and "paise" not in text and "5000" not in text, text


def test_section_3_1_a_tick_with_nothing_due_does_nothing(db):
    make_application(db)
    assert tick() == 0
