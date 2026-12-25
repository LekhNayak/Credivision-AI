"""Compare what a document says with what the applicant confirmed (DOC-05, DOC-06).

OK needs clear agreement. Anything uncertain is REVIEW, and an officer looks at both. These
functions only compare: they never pick a winner or change a value.
"""

import unicodedata
from collections import Counter

from app.core.enums import CheckStatus

TITLES = {"mr", "mrs", "ms", "miss", "dr", "shri", "sri", "smt", "kumari"}
FILLER = {"of", "the", "and", "in", "for"}


def _words(text: str, ignore: set[str]) -> list[str]:
    plain = unicodedata.normalize("NFKC", text).casefold().replace("&", " and ")
    spaced = "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in plain)
    return [word for word in spaced.split() if word not in ignore]


def _settled(a: list[str], b: list[str]) -> CheckStatus | None:
    """The easy answers: nothing to compare, the same words, or two different scripts."""
    if not a or not b:
        return CheckStatus.REVIEW
    if sorted(a) == sorted(b) or "".join(a) == "".join(b):
        return CheckStatus.OK
    if not "".join([*a, *b]).isascii():
        return CheckStatus.REVIEW
    return None


def match_name(a: str | None, b: str | None) -> CheckStatus:
    first, second = _words(a or "", TITLES), _words(b or "", TITLES)
    if (easy := _settled(first, second)) is not None:
        return easy
    same = Counter(first) & Counter(second)
    left, right = Counter(first) - same, Counter(second) - same
    for short, long in ((left, right), (right, left)):  # an initial can stand for one word
        for initial in [word for word in short.elements() if len(word) == 1]:
            word = next((w for w in long.elements() if len(w) > 1 and w[0] == initial), None)
            if word:
                short[initial] -= 1
                long[word] -= 1
    unexplained = left.total() > 0, right.total() > 0
    if all(unexplained):
        return CheckStatus.MISMATCH
    # A middle initial is common. A first name or surname given only as an initial is a guess.
    full_words = sum(count for word, count in same.items() if len(word) > 1)
    if full_words >= 2 and not any(unexplained):
        return CheckStatus.OK
    return CheckStatus.REVIEW


def match_text(a: str | None, b: str | None) -> CheckStatus:
    """Institution and course names. A shortened name is uncertain, not wrong."""
    first, second = _words(a or "", FILLER), _words(b or "", FILLER)
    if (easy := _settled(first, second)) is not None:
        return easy
    shared = len(set(first) & set(second))
    close = shared * 2 > min(len(set(first)), len(set(second)))
    return CheckStatus.REVIEW if close else CheckStatus.MISMATCH


def match_exact(a: object, b: object) -> CheckStatus:
    if a is None or b is None:
        return CheckStatus.REVIEW
    return CheckStatus.OK if a == b else CheckStatus.MISMATCH
