"""Plain-language text for reason codes (DEC-05). Task T1-C fills this in."""

from collections.abc import Iterable

from app.core.enums import Language
from app.core.schemas import ReasonView


def explain(codes: Iterable[str], language: Language) -> list[ReasonView]:
    return [ReasonView(code=code, message=code) for code in codes]
