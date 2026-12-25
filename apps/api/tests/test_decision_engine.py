"""The rules engine and loan maths (SDD section 10). Pure: no database."""

import json
from datetime import date
from decimal import Decimal
from itertools import pairwise

import pytest
import yaml
from pydantic import ValidationError

from app.core.enums import CheckStatus, DecisionOutcome
from app.core.interfaces import CheckResults
from app.decision import maths
from app.decision.engine import ConfirmedFields, evaluate
from app.decision.policy import POLICIES, Policy, PolicyCode, load_policy
from tests.conftest import ROOT

POLICY = load_policy("edu-demo-1.0")
FIXTURES = json.loads((ROOT / "contracts/fixtures/decisions.json").read_text("utf-8"))["cases"]
AS_OF = date(2026, 12, 26)
RUPEE = 100
FIELDS = {
    "applicant_name": "Asha Rao",
    "applicant_dob": "2004-05-17",
    "course_name": "MSc Data Science",
    "institution_name": "Demo Institute",
    "course_duration_months": 24,
    "course_cost_paise": 80000000,
    "requested_amount_paise": 50000000,
    "tenure_months": 60,
    "coapplicant_name": "Ravi Rao",
    "coapplicant_relation": "PARENT",
    "coapplicant_employment": "SALARIED",
    "coapplicant_income_monthly_paise": 6000000,
    "coapplicant_obligations_monthly_paise": 500000,
}


def checks(**changes) -> CheckResults:
    return CheckResults(
        **{
            "as_of": AS_OF,
            "pan": "OK",
            "documents": "OK",
            "bureau": "OK",
            "bureau_score": 780,
            "bureau_obligations_monthly_paise": 500000,
            "income": "OK",
            "verified_income_monthly_paise": 6000000,
            **changes,
        }
    )


def decide(fields=None, **check_changes):
    return evaluate({**FIELDS, **(fields or {})}, checks(**check_changes), POLICY)


def declared(income: int, obligations: int) -> dict[str, int]:
    return {
        "coapplicant_income_monthly_paise": income,
        "coapplicant_obligations_monthly_paise": obligations,
    }


# --- Section 10.7 ----------------------------------------------------------------------------


@pytest.mark.parametrize("case", ["F1", "F2", "F3", "F4"])
def test_section_10_7_fixture_matches_to_the_paisa(case):
    given, expected = FIXTURES[case]["input"], FIXTURES[case]["expected"]
    result = decide(
        {
            "requested_amount_paise": given["requested_amount_paise"],
            "course_cost_paise": given["course_cost_paise"],
            "tenure_months": given["tenure_months"],
            **declared(given["income_monthly_paise"], given["obligations_monthly_paise"]),
        },
        bureau_score=given["score"],
        bureau_obligations_monthly_paise=given["obligations_monthly_paise"],
        verified_income_monthly_paise=given["income_monthly_paise"],
    )
    actual = {
        "outcome": result.outcome,
        "reason_codes": result.reason_codes,
        "capacity_paise": result.capacity_paise,
    }
    if result.terms is None:
        actual["offer_amount_paise"] = None
    else:
        terms = result.terms.model_dump()
        actual |= {k: terms[k] for k in expected if k in terms}
        actual["fee_and_tax_paise"] = terms["processing_fee_paise"] + terms["fee_tax_paise"]
        assert terms["total_payable_paise"] == (
            terms["offer_amount_paise"] + terms["total_interest_paise"]
        )
    assert actual == expected


# --- Policy file (DEC-02) --------------------------------------------------------------------


