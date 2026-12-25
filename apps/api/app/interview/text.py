"""Compare what people say or type, whatever the Unicode form, script digits or spacing."""

import re
import unicodedata
from difflib import SequenceMatcher

_FRACTIONS = {"½": " and a half ", "¼": " and a quarter ", "¾": " ? "}
_SMALL_WORDS = {"of", "in", "and", "the"}
_DROP = re.compile("[\u093c\u200b-\u200d\ufeff]")  # nukta and zero-width characters


def tidy(text: str) -> str:
    """The form we store: composed Unicode and single spaces."""
    return " ".join(unicodedata.normalize("NFC", text).split())


def quoted_in(quote: str, turn: str) -> bool:
    """INT-04: the evidence must be the applicant's own words."""
    return bool(tidy(quote)) and tidy(quote) in tidy(turn)


def fold(text: str) -> str:
    """Drop the Devanagari marks that people and speech recognition write differently."""
    return _DROP.sub("", unicodedata.normalize("NFD", text)).replace("ँ", "ं")


def canonical(text: str) -> str:
    """The form we match on: lower case, Latin digits, folded marks, single spaces."""
    for sign, words_for in _FRACTIONS.items():
        text = text.replace(sign, words_for)
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() else c for c in text)
    return " ".join(fold(text).casefold().replace("’", "'").split())


def words(text: str) -> str:
    """Only the words, padded, so " loan " matches a whole word in any script."""
    spaced = re.sub(r"[^\w'\u0900-\u0963\u0966-\u097f]+", " ", f" {canonical(text)} ")
    return spaced.replace("'s ", " ")


# Consonants that Hindi and Marathi names keep when they are written in Latin letters.
_SOUNDS = {
    letter: sound
    for sound, letters in {
        "k": "कख", "g": "गघ", "n": "ङञणनंम", "c": "चछ", "j": "जझ", "t": "टठतथ", "d": "डढदध",
        "p": "पफ", "b": "बभ", "y": "य", "r": "र", "l": "लळ", "v": "व", "s": "शषस",
        "h": "ह",
    }.items()
    for letter in letters
}  # fmt: skip


def _sound(word: str) -> str:
    """ "नेहा" and "neha" both become "nh"."""
    if not word.isascii():
        return "".join(_SOUNDS.get(letter, "") for letter in word).removesuffix("v")  # राव, Rao
    word = re.sub(r"c(?=[eiy])", "s", word)
    word = re.sub(r"c(?!h)|q", "k", word).replace("x", "ks")
    word = re.sub(r"(?<=[bcdgjkpst])h", "", word)
    word = re.sub(r"[^a-z]|[aeiou]", "", word.translate(str.maketrans("wfzm", "vpjn")))
    return word.removesuffix("v")


def spoken(value: str, quote: str) -> bool:
    """Is every word of a name or course among the quoted words?

    A model may write "नेहा वर्मा" as "Neha Verma", so words in another script are compared by
    their consonants. That is rough, and the applicant still confirms the spelling.
    """
    heard = words(quote).split()

    def found(word: str) -> bool:
        if word in heard:
            return True
        return any(
            word.isascii() != other.isascii()
            and SequenceMatcher(None, _sound(word), _sound(other)).ratio() >= 0.8
            for other in heard
        )

    return all(found(word) for word in words(value).split() if word not in _SMALL_WORDS)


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
