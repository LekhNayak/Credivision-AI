"""Plain-language text for reason codes, from reasons.yaml (DEC-05, UX-08)."""

from collections.abc import Iterable
from enum import StrEnum
from pathlib import Path

import yaml

from app.core.enums import Language
from app.core.schemas import ReasonView

TEXTS: dict[str, dict[str, str]] = yaml.safe_load(
    (Path(__file__).parent / "reasons.yaml").read_text("utf-8")
)


class OfferLimit(StrEnum):
    """Why an offer is lower than the amount requested."""

    CAPACITY = "OFFER_LIMITED_BY_CAPACITY"
    COURSE_COST = "OFFER_LIMITED_BY_COURSE_COST"
    PRODUCT_MAX = "OFFER_LIMITED_BY_PRODUCT_MAX"
    ROUNDED = "OFFER_ROUNDED_DOWN"


def explain(codes: Iterable[str], language: Language) -> list[ReasonView]:
    return [
        ReasonView(code=code, message=TEXTS.get(code, TEXTS["UNKNOWN"])[language]) for code in codes
    ]
