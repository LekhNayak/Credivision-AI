"""Compare what people say or type, whatever the Unicode form, script digits or spacing."""

import re
import unicodedata
from difflib import SequenceMatcher
from itertools import pairwise

_FRACTIONS = {"½": " and a half ", "¼": " and a quarter ", "¾": " ? "}
_SMALL_WORDS = {"of", "in", "and", "the"}
_TITLES = {"mr", "mrs", "ms", "dr", "shri", "smt", "ji", "श्री", "श्रीमती", "जी"}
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


def _sounds(word: str, person: bool) -> set[str]:
    """ "नेहा" and "neha" both become "nh". English words and initials have other readings."""
    if not word.isascii():
        word = word.replace("व्ह", "व")
        return {"".join(_SOUNDS.get(letter, "") for letter in word).removesuffix("v")}  # राव, Rao
    if person:
        return {_latin_sound(word)}
    english = re.sub(r"(?<=[aeiou])([a-z])\1", r"\1", word).replace("ch", "k")  # college, tech
    english = re.sub(r"g(?=[eiy])", "j", re.sub(r"sc(?=[eiy])", "s", english))
    english = re.sub(r"(?<=[aeiou])s(?=[aeiou])", "z", english)  # business
    letters = word.replace("h", "ch").replace("g", "j")  # PhD, PGDM
    letters = re.sub(r"c(?!h)", "s", letters)  # BCA
    return {_latin_sound(reading) for reading in (word, english, letters)}


def _latin_sound(word: str) -> str:
    word = re.sub(r"c(?=[eiy])", "s", word)
    word = re.sub(r"c(?!h)|q", "k", word).replace("x", "ks")
    word = re.sub(r"(?<=[bcdgjkpst])h", "", word)
    word = re.sub(r"[^a-z]|[aeiou]", "", word.translate(str.maketrans("wfzm", "vpjn")))
    return word.removesuffix("v")


def spoken(value: str, quote: str, *, person: bool = False) -> bool:
    """Is every word of a name or course among the quoted words?

    A model may write "नेहा वर्मा" as "Neha Verma", so words in another script are compared by
    their consonants. That is rough, and the applicant still confirms the spelling.
    """
    said, heard = words(value).split(), words(quote).split()
    said_pairs, heard_pairs = _pairs(said), _pairs(heard)

    def alike(a: str, b: str, *, exact: bool = False) -> bool:
        if a == b or a.isascii() == b.isascii():
            return a == b
        return any(
            # "Chemical" isn't "Mechanical". "University" starts with a spoken y.
            x.lstrip("y")[:1] == y.lstrip("y")[:1]
            and (x == y or (not exact and SequenceMatcher(None, x, y).ratio() > 0.8))
            for x in _sounds(a, person)
            for y in _sounds(b, person)
        )

    def found(i: int) -> bool:
        if any(alike(said[i], other) for other in heard):
            return True
        # "B.Tech" is two words and "बीटेक" is one, or the other way round.
        joined = said_pairs[max(i - 1, 0) : i + 1]
        return any(alike(said[i], pair, exact=True) for pair in heard_pairs) or any(
            alike(pair, other, exact=True) for pair in joined for other in heard
        )

    return all(found(i) for i, word in enumerate(said) if word not in _SMALL_WORDS | _TITLES)


def _pairs(split: list[str]) -> list[str]:
    return [first + second for first, second in pairwise(split)]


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