def test_DEC_02_the_policy_file_holds_every_number_of_section_10():
    raw = yaml.safe_load((POLICIES / "edu-demo-1.0.yaml").read_text("utf-8"))
    holidays = raw.pop("holidays")
    assert raw == {
        "version": "edu-demo-1.0",
        "product_code": "EDUCATION",
        "outcomes": {
            "AGE_BELOW_18": "DECLINE",
            "SCORE_BELOW_MIN": "DECLINE",
            "OFFER_BELOW_MIN": "DECLINE",
            "SCORE_BORDERLINE": "REFER",
            "NO_CREDIT_HISTORY": "REFER",
            "INCOME_MISMATCH": "REFER",
            "OBLIGATION_MISMATCH": "REFER",
            "PAN_MISMATCH": "REFER",
            "DOCUMENT_MISMATCH": "REFER",
            "INCOME_UNVERIFIED": "REFER",
            "BUREAU_UNAVAILABLE": "REFER",
        },
        "min_age": 18,
        "min_score": 650,
        "clear_score": 700,
        "mismatch_tolerance_percent": 20,
        "zero_bureau_allowance_paise": 1000 * RUPEE,
        "rate_bands": [
            {"min_score": 750, "annual_rate_bps": 1100},
            {"min_score": 700, "annual_rate_bps": 1250},
            {"min_score": 650, "annual_rate_bps": 1400},
        ],
        "no_score_rate_bps": 1400,
        "max_obligations_percent": 50,
        "min_offer_paise": 100000 * RUPEE,
        "max_offer_paise": 2000000 * RUPEE,
        "rounding_step_paise": 1000 * RUPEE,
        "processing_fee_percent": 1,
        "fee_tax_percent": 18,
        "kfs_validity_working_days": 3,
        "cooling_off_days": 3,
    }
    assert date(2027, 1, 26) in POLICY.holidays and len(holidays) == len(POLICY.holidays)


@pytest.mark.parametrize(
    "change",
    [
        {"kfs_validity_working_days": 2},  # OFR-03
        {"cooling_off_days": 0},  # OFR-07
        {"unknown_rule": 1},
        {"outcomes": {"AGE_BELOW_18": "DECLINE"}},  # a rule without an outcome
        {"product_code": "HOME"},
        {"min_age": 18.5},
    ],
)
def test_DEC_02_a_broken_policy_file_is_refused(change):
    raw = yaml.safe_load((POLICIES / "edu-demo-1.0.yaml").read_text("utf-8"))
    with pytest.raises(ValidationError):
        Policy.model_validate({**raw, **change})


def test_DEC_02_an_unknown_policy_version_is_an_error():
    with pytest.raises(FileNotFoundError):
        load_policy("edu-demo-9.9")


# --- Scores and rates (10.2, 10.3) -----------------------------------------------------------


@pytest.mark.parametrize(
    ("score", "outcome", "codes", "rate"),
    [
        (649, "DECLINE", ["SCORE_BELOW_MIN"], None),
        (650, "REFER", ["SCORE_BORDERLINE"], 1400),
        (699, "REFER", ["SCORE_BORDERLINE"], 1400),
        (700, "APPROVE", [], 1250),
        (749, "APPROVE", [], 1250),
        (750, "APPROVE", [], 1100),
    ],
)
def test_section_10_3_score_boundaries(score, outcome, codes, rate):
    result = decide(bureau_score=score)
    assert (result.outcome, result.reason_codes) == (outcome, codes)
    assert (result.terms.annual_rate_bps if result.terms else None) == rate


def test_DEC_03_no_credit_history_refers_with_the_14_percent_rate():
    for changes in (
        {"bureau": "NOT_FOUND", "bureau_score": None, "bureau_obligations_monthly_paise": None},
        {"bureau_score": None},
    ):
        result = decide(**changes)
        assert (result.outcome, result.reason_codes) == ("REFER", ["NO_CREDIT_HISTORY"])
        assert result.terms.annual_rate_bps == 1400


@pytest.mark.parametrize("status", ["UNAVAILABLE", "NOT_RUN", "REVIEW", "MISMATCH"])
def test_DEC_03_an_unavailable_bureau_refers_and_never_declines(status):
    # A leftover score must be ignored when the check itself did not succeed.
    result = decide(bureau=status, bureau_score=300, bureau_obligations_monthly_paise=None)
    assert (result.outcome, result.reason_codes) == ("REFER", ["BUREAU_UNAVAILABLE"])
    assert result.terms.annual_rate_bps == 1400


# --- Age -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("dob", "outcome", "codes"),
    [("2008-12-26", "APPROVE", []), ("2008-12-27", "DECLINE", ["AGE_BELOW_18"])],
)
def test_DEC_03_age_uses_the_check_date(dob, outcome, codes):
    result = decide({"applicant_dob": dob})
    assert (result.outcome, result.reason_codes) == (outcome, codes)


