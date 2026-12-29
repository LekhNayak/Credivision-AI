"""Decide whether a value the LLM extracted may be saved (INT-04, INT-05, INT-06, INT-12)."""

from typing import Literal, NamedTuple

from app.core.interfaces import ExtractionCandidate
from app.interview.normalise import is_plain_text, normalise, only_numbers, unsupported
from app.interview.text import quoted_in, spoken, tidy
from app.products import FieldError, load_product, validate_value

MIN_CONFIDENCE = 0.80

Verdict = Literal["OK", "IGNORED", "UNCLEAR"]


class Judged(NamedTuple):
    verdict: Verdict  # IGNORED: not a field, or nothing the applicant said. UNCLEAR: ask again
    value: str | int | None = None


def judge(turn: str, candidate: ExtractionCandidate) -> Judged:
    try:
        field = load_product().field(candidate.field_key)
    except FieldError:
        return Judged("IGNORED")
    quote = candidate.evidence_quote
    if not quoted_in(quote, turn):
        return Judged("IGNORED")
    theirs = candidate.normalized_value
    ours = normalise(field.key, turn, tidy(quote))
    if field.type == "string":
        value = theirs if isinstance(theirs, str) else ours
        if value is None or not is_plain_text(field.key, str(value)):
            return Judged("UNCLEAR")
        person = field.key.endswith("applicant_name")
        if not spoken(str(value), quote, person=person):
            return Judged("UNCLEAR")
        if person and not spoken(str(ours or quote), str(value), person=True):
            return Judged("UNCLEAR")  # the model left out a part of the name
        if not is_plain_text(field.key, quote):
            return Judged("UNCLEAR")  # an instruction, or a whole sentence instead of a name
    elif ours is None and field.type != "enum":
        return Judged("UNCLEAR")  # Python must be able to confirm numbers and dates itself
    elif (
        ours is not None
        and theirs is not None
        and not _same(field.key, ours, theirs)
        and not _clearly_ours(field.key, turn, quote, ours, theirs)
    ):
        return Judged("UNCLEAR")
    else:
        value = theirs if ours is None else ours
        if field.type == "enum" and unsupported(field.key, turn, tidy(quote), str(value)):
            return Judged("UNCLEAR")
    try:
        value = validate_value(field.key, value)
    except FieldError:
        return Judged("UNCLEAR")
    if field.critical and candidate.confidence < MIN_CONFIDENCE:
        return Judged("UNCLEAR")
    return Judged("OK", value)


def _same(key: str, ours: str | int, theirs: str | int) -> bool:
    if key.endswith("_paise") and isinstance(ours, int) and isinstance(theirs, int):
        return abs(ours - theirs) < 100  # 12 months rarely divide a yearly income exactly
    return ours == theirs


def _clearly_ours(key: str, turn: str, quote: str, ours: str | int, theirs: str | int) -> bool:
    """The model misread a number that Python reads clearly, so Python's reading counts (SC-18)."""
    if not only_numbers(turn, tidy(quote)):
        return False
    if key.endswith("_paise"):
        # Far apart is another meaning, such as a yearly income in answer to the turn before.
        return isinstance(ours, int) and isinstance(theirs, int) and ours < 2 * theirs < 4 * ours
    return True
