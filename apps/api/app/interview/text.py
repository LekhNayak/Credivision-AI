"""Compare what people say or type, whatever the Unicode form, script digits or spacing."""

import re
import unicodedata
from difflib import SequenceMatcher
from itertools import pairwise

_FRACTIONS = {"½": " and a half ", "¼": " and a quarter ", "¾": " ? "}
_SMALL_WORDS = {"of", "in", "and", "the"}
_TITLES = {"mr", "mrs", "ms", "dr", "shri", "smt", "ji", "श्री", "श्रीमती", "जी"}
# Around a person's name only, and only at that end: Meena Kumari keeps both words.
_BEFORE_NAME = "mr mrs ms miss dr shri smt late श्री श्रीमती श्रीमान सौ कु कुमारी सुश्री डॉ डॉक्टर मिस्टर"
_AFTER_NAME = "ji sir madam जी सर मैडम मॅडम"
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


# How an initialism is spelled out in Devanagari: आयटीआय is ITI, not IIT.
_LETTER_NAMES = (
    "a:ए b:बी c:सी d:डी e:ई f:एफ g:जी h:एच i:आय,आई j:जे k:के l:एल m:एम n:एन o:ओ p:पी q:क्यू "
    "r:आर s:एस t:टी u:यू v:वी,व्ही w:डब्ल्यू x:एक्स y:वाय z:झेड,जेड"
)
# The Latin letters a name can start with, for each Devanagari vowel.
_VOWEL_STARTS = {
    "अ": "a", "आ": "a", "इ": "ie", "ई": "ie", "उ": "uo", "ऊ": "uo",
    "ए": "ea", "ऐ": "ae", "ओ": "o", "औ": "ao", "ऑ": "ao",
}  # fmt: skip
# College words that are translated, not transliterated.
_TRANSLATED = {
    "विद्यापीठ": "university",
    "विश्वविद्यालय": "university",
    "महाविद्यालय": "college",
    "अभियांत्रिकी": "engineering",
    "शासकीय": "government",
    "तंत्रनिकेतन": "polytechnic",
}


def _spelled(word: str) -> str:
    """The letters in a spelled-out initialism, or "" if the word isn't made of letter names."""
    letters = {
        canonical(name): letter
        for letter, names in (entry.split(":") for entry in _LETTER_NAMES.split())
        for name in names.split(",")
    }
    found: list[str | None] = [""] + [None] * len(word)
    for end in range(1, len(word) + 1):
        for name, letter in letters.items():
            start = end - len(name)
            before = found[start] if start >= 0 and word[start:end] == name else None
            if before is not None:
                found[end] = before + letter
                break
    return found[-1] or ""


def _sounds(word: str, person: bool) -> set[str]:
    """ "नेहा" and "neha" both become "nh". English words and initials have other readings."""
    if not word.isascii():
        word = word.replace("व्ह", "व").replace("ऋ", "र").replace("ृ", "्र").replace("सिंह", "सिंग")
        joined = ("ग्य", "द्न्य") if "ज्ञ" in word else ("ज्ञ",)  # ज्ञानेश्वर: Gyan or Dnyan
        return {
            "".join(_SOUNDS.get(c, "") for c in word.replace("ज्ञ", sound)).removesuffix("v")  # राव
            for sound in joined
        }
    if person:
        return {_latin_sound(word)}
    english = re.sub(r"(?<=[aeiou])([a-z])\1", r"\1", word).replace("ch", "k")  # college, tech
    english = re.sub(r"g(?=[eiy])", "j", re.sub(r"sc(?=[eiy])", "s", english))
    english = english.replace("tion", "shn")
    english = re.sub(r"(?<=[aeiouy])s(?=[aeiouy])", "z", english)  # business
    vowel_y = re.sub(r"(?<=[^aeiou])y(?![aeiou])", "", english)  # cyber, physio
    letters = word.replace("h", "ch").replace("g", "j")  # PhD, PGDM
    letters = re.sub(r"c(?!h)", "s", letters)  # BCA
    return {_latin_sound(reading) for reading in (word, english, vowel_y, letters)}


def _latin_sound(word: str) -> str:
    word = re.sub(r"c(?=[eiy])", "s", word)
    word = re.sub(r"c(?!h)|q", "k", word).replace("x", "ks")
    word = re.sub(r"(?<=[bcdgjkpst])h", "", word)
    word = re.sub(r"[^a-z]|[aeiou]", "", word.translate(str.maketrans("wfzm", "vpjn")))
    return word.removesuffix("v")


_BEFORE, _AFTER = set(words(_BEFORE_NAME).split()), set(words(_AFTER_NAME).split())
_TRANSLATED_FORMS = {canonical(word): english for word, english in _TRANSLATED.items()}


def spoken(value: str, quote: str, *, person: bool = False) -> bool:
    """Is every word of a name or course among the quoted words?

    A model may write "नेहा वर्मा" as "Neha Verma", so words in another script are compared by
    their consonants. That is rough, and the applicant still confirms the spelling.
    """
    said, heard = words(value).split(), words(quote).split()
    if person:
        said, heard = _without_titles(said), _without_titles(heard)
    said_pairs, heard_pairs = _pairs(said), _pairs(heard)

    def alike(a: str, b: str, *, exact: bool = False) -> bool:
        if a == b or a.isascii() == b.isascii():
            return a == b
        latin, other = (a, b) if a.isascii() else (b, a)
        if not person and _TRANSLATED_FORMS.get(other) == latin:
            return True
        if len(spelled := _spelled(other)) > 1:
            if spelled == latin:
                return True
            if sorted(spelled) == sorted(latin):
                return False
        # अनिल starts with a vowel and Nil doesn't.
        # अनिल isn't Nil, and उषा isn't Asha.
        if person and len(latin) > 1 and other[0] != "ऋ":
            if "\u0904" <= other[0] <= "\u0914":
                if latin[0] not in _VOWEL_STARTS.get(other[0], "aeiou"):
                    return False
            elif latin[0] in "aeiou":
                return False
        return any(
            # "Chemical" isn't "Mechanical". "University" starts with a spoken y.
            x.lstrip("y")[:1] == y.lstrip("y")[:1]
            and (x == y or (not exact and SequenceMatcher(None, x, y).ratio() > 0.8))
            for x in _sounds(a, person)
            for y in _sounds(b, person)
        )

    # In a name, one spoken word stands for one written word: रवी and राव sound alike.
    taken: dict[int, int] = {}  # heard word -> said word

    def claim(i: int, tried: set[int]) -> bool:
        for j, other in enumerate(heard):
            if j in tried or not alike(said[i], other):
                continue
            tried.add(j)
            if not person or j not in taken or claim(taken[j], tried):
                taken[j] = i
                return True
        return False

    def joined(i: int) -> bool:
        # "B.Tech" is two words and "बीटेक" is one, or the other way round.
        around = said_pairs[max(i - 1, 0) : i + 1]
        return any(alike(said[i], pair, exact=True) for pair in heard_pairs) or any(
            alike(pair, other, exact=True) for pair in around for other in heard
        )

    skipped = set() if person else _SMALL_WORDS | _TITLES
    return all(claim(i, set()) or joined(i) for i, word in enumerate(said) if word not in skipped)


def _without_titles(split: list[str]) -> list[str]:
    before, after = _BEFORE, _AFTER
    while len(split) > 1 and split[0] in before:
        split = split[1:]
    while len(split) > 1 and split[-1] in after:
        split = split[:-1]
    return split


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