# --- Mismatches ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "codes"),
    [
        (60000 * RUPEE, []),
        (72000 * RUPEE, []),  # exactly 20% above
        (72000 * RUPEE + 1, ["INCOME_MISMATCH"]),
        (48000 * RUPEE, []),  # exactly 20% below
        (48000 * RUPEE - 1, ["INCOME_MISMATCH"]),
    ],
)
def test_DEC_03_income_mismatch_refers_above_20_percent_of_verified(said, codes):
    result = decide(declared(said, 500000))
    assert result.reason_codes == codes
    assert result.outcome == ("REFER" if codes else "APPROVE")


@pytest.mark.parametrize(
    ("said", "bureau", "codes"),
    [
        (6000 * RUPEE, 5000 * RUPEE, []),
        (6000 * RUPEE + 1, 5000 * RUPEE, ["OBLIGATION_MISMATCH"]),
        (4000 * RUPEE, 5000 * RUPEE, []),
        (4000 * RUPEE - 1, 5000 * RUPEE, ["OBLIGATION_MISMATCH"]),
        (0, 0, []),
        (1000 * RUPEE, 0, []),
        (1001 * RUPEE, 0, ["OBLIGATION_MISMATCH"]),
        (1000 * RUPEE + 1, 0, ["OBLIGATION_MISMATCH"]),
    ],
)
def test_DEC_03_obligation_mismatch_boundaries(said, bureau, codes):
    result = decide(declared(6000000, said), bureau_obligations_monthly_paise=bureau)
    assert result.reason_codes == codes


def test_section_10_2_the_higher_obligations_are_used():
    low, high = 9000 * RUPEE, 10000 * RUPEE
    expected = maths.capacity(6000000, high, 1100, 60, POLICY)
    for said, bureau in ((low, high), (high, low)):
        result = decide(declared(6000000, said), bureau_obligations_monthly_paise=bureau)
        assert result.capacity_paise == expected


# --- Other checks ----------------------------------------------------------------------------


@pytest.mark.parametrize("status", [s for s in CheckStatus if s != "OK"])
@pytest.mark.parametrize(
    ("check", "code"), [("pan", "PAN_MISMATCH"), ("documents", "DOCUMENT_MISMATCH")]
)
def test_DEC_03_any_check_that_is_not_ok_refers(check, code, status):
    result = decide(**{check: status})
    assert (result.outcome, result.reason_codes) == ("REFER", [code])
    assert result.terms is not None


@pytest.mark.parametrize(
    "changes",
    [
        {"income": "UNAVAILABLE", "verified_income_monthly_paise": None},
        {"income": "UNAVAILABLE"},  # a leftover amount must not be used
        {"income": "OK", "verified_income_monthly_paise": None},
    ],
)
def test_section_10_2_unverified_income_gives_no_terms(changes):
    result = decide(**changes)
    assert (result.outcome, result.reason_codes) == ("REFER", ["INCOME_UNVERIFIED"])
    assert result.terms is None and result.capacity_paise is None


# --- Offer amount (10.4) ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("said", "codes"),
    [(0, ["OFFER_BELOW_MIN"]), (6000000, ["OFFER_BELOW_MIN", "INCOME_MISMATCH"])],
)
def test_section_10_2_zero_verified_income_means_zero_capacity(said, codes):
    result = decide(declared(said, 500000), verified_income_monthly_paise=0)
    assert (result.outcome, result.capacity_paise) == ("DECLINE", 0)
    assert result.reason_codes == codes and result.terms is None


def test_section_10_4_obligations_above_half_the_income_give_zero_capacity():
    result = decide(
        declared(6000000, 3000000), bureau_obligations_monthly_paise=3000000
    )  # max_emi is exactly zero
    assert (result.outcome, result.capacity_paise) == ("DECLINE", 0)


