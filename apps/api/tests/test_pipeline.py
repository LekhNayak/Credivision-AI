"""The worker's CHECKING step (SDD 3.1, D-03)."""

import json
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import pipeline
from app.core.clock import now
from app.core.enums import State
from app.core.models import Application, DecisionRow, FieldSnapshot
from app.verification import checks, synthetic
from tests.conftest import ROOT
from tests.test_checks import checking_case
from tests.test_verification import ANSWERS

FIXTURES = json.loads((ROOT / "contracts/fixtures/decisions.json").read_text("utf-8"))["cases"]
STATE_FOR = {"APPROVE": "KYC_QUEUED", "REFER": "CREDIT_REVIEW", "DECLINE": "DECLINED"}


@pytest.fixture(autouse=True)
def _no_waiting(monkeypatch):
    monkeypatch.setattr(checks, "sleep", lambda seconds: None)


def _decide(db, providers, scenario: str, given: dict) -> tuple[Application, DecisionRow]:
    """Real checks and the real engine, from CHECKING to the stored decision."""
    letter = synthetic.admission_letter(
        ANSWERS["applicant_name"],
        ANSWERS["institution_name"],
        ANSWERS["course_name"],
        given["course_cost_paise"],
    )
    case = checking_case(db, scenario=scenario, letter=letter)
    answers = {
        **ANSWERS,
        "requested_amount_paise": given["requested_amount_paise"],
        "course_cost_paise": given["course_cost_paise"],
        "tenure_months": given["tenure_months"],
        "coapplicant_income_monthly_paise": given["income_monthly_paise"],
        "coapplicant_obligations_monthly_paise": given["obligations_monthly_paise"],
    }
    db.add(FieldSnapshot(application_id=case.application.id, version=2, fields_json=answers))
    db.commit()
    assert pipeline.advance_checking(db, providers) == 1
    db.commit()
    return db.get_one(Application, case.application.id), db.scalars(select(DecisionRow)).one()


@pytest.mark.parametrize("name", ["F1", "F2", "F3", "F4"])
def test_section_10_7_fixtures_hold_from_checks_to_decision(db, providers, name):
    expected = FIXTURES[name]["expected"]
    application, decision = _decide(db, providers, name, FIXTURES[name]["input"])
    assert (decision.outcome, decision.reason_codes) == (
        expected["outcome"],
        expected["reason_codes"],
    )
    assert application.state == STATE_FOR[expected["outcome"]]
    if expected["offer_amount_paise"] is None:
        assert decision.terms_json is None
    else:
        for key in ("offer_amount_paise", "emi_paise", "final_instalment_paise", "apr_bps"):
            assert decision.terms_json[key] == expected[key], key


@pytest.mark.parametrize(
    ("scenario", "code", "has_terms"),
    [
        ("BUREAU_TIMEOUT", "BUREAU_UNAVAILABLE", True),
        ("BUREAU_ERROR", "BUREAU_UNAVAILABLE", True),
        ("NO_CREDIT_HISTORY", "NO_CREDIT_HISTORY", True),
        ("INCOME_TIMEOUT", "INCOME_UNVERIFIED", False),
        ("INCOME_MISMATCH", "INCOME_MISMATCH", True),
        ("PAN_MISMATCH", "PAN_MISMATCH", True),
        ("PAN_NOT_FOUND", "PAN_MISMATCH", True),
    ],
)
def test_MOC_04_a_provider_problem_refers_and_never_declines(
    db, providers, scenario, code, has_terms
):
    application, decision = _decide(db, providers, scenario, FIXTURES["F1"]["input"])
    assert (decision.outcome, decision.reason_codes) == ("REFER", [code])
    assert application.state == "CREDIT_REVIEW"
    assert (decision.terms_json is not None) is has_terms


@pytest.fixture
def waiting(db) -> list[Application]:
    rows = [
        Application(
            public_ref=f"CV-{i}",
            scenario_id="F1",
            state=State.CHECKING,
            state_changed_at=now() - timedelta(minutes=10 - i),
            expires_at=now() + timedelta(days=7),
        )
        for i in range(3)
    ]
    db.add_all(rows)
    db.commit()
    return rows


def test_MOC_04_one_failing_case_does_not_block_the_others(db, waiting, providers, monkeypatch):
    def decide(session, application, providers):
        application.scenario_id = "touched"
        session.flush()
        if application.public_ref == "CV-0":  # the oldest case always fails
            raise RuntimeError("broken case")
        application.state = State.CREDIT_REVIEW

    monkeypatch.setattr(pipeline, "check_and_decide", decide)
    assert pipeline.advance_checking(db, providers) == 2
    db.commit()
    db.expire_all()
    rows = {r.public_ref: r for r in db.scalars(select(Application))}
    assert (rows["CV-0"].state, rows["CV-0"].scenario_id) == ("CHECKING", "F1")  # rolled back
    assert {rows["CV-1"].state, rows["CV-2"].state} == {"CREDIT_REVIEW"}
