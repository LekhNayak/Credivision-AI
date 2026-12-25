"""Decide whether a value the LLM extracted may be saved (INT-04, INT-05, INT-06, INT-12)."""

import re
from typing import Literal, NamedTuple

from app.core.interfaces import ExtractionCandidate
from app.interview.normalise import is_plain_text, normalise
from app.interview.text import quoted_in, tidy, words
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
        if field.critical and not _spoken(str(value), quote):
            return Judged("UNCLEAR")
    elif ours is None and field.type != "enum":
        return Judged("UNCLEAR")  # Python must be able to confirm numbers and dates itself
    elif ours is not None and theirs is not None and not _same(ours, theirs):
        return Judged("UNCLEAR")
    else:
        value = theirs if ours is None else ours
    try:
        value = validate_value(field.key, value)
    except FieldError:
        return Judged("UNCLEAR")
    if field.critical and candidate.confidence < MIN_CONFIDENCE:
        return Judged("UNCLEAR")
    return Judged("OK", value)


def _same(ours: str | int, theirs: str | int) -> bool:
    if isinstance(ours, int) and isinstance(theirs, int):
        return abs(ours - theirs) < 100  # 12 months rarely divide a yearly income exactly
    return ours == theirs


def _spoken(name: str, quote: str) -> bool:
    """A name must be made of quoted words. A name in another script can't be compared."""
    said = words(quote)
    latin = re.compile("[a-z]")
    if bool(latin.search(words(name))) != bool(latin.search(said)):
        return True
    return set(words(name).split()) <= set(said.split())