@pytest.mark.parametrize(
    ("cost", "outcome", "codes"),
    [
        (100000 * RUPEE, "APPROVE", []),
        (100000 * RUPEE - 1, "DECLINE", ["OFFER_BELOW_MIN"]),  # rounds down to 99,000
    ],
)
def test_section_10_2_minimum_offer_boundary(cost, outcome, codes):
    result = decide({"course_cost_paise": cost})
    assert (result.outcome, result.reason_codes) == (outcome, codes)


@pytest.mark.parametrize(
    ("fields", "offer"),
    [
        ({"requested_amount_paise": 33333300}, 33300000),  # rounded down to 1,000 rupees
        ({"course_cost_paise": 40050000}, 40000000),
        ({"requested_amount_paise": 200000000, "course_cost_paise": 900000000}, 200000000),
    ],
)
def test_section_10_4_offer_is_the_lowest_limit_rounded_down(fields, offer):
    result = decide(
        {**fields, **declared(50000000, 500000)}, verified_income_monthly_paise=50000000
    )
    assert result.terms.offer_amount_paise == offer


def test_section_10_4_the_product_maximum_always_applies():
    result = decide(
        {
            "requested_amount_paise": 300000000,
            "course_cost_paise": 900000000,
            **declared(50000000, 500000),
        },
        verified_income_monthly_paise=50000000,
    )
    assert result.terms.offer_amount_paise == 200000000


# --- Outcomes (DEC-03) -----------------------------------------------------------------------


def test_DEC_03_every_rule_is_evaluated_and_decline_wins():
    result = decide(
        {"applicant_dob": "2010-01-01", **declared(9000000, 900000)},
        bureau_score=640,
        pan="MISMATCH",
        documents="MISMATCH",
        verified_income_monthly_paise=2000000,
    )
    assert result.outcome == DecisionOutcome.DECLINE
    assert result.reason_codes == [
        "AGE_BELOW_18",
        "SCORE_BELOW_MIN",
        "OFFER_BELOW_MIN",
        "INCOME_MISMATCH",
        "OBLIGATION_MISMATCH",
        "PAN_MISMATCH",
        "DOCUMENT_MISMATCH",
    ]
    assert result.terms is None


def test_DEC_03_a_decline_with_a_refer_keeps_both_codes():
    result = decide(bureau_score=640, pan="MISMATCH")
    assert (result.outcome, result.reason_codes) == ("DECLINE", ["SCORE_BELOW_MIN", "PAN_MISMATCH"])


def test_DEC_03_unverified_income_does_not_hide_a_hard_decline():
    result = decide(bureau_score=640, income="UNAVAILABLE", verified_income_monthly_paise=None)
    assert result.outcome == "DECLINE"
    assert result.reason_codes == ["SCORE_BELOW_MIN", "INCOME_UNVERIFIED"]


def test_DEC_03_every_policy_code_can_happen():
    seen = {
        code
        for result in (
            decide({"applicant_dob": "2010-01-01"}, bureau_score=640),
            decide(bureau_score=680, pan="MISMATCH", documents="MISMATCH"),
            decide(declared(9000000, 900000), verified_income_monthly_paise=0),
            decide(bureau="NOT_FOUND", income="UNAVAILABLE"),
            decide(bureau="UNAVAILABLE"),
        )
        for code in result.reason_codes
    }
    assert seen == set(PolicyCode)


# --- Purity and allowed inputs (DEC-01, DEC-04) ----------------------------------------------


def test_DEC_01_the_same_inputs_give_the_same_decision_and_are_not_changed():
    fields, given = dict(FIELDS), checks()
    assert evaluate(fields, given, POLICY) == evaluate(fields, given, POLICY)
    assert fields == FIELDS and given == checks()


@pytest.mark.parametrize(
    "key",
    ["religion", "caste", "gender", "disability", "accent", "appearance", "location", "language"],
)
def test_DEC_04_forbidden_facts_cannot_be_inputs(key):
    with pytest.raises(ValidationError):
        decide({key: "x"})
    with pytest.raises(ValidationError):
        checks(**{key: "x"})


@pytest.mark.parametrize("key", ["face_score", "face", "liveness"])
def test_DEC_04_face_and_liveness_results_cannot_be_inputs(key):
    with pytest.raises(ValidationError):
        checks(**{key: 0.4})


