"""The versioned policy file (DEC-02)."""

from datetime import date
from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from app.core.enums import DecisionOutcome, ProductCode

POLICIES = Path(__file__).parent / "policies"


class PolicyCode(StrEnum):
    AGE_BELOW_18 = "AGE_BELOW_18"
    SCORE_BELOW_MIN = "SCORE_BELOW_MIN"
    OFFER_BELOW_MIN = "OFFER_BELOW_MIN"
    SCORE_BORDERLINE = "SCORE_BORDERLINE"
    NO_CREDIT_HISTORY = "NO_CREDIT_HISTORY"
    INCOME_MISMATCH = "INCOME_MISMATCH"
    OBLIGATION_MISMATCH = "OBLIGATION_MISMATCH"
    PAN_MISMATCH = "PAN_MISMATCH"
    DOCUMENT_MISMATCH = "DOCUMENT_MISMATCH"
    INCOME_UNVERIFIED = "INCOME_UNVERIFIED"
    BUREAU_UNAVAILABLE = "BUREAU_UNAVAILABLE"


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RateBand(_Config):
    min_score: StrictInt
    annual_rate_bps: StrictInt


class Policy(_Config):
    version: str
    product_code: ProductCode
    outcomes: dict[PolicyCode, Literal[DecisionOutcome.DECLINE, DecisionOutcome.REFER]]
    min_age: StrictInt
    min_score: StrictInt
    clear_score: StrictInt
    mismatch_tolerance_percent: StrictInt
    zero_bureau_allowance_paise: StrictInt
    rate_bands: list[RateBand] = Field(min_length=1)
    no_score_rate_bps: StrictInt
    max_obligations_percent: StrictInt
    min_offer_paise: StrictInt
    max_offer_paise: StrictInt
    rounding_step_paise: StrictInt
    processing_fee_percent: StrictInt
    fee_tax_percent: StrictInt
    kfs_validity_working_days: StrictInt = Field(ge=3)  # OFR-03
    cooling_off_days: StrictInt = Field(ge=1)  # OFR-07
    holidays: frozenset[date]

    @model_validator(mode="after")
    def _complete(self) -> Self:
        if missing := set(PolicyCode) - set(self.outcomes):
            raise ValueError(f"No outcome for {sorted(missing)}")
        scores = [band.min_score for band in self.rate_bands]
        if scores != sorted(scores, reverse=True):
            raise ValueError("List the highest rate band first")
        return self


@cache
def load_policy(version: str) -> Policy:
    raw = yaml.safe_load((POLICIES / f"{version}.yaml").read_text("utf-8"))
    policy = Policy.model_validate(raw)
    if policy.version != version:
        raise ValueError(f"{version}.yaml says it is {policy.version}")
    return policy
