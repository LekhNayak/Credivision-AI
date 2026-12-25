"""The rules (SDD section 10): (confirmed fields, check results, policy) -> decision.

Pure and deterministic (DEC-01). It reads no clock, database or setting.
"""

from collections.abc import Mapping
from datetime import date
from typing import Annotated, Any

from pydantic import Field

from app.core.enums import CheckStatus, DecisionOutcome
from app.core.interfaces import CheckResults, Frozen
from app.core.schemas import Terms
from app.decision import maths
from app.decision.policy import Policy, PolicyCode
from app.products import age_on

Whole = Annotated[int, Field(strict=True, ge=0)]


class ConfirmedFields(Frozen):
    """The snapshot, as in contracts/fields.schema.json. Any other key is refused (DEC-04)."""

    applicant_name: str
    applicant_dob: date
    course_name: str
    institution_name: str
    course_duration_months: Whole
    course_cost_paise: Whole
    requested_amount_paise: Whole
    tenure_months: Annotated[Whole, Field(ge=1)]
    coapplicant_name: str
    coapplicant_relation: str
    coapplicant_employment: str
    coapplicant_income_monthly_paise: Whole
    coapplicant_obligations_monthly_paise: Whole


class Decision(Frozen):
    outcome: DecisionOutcome
    reason_codes: list[PolicyCode]
    capacity_paise: int | None
    terms: Terms | None


def evaluate(snapshot: Mapping[str, Any], checks: CheckResults, policy: Policy) -> Decision:
    given = ConfirmedFields.model_validate(snapshot)
    # A value counts only when its own check succeeded.
    bureau_ok = checks.bureau == CheckStatus.OK
    score = checks.bureau_score if bureau_ok else None
    bureau_obligations = checks.bureau_obligations_monthly_paise if bureau_ok else None
    income = checks.verified_income_monthly_paise if checks.income == CheckStatus.OK else None

    rate, capacity, offer = _rate(score, policy), None, None
    if income is not None:
        obligations = max(given.coapplicant_obligations_monthly_paise, bureau_obligations or 0)
        capacity = maths.capacity(income, obligations, rate, given.tenure_months, policy)
        offer = maths.round_down(
            min(
                given.requested_amount_paise,
                given.course_cost_paise,
                capacity,
                policy.max_offer_paise,
            ),
            policy.rounding_step_paise,
        )

    # Every rule is evaluated (DEC-03). The order is the order of the table in section 10.2.
    applies = {
        PolicyCode.AGE_BELOW_18: age_on(given.applicant_dob, checks.as_of) < policy.min_age,
        PolicyCode.SCORE_BELOW_MIN: score is not None and score < policy.min_score,
        PolicyCode.OFFER_BELOW_MIN: offer is not None and offer < policy.min_offer_paise,
        PolicyCode.SCORE_BORDERLINE: score is not None
        and policy.min_score <= score < policy.clear_score,
        PolicyCode.NO_CREDIT_HISTORY: checks.bureau == CheckStatus.NOT_FOUND
        or (bureau_ok and score is None),
        PolicyCode.INCOME_MISMATCH: income is not None
        and _differs(given.coapplicant_income_monthly_paise, income, policy),
        PolicyCode.OBLIGATION_MISMATCH: bureau_obligations is not None
        and _obligations_differ(
            given.coapplicant_obligations_monthly_paise, bureau_obligations, policy
        ),
        PolicyCode.PAN_MISMATCH: checks.pan != CheckStatus.OK,
        PolicyCode.DOCUMENT_MISMATCH: checks.documents != CheckStatus.OK,
        PolicyCode.INCOME_UNVERIFIED: income is None,
        PolicyCode.BUREAU_UNAVAILABLE: checks.bureau not in (CheckStatus.OK, CheckStatus.NOT_FOUND),
    }
    codes = [code for code, applied in applies.items() if applied]
    outcomes = {policy.outcomes[code] for code in codes}
    outcome = next(
        (o for o in (DecisionOutcome.DECLINE, DecisionOutcome.REFER) if o in outcomes),
        DecisionOutcome.APPROVE,
    )
    terms = None
    if capacity is not None and offer is not None and outcome != DecisionOutcome.DECLINE:
        terms = _terms(given, capacity, offer, rate, policy)
    return Decision(outcome=outcome, reason_codes=codes, capacity_paise=capacity, terms=terms)


def _rate(score: int | None, policy: Policy) -> int:
    if score is None:
        return policy.no_score_rate_bps
    for band in policy.rate_bands:
        if score >= band.min_score:
            return band.annual_rate_bps
    # Below every band the case is declined. The rate only decides if OFFER_BELOW_MIN applies too.
    return policy.rate_bands[-1].annual_rate_bps


def _differs(declared: int, verified: int, policy: Policy) -> bool:
    return abs(declared - verified) * 100 > policy.mismatch_tolerance_percent * verified


def _obligations_differ(declared: int, bureau: int, policy: Policy) -> bool:
    if bureau == 0:
        return declared > policy.zero_bureau_allowance_paise
    return _differs(declared, bureau, policy)


def _terms(given: ConfirmedFields, capacity: int, offer: int, rate: int, policy: Policy) -> Terms:
    rows = maths.schedule(offer, rate, given.tenure_months)
    interest = sum(row.interest_paise for row in rows)
    fee = maths.percent_of(offer, policy.processing_fee_percent)
    tax = maths.percent_of(fee, policy.fee_tax_percent)
    net = offer - fee - tax
    return Terms(
        requested_amount_paise=given.requested_amount_paise,
        capacity_paise=capacity,
        offer_amount_paise=offer,
        annual_rate_bps=rate,
        tenure_months=given.tenure_months,
        emi_paise=rows[0].instalment_paise,
        final_instalment_paise=rows[-1].instalment_paise,
        total_interest_paise=interest,
        total_payable_paise=offer + interest,
        processing_fee_paise=fee,
        fee_tax_paise=tax,
        net_disbursed_paise=net,
        apr_bps=maths.apr_bps(net, [row.instalment_paise for row in rows]),
    )