def test_DEC_04_descriptive_fields_never_change_the_result():
    baseline = decide(bureau_score=680)
    for key, other in {
        "applicant_name": "Zoya Khan",
        "coapplicant_name": "Mary Dsouza",
        "institution_name": "Another Institute",
        "course_name": "Fine Arts",
        "course_duration_months": 12,
        "coapplicant_relation": "GUARDIAN",
        "coapplicant_employment": "OTHER",
    }.items():
        assert decide({key: other}, bureau_score=680) == baseline, key


def test_DEC_04_the_accepted_fields_are_exactly_the_contract():
    schema = json.loads((ROOT / "contracts/fields.schema.json").read_text("utf-8"))
    assert set(ConfirmedFields.model_fields) == set(schema["properties"])
    for key in schema["required"]:
        with pytest.raises(ValidationError):
            evaluate({k: v for k, v in FIELDS.items() if k != key}, checks(), POLICY)


@pytest.mark.parametrize("bad", [50000000.0, "50000000", True, -1])
def test_D_12_money_must_be_whole_paise(bad):
    with pytest.raises(ValidationError):
        decide({"requested_amount_paise": bad})


# --- Loan maths (10.5, 10.6) -----------------------------------------------------------------


@pytest.mark.parametrize("months", [12, 60, 120])
@pytest.mark.parametrize("rate", [1100, 1250, 1400])
@pytest.mark.parametrize("principal", [10000000, 66600000, 200000000])
def test_section_10_5_the_schedule_adds_up(principal, rate, months):
    rows = maths.schedule(principal, rate, months)
    assert [r.number for r in rows] == list(range(1, months + 1))
    assert rows[0].opening_paise == principal and rows[-1].closing_paise == 0
    assert sum(r.principal_paise for r in rows) == principal
    assert {r.instalment_paise for r in rows[:-1]} == {maths.emi(principal, rate, months)}
    for row, following in pairwise(rows):
        assert row.closing_paise == following.opening_paise
    for row in rows:
        assert row.instalment_paise == row.principal_paise + row.interest_paise
        assert row.closing_paise == row.opening_paise - row.principal_paise
    # Rounding only ever moves the last instalment by a few rupees.
    assert abs(rows[-1].instalment_paise - rows[0].instalment_paise) < 300


def test_section_10_5_rounding_is_half_up():
    assert [maths.half_up(Decimal(v)) for v in ("0.4999", "0.5", "1.5", "2.5")] == [0, 1, 2, 3]


def test_section_10_6_apr_without_fees_equals_the_interest_rate():
    rows = maths.schedule(50000000, 1100, 60)
    assert maths.apr_bps(50000000, [r.instalment_paise for r in rows]) == 1100


# RBI's illustration for a hypothetical loan: 20,000 rupees, 24 monthly instalments, 15% fixed,
# charges of 400. Read on 2026-12-26 from RBI's draft NBFC Responsible Business Conduct
# Directions, 2025 (rbi.org.in/scripts/BS_ViewREwiseDraftDirections.aspx?id=228), which reprint
# it. The circular's own Annex B PDF sits behind a CAPTCHA and was not opened.
RBI_LOAN, RBI_RATE, RBI_MONTHS, RBI_CHARGES = 2000000, 1500, 24, 40000


def test_section_10_6_reproduces_the_apr_in_the_rbi_illustration():
    rows = maths.schedule(RBI_LOAN, RBI_RATE, RBI_MONTHS)
    assert rows[0].instalment_paise == 96973  # RBI: 969.73, then shown as 970
    assert round(sum(r.interest_paise for r in rows) / 100) == 3274
    net = RBI_LOAN - RBI_CHARGES
    assert net == 1960000
    assert maths.apr_bps(net, [r.instalment_paise for r in rows]) == 1707


def test_section_10_6_rbi_first_rows_match_after_rounding_to_rupees():
    rows = maths.schedule(RBI_LOAN, RBI_RATE, RBI_MONTHS)
    assert [round(r.interest_paise / 100) for r in rows[:4]] == [250, 241, 232, 223]
    assert [round(r.principal_paise / 100) for r in rows[:4]] == [720, 729, 738, 747]
