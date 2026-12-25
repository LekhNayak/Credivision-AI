"""Compare what people say or type, whatever the Unicode form, script digits or spacing."""

import re
import unicodedata

_FRACTIONS = {"½": " and a half ", "¼": " and a quarter ", "¾": " ? "}
_DROP = re.compile("[\u093c\u200b-\u200d\ufeff]")  # nukta and zero-width characters


def tidy(text: str) -> str:
    """The form we store: composed Unicode and single spaces."""
    return " ".join(unicodedata.normalize("NFC", text).split())


def quoted_in(quote: str, turn: str) -> bool:
    """INT-04: the evidence must be the applicant's own words."""
    return bool(tidy(quote)) and tidy(quote) in tidy(turn)


def canonical(text: str) -> str:
    """The form we match on: lower case, Latin digits, no nukta, one kind of nasal sign."""
    for sign, words in _FRACTIONS.items():
        text = text.replace(sign, words)
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)
    text = _DROP.sub("", unicodedata.normalize("NFD", text)).replace("ँ", "ं")
    return " ".join(text.casefold().replace("’", "'").split())


# Contact and identity details belong in the form, never in a transcript or an LLM request
# (section 7.1, SEC-03, SEC-09).
# shortcut: catches typed digits only, not digits spoken as words. Add those if they ever show up.
_PRIVATE = re.compile(
    r"""[^\s@]+@[^\s@]+\.[^\s@]+                       # email
    | (?<![A-Za-z0-9])[A-Za-z]{5}\s?\d{4}\s?[A-Za-z](?![A-Za-z0-9])  # PAN
    | (?<!\d)(?:\d{4}[ -]?){2,4}\d{4}(?!\d)             # Aadhaar or card
    | (?<!\d)\d{5}[ -]\d{5}(?!\d)                       # phone, spaced
    | \d{10,}                                           # any other long number
    """,
    re.VERBOSE,
)


def redact(text: str) -> str:
    return _PRIVATE.sub("[removed]", text)
