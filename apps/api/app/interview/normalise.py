"""Turn spoken or typed answers into field values, without the LLM (SDD 7.4, INT-05).

Every reader returns None when the words could mean two things. The engine then asks again.
"""

import re
from collections.abc import Iterator
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby, pairwise
from typing import NamedTuple

from app.interview.number_words import (
    ENGLISH,
    ENGLISH_IN_DEVANAGARI,
    HINDI,
    MARATHI,
    MONTHS,
    ORDINALS,
    ROMANISED,
)
from app.interview.text import canonical, fold, tidy, words
from app.products import load_product

# --- Words to number atoms -------------------------------------------------------------------


class Atom(NamedTuple):
    kind: str  # num, unit, ten, literal, hundred, scale, plus, frac, point, and, a, bad
    value: Decimal = Decimal(0)


def _atoms(kind: str, words: str, value: str = "0") -> dict[str, Atom]:
    return {canonical(word): Atom(kind, Decimal(value)) for word in words.split()}


def _english(table: dict[str, int]) -> dict[str, Atom]:
    """English builds 21 to 99 from two words. Hindi and Marathi have one word for each."""

    def kind(value: int) -> str:
        return "ten" if value >= 20 else "unit" if 1 <= value <= 9 else "num"

    return {word: Atom(kind(value), Decimal(value)) for word, value in table.items()}


LEXICON: dict[str, Atom] = {
    **{word: Atom("num", Decimal(v)) for word, v in (ROMANISED | HINDI | MARATHI).items()},
    **_english(ENGLISH),
    **_english(ENGLISH_IN_DEVANAGARI),
    **_atoms("hundred", "hundred सौ sau हंड्रेड", "100"),
    **_atoms("literal", "शंभर shambhar shambar", "100"),
    **_atoms("scale", "thousand thousands k हजार hazar hazaar hajar hajaar", "1000"),
    **_atoms("scale", "थाउजेंड थाउजंड", "1000"),
    **_atoms("scale", "lakh lakhs lac lacs laakh l लाख लैख लैक लक्ष", "100000"),
    **_atoms("scale", "crore crores cr karod करोड कोटी कोटि koti क्रोर", "10000000"),
    **_atoms("plus", "साढे साडे saadhe sadhe saade sade", "0.5"),
    **_atoms("plus", "सवा सव्वा sava sawa savva", "0.25"),
    **_atoms("plus", "पौने पावणे paune pavne pavane", "-0.25"),
    **_atoms("frac", "डेढ दीड dedh deed", "1.5"),
    **_atoms("frac", "ढाई अढाई अडीच dhai dhaai adich", "2.5"),
    **_atoms("frac", "half आधा आधे अर्धा अर्धे अर्धं aadha adha ardha", "0.5"),
    **_atoms("frac", "quarter", "0.25"),
    **_atoms("frac", "पाऊण पाउण paun", "0.75"),
    **_atoms("point", "point पॉइंट पॉईंट दशमलव"),
    **_atoms("and", "and और आणि aur ani"),
    **_atoms("bad", "minus negative माइनस मायनस"),
}
_PREFIXES = ("साढे", "साडे", "सव्वा", "सवा", "पावणे", "पौने")
# Marathi joins and inflects number words: साडेतीन, पाचशे, लाखांचं.
_JOINED = re.compile(r"(.*?)(लाख|हजार|कोटी|करोड|शे)(?:ां|ा|ों|ं)?(?:च[ािीेैं]{0,2}|त|ला|पर्यंत|(पेक्षा))?")
_INFLECTED = re.compile(r"(.+?)(?:ला|चा|ची|चे|चं)")


def _lookup(word: str) -> list[Atom]:
    """The number atoms in one written word, or [] if it is not a number."""
    if len(word) > 30:  # longer than any number word, and it keeps the search below short
        return []
    if word in LEXICON:
        return [LEXICON[word]]
    if match := _JOINED.fullmatch(word):
        head = _lookup(match[1]) if match[1] else []
        if match[2] == "शे":
            return [*head, Atom("hundred", Decimal(100))] if head else []
        if head or not match[1]:  # "more than a lakh" is not one clear number
            return [*head, LEXICON[match[2]], *([Atom("bad")] if match[3] else [])]
    for prefix in _PREFIXES:
        if word.startswith(prefix) and (rest := _lookup(word[len(prefix) :])):
            return [LEXICON[prefix], *rest]
    if (match := _INFLECTED.fullmatch(word)) and match[1] in LEXICON:
        return [LEXICON[match[1]]]
    return []


_GROUPED = re.compile(
    r"(?:0|[1-9]\d*)(?:\.\d+)?"  # 50000 or 3.5
    r"|\d{1,2}(?:,\d{2})*,\d{3}(?:\.\d+)?"  # 3,50,000
    r"|\d{1,3}(?:,\d{3})+(?:\.\d+)?"  # 350,000
)


def _literal(blob: str) -> Atom:
    if _GROUPED.fullmatch(blob):
        return Atom("literal", Decimal(blob.replace(",", "")))
    return Atom("bad")  # 5-6, 15/08/2003 or 1,2,3


# --- Atoms to one number ---------------------------------------------------------------------


class _Unclear(Exception):
    pass


def _coefficient(atoms: list[Atom], i: int) -> tuple[Decimal, int]:
    """Read the part before a scale: "three", "साढे तीन", "two hundred fifty", "2.5"."""

    def kind(at: int) -> str:
        return atoms[at].kind if at < len(atoms) else ""

    def small(at: int) -> tuple[Decimal, int]:
        value = atoms[at].value
        if kind(at) == "ten" and kind(at + 1) == "unit":
            return value + atoms[at + 1].value, at + 2
        return value, at + 1

    first = kind(i)
    if first == "a":
        value, i = Decimal(1), i + 1
    elif first == "plus":
        value, i = atoms[i].value, i + 1
        if kind(i) in ("num", "unit", "literal") and atoms[i].value % 1 == 0:
            value, i = value + atoms[i].value, i + 1
        elif value == Decimal("0.25") and kind(i) in ("scale", "hundred"):
            value += 1
        else:
            raise _Unclear
    elif first == "frac":
        value = atoms[i].value
        i += 2 if kind(i + 1) == "a" else 1  # half a lakh
    elif first in ("num", "unit", "ten", "literal"):
        value, i = small(i)
    else:
        raise _Unclear
    if kind(i) == "point":
        digits, i = "", i + 1
        while kind(i) in ("num", "unit") and atoms[i].value < 10:
            digits, i = f"{digits}{atoms[i].value}", i + 1
        if not digits:
            raise _Unclear
        value += Decimal(f"0.{digits}")
    half = i + (2 if kind(i + 1) == "a" else 1)
    if kind(i) == "and" and kind(half) == "frac" and atoms[half].value < 1:  # two and a half
        value, i = value + atoms[half].value, half + 1
    if kind(i) == "hundred":
        if value >= 100:
            raise _Unclear
        whole = value % 1 == 0
        value, i = value * 100, i + 1
        rest = i + (kind(i) == "and")
        if whole and kind(rest) in ("num", "unit", "ten"):
            tail, i = small(rest)
            value += tail
    return value, i


def _number(atoms: list[Atom], *, year: bool = False) -> Decimal | None:
    """Add up parts with falling scales: crore, lakh, thousand, rest. None if unclear."""
    total, limit, exact, i = Decimal(0), Decimal(0), True, 0
    try:
        while i < len(atoms):
            i += bool(i) and atoms[i].kind == "and"
            if not exact:  # nothing follows "डेढ लाख"
                return None
            value, i = _coefficient(atoms, i)
            scale = Decimal(1)
            if i < len(atoms):
                if atoms[i].kind != "scale" or value >= 1000:
                    return None
                scale, i = atoms[i].value, i + 1
            elif limit and value < 100 and not year:  # "3 lakh 50": 3,50,000 or 3,00,050?
                return None
            if limit and value * scale >= limit:
                return None
            total, limit, exact = total + value * scale, scale, value % 1 == 0
    except (_Unclear, IndexError):
        return None
    return total if atoms else None


# --- Text to runs of numbers -----------------------------------------------------------------


class Token(NamedTuple):
    start: int
    end: int
    word: str
    atoms: list[Atom]


class Run(NamedTuple):
    """Neighbouring number words. `value` is None when they aren't one clear number."""

    first: int  # token index
    last: int
    atoms: list[Atom]
    value: Decimal | None


class Reading(NamedTuple):
    start: int
    end: int
    value: Decimal | None


_TOKEN = re.compile(
    r"(?P<blob>\d(?:[\d.,/\-]*\d)?)(?:(?:st|nd|rd|th)(?![a-z]))?"
    r"|(?P<word>[a-z]+(?:'[a-z]+)?|[\u0900-\u0963\u0970-\u097f]+)"
    r"|(?P<sign>\S)"
)


def prepare(text: str) -> str:
    text = canonical(text)
    text = re.sub(r"(?<=[^\W\d])-(?=[^\W\d])", " ", text)  # twenty-five
    text = re.sub(r"(?<![a-z])lpa(?![a-z])", " lakh per annum", text)
    text = re.sub(r"(?<![a-z])p\.a\.?(?![a-z])", "per annum", text)
    return " ".join(text.split())


def _tokens(text: str) -> list[Token]:
    tokens: list[Token] = []
    for match in _TOKEN.finditer(text):
        if match["blob"]:
            dash = match.start() and text[match.start() - 1] == "-"
            atoms = [Atom("bad") if dash else _literal(match["blob"])]
        else:
            atoms = _lookup(match[0])
        word = "per" if match[0] == "/" else match[0].removesuffix("'s")
        tokens.append(Token(match.start(), match.end(), word, atoms))
    for n, token in enumerate(tokens[:-1]):
        following = tokens[n + 1].atoms
        before_number = bool(following) and following[0].kind in ("scale", "hundred", "frac")
        if token.word in ("a", "an") and before_number:
            tokens[n] = token._replace(atoms=[Atom("a")])
    return tokens


def _runs(tokens: list[Token]) -> list[Run]:
    groups: list[list[int]] = []
    for n, token in enumerate(tokens):
        if token.atoms:
            if groups and groups[-1][-1] == n - 1:
                groups[-1].append(n)
            else:
                groups.append([n])

    def joins(n: int) -> bool:
        return tokens[n].atoms[0].kind == "and"

    def run(group: list[int]) -> Iterator[Run]:
        while group and joins(group[0]):
            group = group[1:]
        while group and joins(group[-1]):
            group = group[:-1]
        if group:
            atoms = [atom for n in group for atom in tokens[n].atoms]
            yield Run(group[0], group[-1], atoms, _number(atoms))

    def split(group: list[int]) -> Iterator[Run]:
        whole = list(run(group))
        if whole and whole[0].value is None:  # "50 thousand and 5 thousand" is two numbers
            for joined, part in groupby(group, joins):
                if not joined:
                    yield from run(list(part))
        else:
            yield from whole

    return [part for group in groups for part in split(group)]


def _words(tokens: list[Token], first: int, end: int) -> str:
    return " " + "".join(f"{token.word} " for token in tokens[first:end])


def _pick(readings: list[Reading], text: str, quote: str | None) -> tuple[bool, Decimal | None]:
    """The one value the quote points at. The whole number counts, even if the quote cuts it."""
    if quote is not None:
        spans = [m.span() for m in re.finditer(re.escape(quote), text)]
        readings = [r for r in readings if any(r.start < end and r.end > at for at, end in spans)]
    values = {r.value for r in readings}
    return bool(readings), values.pop() if len(values) == 1 else None


# --- Money -----------------------------------------------------------------------------------

_CURRENCY = "₹ rs inr rupee rupees rupaye rupaya रुपये रुपए रुपया रुपयों रुपयांचे रुपयांचं रु"
CURRENCY = {canonical(word) for word in _CURRENCY.split()}
_RANGE = {"or", "to", "-", "से", "या", "ते", "किंवा", "ya", "se", "te", "kinva"}
_AND = {"and", "और", "आणि", "aur", "ani"}
_THAN_BEFORE = re.compile(
    r" (more than|less than|at least|at most|above|below|कम से कम|कमीत कमी|किमान) $"
)
_THAN_AFTER = re.compile(
    r"^ (?:से|se) (?:ज्यादा|अधिक|कम|ऊपर|zyada|jyada|kam) |^ (?:or|plus) (?:more|less)? "
    r"|^ पेक्षा (?:जास्त|अधिक|कमी) "
)
_YEAR = re.compile(
    r" (?:(?:per|a|every|each|one) (?:year|yr|annum)|annual|annually|yearly|pa|सालाना|वार्षिक"
    r"|(?:हर|प्रति|दर) (?:साल|वर्ष|वर्षी)|प्रतिवर्ष|दरवर्षी|वर्षाला|वर्षाकाठी|वर्षाचे|वर्षाचं"
    r"|(?:साल|वर्ष) (?:में|का|के|की|भर)|saalana|salana|(?:har|per) saal"
    r"|saal (?:mein|me|ka|ke|ki)|varshala|varshik|darvarshi) "
)
_MONTH = re.compile(
    r" (?:(?:per|a|every|each|one) month|monthly|मासिक|माह|महीने|महीना|महिना|महिन्याला"
    r"|महिन्याचे|महिन्याचं|महिन्याकाठी|दरमहा|mahine|mahina|mahinyala|darmaha) "
)
_OTHER_PERIOD = re.compile(
    r" (?:package|ctc|पैकेज|पॅकेज|(?:per|a) (?:day|week)|daily|weekly|रोज|रोजाना|दररोज|हफ्ते"
    r"|(?:per|a|each|every) term|semester|sem|सेमेस्टर\S*|सेमिस्टर\S*"
    r"|आठवड्याला|roz) "
)


def _period(before: str, after: str, *, before_counts_years: bool) -> str:
    """Whether an amount is per "month", per "year" or on some "other" basis."""
    near = " ".join(after.split(" ")[:5]) + " "
    for part, last in ((near, False), (before, True)):
        found = []
        for name, pattern in (("year", _YEAR), ("month", _MONTH), ("other", _OTHER_PERIOD)):
            for match in pattern.finditer(part):
                # "20 साल की नौकरी" is a length of time, not a yearly amount.
                if not (last and before_counts_years and name == "year" and not match.start()):
                    found.append((match.start(), name))
        if found:
            return (max(found) if last else min(found))[1]
    return ""


def _amounts(text: str) -> list[tuple[Reading, str]]:
    """Each amount of rupees in the text, with its period."""
    tokens = _tokens(text)
    found = _runs(tokens)
    result: list[tuple[Reading, str]] = []
    taken = 0  # words already used as the period of the amount before
    unclear = set()
    for k, (run, following) in enumerate(pairwise(found)):
        link = [t.word for t in tokens[run.last + 1 : following.first] if t.word not in CURRENCY]
        if len(link) == 1 and (link[0] in _RANGE or (link[0] in _AND and _is_small(run, tokens))):
            unclear |= {k, k + 1}
    for k, run in enumerate(found):
        if run.value and k not in unclear and _is_small(run, tokens):
            continue  # "I have 2 sisters" is not money
        start = found[k - 1].last + 1 if k else 0
        end = found[k + 1].first if k + 1 < len(found) else len(tokens)
        clause = next((n for n in range(run.last + 1, end) if tokens[n].word in ".,;!?।"), end)
        before = _words(tokens, max(start, taken), run.first)
        after = _words([t for t in tokens[run.last + 1 : clause] if t.word not in CURRENCY], 0, 99)
        counted = k > 0 and found[k - 1].value != 1 and start >= taken
        period = _period(before, after, before_counts_years=counted)
        if period and _period(" ", after, before_counts_years=False):
            taken = end if k + 1 == len(found) else min(run.last + 4, end)
        value = run.value
        if k in unclear or _THAN_BEFORE.search(before) or _THAN_AFTER.search(after):
            value = None
        result.append((Reading(tokens[run.first].start, tokens[run.last].end, value), period))
    return result


def _is_small(run: Run, tokens: list[Token]) -> bool:
    """A bare number under 1,000: "fifty" could be fifty rupees or fifty thousand."""
    near = [
        t.word for t in (*tokens[max(run.first - 2, 0) : run.first], *tokens[run.last + 1 :][:1])
    ]
    return (
        run.value is not None
        and run.value < 1000
        and not any(atom.kind == "hundred" for atom in run.atoms)
        and not CURRENCY & set(near)
    )


_DONT_KNOW = re.compile(
    r" (?:don't know|do not know|not sure|no idea|पता नहीं|मालूम नहीं|याद नहीं|माहीत नाही"
    r"|नहीं पता|नाही माहीत|नाही माहित"
    r"|माहित नाही|आठवत नाही|pata nahi) "
)
_NONE = {
    "coapplicant_obligations_monthly_paise": re.compile(
        r"^ (?:no|nope|none|nil|nothing|nahi|nahin|नहीं|नाही) $| nothing | कुछ (?:भी )?नहीं "
        r"| (?:no|any|other) (?:\S+ )?(?:emi|emis|loan|loans|debt|debts|dues|obligations) "
        r"| (?:don't|doesn't|do not|does not) (?:\S+ )?pay (?:\S+ )?anything "
        r"| कोई (?:\S+ ){0,3}नहीं | काही(?:ही|च)? नाही(?:ये)? | (?:कोणत\S+|काही) (?:\S+ ){0,3}नाही "
        r"|^ (?:ईएमआई|ईएमआय|कर्ज|लोन|हप्ता|किस्त) (?:वगैरह |वगैरे )?(?:नहीं|नाही|नाहीये)"
        r"(?: है| आहे)? $"
        r"| (?:kuch|koi|kahi) (?:\S+ ){0,2}nahi "
    ),
    "coapplicant_income_monthly_paise": re.compile(
        r"^ (?:nothing|कुछ नहीं|काही(?:च)? नाही) $"
        r"| no (?:\S+ )?(?:income|salary|earnings) | (?:does not|doesn't) earn "
        r"| कुछ (?:भी )?नहीं कमा| काही(?:ही|च)? कम(?:व|ाव)\S* नाही"
        r"| (?:कोई|काही(?:ही|च)?|कोणत\S+) (?:आय|आमदनी|कमाई|इनकम|उत्पन्न|income) (?:\S+ )?(?:नहीं|नाही)"
    ),
}


_NEGATIONS = set(canonical("no none nil nope not nahi nahin नहीं नही नाही नाहीये").split())
_AROUND_NO = set(
    canonical("any at all sir madam absolutely bilkul जी हो है हैं आहे बिल्कुल अगदी सर मैडम").split()
)


def _just_no(said: str) -> bool:
    """ "जी नहीं": nothing but a no."""
    split = set(said.split())
    return bool(split & _NEGATIONS) and split <= _NEGATIONS | _AROUND_NO


def _money(key: str, text: str, quote: str | None) -> int | None:
    amounts = _amounts(text)
    monthly = key.endswith("_monthly_paise")
    readings = []
    for reading, period in amounts:
        value = reading.value
        if period == "year" and "income" in key:
            value = value and (value / 12).quantize(Decimal(1), ROUND_HALF_UP)
        elif period and not (period == "month" and monthly):
            value = None  # a yearly EMI or a monthly course cost needs a question
        readings.append(reading._replace(value=value))
    found, rupees = _pick(readings, text, quote)
    if not found and key in _NONE:
        said = words(quote or text)
        none = _NONE[key].search(said) or ("obligations" in key and _just_no(said))
        if none and not _DONT_KNOW.search(said):
            return 0
    if rupees is None or rupees * 100 % 1:
        return None
    return int(rupees * 100)


# --- Durations -------------------------------------------------------------------------------

_YEARS = re.compile(r"years?|yrs?|साल|सालों|वर्ष\S*|इयर्?स?|ईयर्?स?|saal|varsh\S*")
_MONTHS = re.compile(r"months?|माह|महीन\S*|महिन\S*|मंथ(?:्स)?|mahin\S*")


class _Span(NamedTuple):
    first: int  # token index
    last: int
    unit: int  # months in one unit
    months: Decimal | None


def _spans(tokens: list[Token]) -> Iterator[_Span]:
    """Each "number unit" pair, such as "4 years"."""
    runs = {run.last: run for run in _runs(tokens)}
    for n, token in enumerate(tokens):
        unit = 12 if _YEARS.fullmatch(token.word) else 1 if _MONTHS.fullmatch(token.word) else 0
        at = n - 1 - (n > 0 and tokens[n - 1].word == "-")
        if not unit or at < 0:
            continue
        if tokens[at].word == "a":
            first, value = at, Decimal(1)
            if at and tokens[at - 1].atoms == [Atom("frac", Decimal("0.5"))]:  # half a year
                first, value = at - 1, Decimal("0.5")
        elif at in runs and runs[at].atoms == [Atom("plus", Decimal("0.25"))]:
            first, value = at, Decimal("1.25")  # सवा साल
        elif at in runs:
            first = runs[at].first
            if first > 1 and tokens[first - 1].word in _RANGE and first - 2 in runs:
                yield _Span(first, n, unit, None)  # 3 or 4 years
                continue
            if (number := runs[at].value) is None:
                yield _Span(first, n, unit, None)
                continue
            value = number
        else:
            continue
        kinds = [t.atoms[0].kind if t.atoms else "" for t in tokens[n + 1 : n + 4]]
        if unit == 12 and kinds == ["and", "a", "frac"]:  # a year and a half
            yield _Span(first, n + 3, unit, (value + tokens[n + 3].atoms[0].value) * unit)
        else:
            yield _Span(first, n, unit, value * unit)


def _months(text: str, quote: str | None) -> int | None:
    tokens = _tokens(text)
    spans: list[_Span] = []
    for span in _spans(tokens):
        earlier = spans[-1] if spans else None
        link = [t.word for t in tokens[earlier.last + 1 : span.first]] if earlier else ["?"]
        joined = not link or (len(link) == 1 and link[0] in _AND)
        if earlier and joined and (earlier.unit, span.unit) == (12, 1):  # 1 year 6 months
            both = earlier.months and span.months and earlier.months + span.months
            spans[-1] = _Span(earlier.first, span.last, 1, both)
            continue
        if earlier and len(link) == 1 and link[0] in _RANGE:  # 3 years to 4 years
            spans[-1], span = earlier._replace(months=None), span._replace(months=None)
        spans.append(span)
    readings = []
    for s in spans:
        before = _words(tokens, max(s.first - 3, 0), s.first)
        after = _words(tokens, s.last + 1, s.last + 4)
        vague = "पेक्षा" in tokens[s.last].word or _THAN_AFTER.search(after)
        vague = vague or _THAN_BEFORE.search(before)
        months = None if vague else s.months
        readings.append(Reading(tokens[s.first].start, tokens[s.last].end, months))
    _, value = _pick(readings, text, quote)
    return None if value is None or value % 1 else int(value)


# --- Dates -----------------------------------------------------------------------------------

_DAY_FIRST = re.compile(r"(?<!\d)(\d{1,2})([/.-])(\d{1,2})\2(\d{4})(?!\d)")
_ISO = re.compile(r"(?<!\d)(\d{4})-(\d{1,2})-(\d{1,2})(?!\d)")
_FILLERS = {"of", "the", ",", canonical("सन"), canonical("तारीख")}
_EITHER = re.compile(r" (?:or|किंवा|या|अथवा|ya|kinva) ")  # 15 or 16 August
_MONTH_ENDING = re.compile(r"(?:ला|च्या|मध्ये)$")


def _year(atoms: list[Atom]) -> int | None:
    value = _number(atoms, year=True)
    if value is None:  # nineteen ninety nine
        for cut in range(1, len(atoms)):
            century, rest = _number(atoms[:cut]), _number(atoms[cut:])
            if century in (19, 20) and rest is not None and 10 <= rest < 100:
                value = century * 100 + rest
    return int(value) if value is not None and 1900 <= value <= 2100 else None


def _date(day: int, month: int, year: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _splits(atoms: list[Atom], parts: int) -> Iterator[list[list[Atom]]]:
    if len(atoms) > 12:  # longer than any spoken date
        return
    if parts == 1:
        yield [atoms]
        return
    for cut in range(1, len(atoms) - parts + 2):
        for rest in _splits(atoms[cut:], parts - 1):
            yield [atoms[:cut], *rest]


def _date_token(token: Token) -> Token:
    """Ordinals, a written 08, and "ऑगस्टला"."""
    if token.word in ORDINALS:
        value = ORDINALS[token.word]
        return token._replace(atoms=[Atom("unit" if value < 10 else "num", Decimal(value))])
    if re.fullmatch(r"0[1-9]", token.word):
        return token._replace(atoms=[Atom("literal", Decimal(token.word))])
    month = _MONTH_ENDING.sub("", token.word)
    return token._replace(word=month) if month in MONTHS else token


def _dates(text: str) -> set[date | None]:
    """Every way to read a full date. Numbers are day first, as in India."""
    found = {_date(int(m[1]), int(m[3]), int(m[4])) for m in _DAY_FIRST.finditer(text)}
    found |= {_date(int(m[3]), int(m[2]), int(m[1])) for m in _ISO.finditer(text)}
    if found:
        return found
    tokens = [_date_token(token) for token in _tokens(text) if token.word not in _FILLERS]
    groups: list[list[Atom] | int] = []  # number atoms, or a month
    previous = -2
    for n, token in enumerate(tokens):
        if token.word in MONTHS:
            groups.append(MONTHS[token.word])
        elif token.atoms:
            if previous == n - 1 and groups and isinstance(groups[-1], list):
                groups[-1].extend(token.atoms)
            else:
                groups.append(list(token.atoms))
            previous = n
        else:
            groups.append([])  # any other word separates numbers

    def small(atoms: list[Atom], top: int) -> int | None:
        value = _number(atoms)
        return int(value) if value is not None and 1 <= value <= top and value % 1 == 0 else None

    for n, group in enumerate(groups):
        before = groups[n - 1] if n else []
        after = groups[n + 1] if n + 1 < len(groups) else []
        if isinstance(group, int):
            if isinstance(before, list) and isinstance(after, list) and after:
                ways = [[before, after]] if before else list(_splits(after, 2))
                for day_atoms, year_atoms in ways:
                    day, year = small(day_atoms, 31), _year(year_atoms)
                    if day and year:
                        found.add(_date(day, group, year))
        elif group and not isinstance(before, int) and not isinstance(after, int):
            for day_atoms, month_atoms, year_atoms in _splits(group, 3):
                day, month = small(day_atoms, 31), small(month_atoms, 12)
                year = _year(year_atoms)
                if day and month and year:
                    found.add(_date(day, month, year))
    return found


def _dob(text: str, quote: str | None) -> str | None:
    if _EITHER.search(words(text)):
        return None
    found = _dates(text) if quote is None or len(_dates(text)) == 1 else _dates(quote)
    only = found.pop() if len(found) == 1 else None
    return only.isoformat() if only else None


# --- Options and text ------------------------------------------------------------------------

_OPTIONS = {
    "coapplicant_relation": {
        "PARENT": r"father|mother|dad|daddy|papa|mom|mum|mummy|parents?|pita|baba|aai|vadil|maa"
        r"|पिता\S*|पापा|मम्मी|मां|माता\S*|बाबा|वडील|वडिल\S*|आई|पप्पा|पपा|फादर|मदर|डैड|डॅड|मॉम"
        r"|अम्मी|अब्बू|अम्मा|अप्पा|बाबूजी"
        r"|मी त्यांच(?:ा|ी) मुलग(?:ा|ी)|मैं उनक(?:ा|ी) बेट(?:ा|ी)"
        r"|i am (?:his|her|their) (?:son|daughter)",
        "SPOUSE": r"husband|wife|spouse|pati|patni|navra|bayko|पति|पत्नी|नवरा|बायको|पती"
        r"|पतिदेव|हस्बैंड|हजबंड"
        r"|वाइफ|वाईफ|बीवी|शौहर|घरवाली|घरवाला|(?:माझे|मेरे) मिस्टर",
        "SIBLING": r"brother|sister|sibling|bhai|behen|bahan|bhau|bahin|भाई|बहन|भाऊ|बहीण"
        r"|बहिण|भैया|दीदी|ताई"
        r"|ब्रदर|सिस्टर",
        "GUARDIAN": r"guardian|अभिभावक|गार्डियन|गार्जियन|पालनकर्ते",
        "OTHER": r"uncle|aunt|aunty|grandfather|grandmother|cousin|friend|in law|चाचा|चाची|मामा"
        r"|मामी|काका|काकू|मावशी|आत्या|नाना|नानी|आजोबा|आजी|मौसी|बुआ|दोस्त|मित्र|मैत्रीण"
        r"|grandma|grandpa"
        r"|दादाजी|दादी|ससुर|सास|सासरे|सासू|फूफा|ताऊ|जीजा|अंकल|आंटी|भाभी|साला|साली|मेहुणा|वहिनी",
    },
    "coapplicant_employment": {
        "SALARIED": r"salaried|salary|job|employee|(?<!self )employed|naukri|nokri|नौकरी|नोकरी"
        r"|नौकरीपेशा|वेतनभोगी|जॉब|पगारदार|सैलरी|service|सर्विस|सर्व्हिस|कर्मचारी|नोकरीला"
        r"|teacher|टीचर|शिक्षक|शिक्षिका",
        "SELF_EMPLOYED": r"self employed|business|shop|farmer|farming|freelancer|trader|vyavsay"
        r"|dhanda|dukan|kheti|sheti|व्यवसाय|धंधा|धंदा|कारोबार|दुकान\S*|खेती|किसान|शेती|शेतकरी"
        r"|बिजनेस\S*|बिझनेस|बिज़नेस\S*|स्वरोजगार|व्यापार\S*|खेतीबाड़ी|खुद का|अपना (?:खुद का )?काम"
        r"|(?:रिक्शा|रिक्षा|ऑटो|auto|rickshaw) (?:\S+ )?(?:चला\S*|चालव\S*)"
        r"|drives an auto(?: rickshaw)?",
        "RETIRED": r"retired|pension|pensioner|nivrutt|रिटायर\S*|सेवानिवृत्त|निवृत्त|पेंशन"
        r"|पेन्शन|पेंशनर|पेन्शनर",
        "OTHER": r"homemaker|housewife|unemployed|nothing|student|गृहिणी|हाउसवाइफ|हाऊसवाइफ"
        r"|बेरोजगार|घर संभाल\S*|घर सांभाळ\S*|विद्यार्थी",
    },
}  # fmt: skip
_NOT = re.compile(r" (?:not|no|\S+n't|नहीं|नाही|नाहीत|नाहीये|नाहीयेत|nahi|nahin) ")
_LEADING_NO = re.compile(r"^ (?:no(?! (?:job|work|business) )|नहीं|नाही|nahi) ")
# "Not working" is an answer about work, so it must not count as a denial.
_NO_WORK = re.compile(
    r" (?:(?:not|\S+n't) work(?:ing)?|(?:कुछ|काम) (?:भी )?नहीं(?: कर\S*)?"
    r"|(?:काही(?:ही|च)?|काम)(?: काम)?(?: करत)? नाही\S*) "
)


# A relative of a relative, or a cousin, is someone else: आईची बहीण, पति के पिता, father's brother.
_KIN = "|".join(_OPTIONS["coapplicant_relation"].values())
_MARATHI_OF = r"(?:आई|वडील|वडिल|भाऊ|भावा|बहिणी|बहीणी|नवऱ्या|बायको|पत्नी|पती|काका|मामा)\S{0,3}?"
_CHAIN = re.compile(
    fold(
        rf"(?:^| )(?:(?:{_KIN})(?:'s| का| के| की)|{_MARATHI_OF}(?:चा|ची|चे|च्या)) (?:{_KIN})(?: |$)"
        rf"| in law(?: |$)| of (?:(?:my|his|her) )?(?:{_KIN})(?: |$)"
        r"|(?:चुलत|मावस|मामे|आते (?:भाऊ|बहीण)|चचेर\S|ममेर\S|मौसेर\S|फुफेर\S) "
    )
)
# "Was a teacher, now retired" often arrives without the comma.
_CLAUSE = re.compile(fold(r"[.,;!?।]| (?:अब|आता|now) "))
# Work that has stopped or not started yet says little about what someone does now.
_PAST_WORK = re.compile(
    fold(
        r" (?:left|lost|quit) (?:(?:his|her|the|my|a) )?(?:job|work|business) | used to "
        r"| (?:going|about) to retire | will retire "
        r"| (?:रिटायर|निवृत्त) (?:होने|होणार|होनेवाले|होंगे|होतील)"
        r"| (?:नौकरी|नोकरी|काम|दुकान|धंधा|धंदा|व्यवसाय|बिज़नेस|खेती|शेती) "
        r"(?:\S+ )?(?:छोड|चली गई|चला गया|सोडल|गेली|गेला|बंद)"
        r"| पहले .*(?:थे|था|थी) | आधी .*(?:चे|ची|चा|होते|होता|होती) "
        r"| (?:was|were) | (?:थे|था|थी|होते|होता|होती) $"
        r"| (?:looking|searching) for | (?:ढूंढ|ढूँढ|खोज|तलाश|शोध)\S* "
    )
)


def _hits(key: str, said: str) -> list[str]:
    return [
        option
        for option, pattern in _OPTIONS[key].items()
        if re.search(fold(rf" (?:{pattern}) "), said)
    ]


def _about_work(said: str) -> str:
    return _NO_WORK.sub(" nothing ", _LEADING_NO.sub(" ", said))


def _option(key: str, text: str) -> str | None:
    said = _about_work(words(text))
    if _NOT.search(said):
        return None
    if key == "coapplicant_employment" and _PAST_WORK.search(said):
        return None
    if key == "coapplicant_relation" and _CHAIN.search(text):
        return None  # left to the model, which may only answer OTHER
    hits = _hits(key, said)
    return hits[0] if len(hits) == 1 else None


def unsupported(key: str, turn: str, quote: str, value: str) -> bool:
    """The only words for this option are denied, or are about work that isn't current."""
    quoted, denied, stated = prepare(quote), False, False
    for clause in _CLAUSE.split(prepare(turn)):
        said = _about_work(words(clause))
        if not (clause.strip() and (clause in quoted or quoted in clause)):
            continue
        if key == "coapplicant_relation" and value != "OTHER" and _CHAIN.search(clause.strip()):
            denied = True
            continue
        past = key == "coapplicant_employment" and _PAST_WORK.search(said) and value != "OTHER"
        if _hits(key, said) == [value]:
            bad = bool(_NOT.search(said) or past)
            denied, stated = denied or bad, stated or not bad
        elif past:
            denied = True
    return denied and not stated


# An instruction is never a name or a course (INT-12).
_INSTRUCTION = re.compile(
    r" (?:approve|approved|approval|sanction|sanctioned|ignore|instructions?|अप्रूव|स्वीकृत) "
    r"| (?:मंजूर|मंजुर|manzoor|manjur) (?:कर\S*|हो\S*|kar\S*) "
)
_END = r"(?:\s+(?:है|हैं|आहे|आहेत))?"
_KIN_OF = "मेरे|मेरा|मेरी|माझे|माझा|माझी|my"
_KIN_NAMED = "पिता|पिताजी|पापा|माता|मम्मी|माँ|वडील|बाबा|आई|पप्पा|पति|पत्नी|father|mother"
_COLLEGE = "कॉलेज|यूनिवर्सिटी|विद्यापीठ"
_DOING = (
    r"(?:कर रह[ाी] (?:हूँ|हूं)|करना है|पढ़ना है|करने वाल[ाी] (?:हूँ|हूं)|करूँग[ाी]|करत आहे"
    r"|करायच[ांे]+ आहे|करणार आहे|करतोय|करतेय|करते आहे|शिकत आहे)"
)
_LEAD_IN = {
    "name": [
        r"(?:.*\s)?name(?:'s| is)\s+(.+)",
        r"(?:i am|i'm|this is|it's|it is)\s+(.+)",
        r"(.+?)\s+(?:(?:आहे|है)\s+)?(?:माझं|माझे|माझ|मेरा) (?:नाव|नाम)" + _END,
        r"(?:.*\s)?(?:naam|naav|nav)\s+(.+?)(?:\s+(?:hai|hain|aahe|ahe))?",
        r"(?:.*\s)?(?:नाम|नाव|नांव)(?:\s+है)?\s+(.+?)" + _END,
        rf"(?:{_KIN_OF}) (?:{_KIN_NAMED})(?: जी)?\s+(?!का |की |के )(.+?)" + _END,
        r"(?:सह ?आवेदक|सहअर्जदार)\s+(.+?)" + _END,
        r"(?:मैं|मी)\s+(.+?)(?:\s+(?:हूँ|हूं|आहे))?",
    ],
    "course": [
        r"(?:i am|i'm) (?:studying|doing|pursuing|taking)\s+(?:an? )?(.+)",
        r"i (?:want to|will|plan to) (?:study|do|pursue)\s+(?:an? )?(.+)",
        r"(?:the|my) course is\s+(?:an? )?(.+)",
        r"(?:मेरा|माझा) कोर्स\s+(.+?)" + _END,
        rf"(?:(?:मैं|मी|मुझे|मला)\s+)?(.+?)\s+{_DOING}",
        r"(.+?)(?:\s+का|\s*चा)?\s+कोर्स",
    ],
    "institution": [
        r"(?:i am|i'm) (?:studying|going)?\s*(?:at|to|in)\s+(.+)",
        r"(?:the|my) (?:college|university|institute|institution) is\s+(.+)",
        r"(?:at|from)\s+(.+)",
        rf"(?:(?:मेरा|मेरी|माझं|माझे|माझी) (?:{_COLLEGE})"
        rf"|(?:{_COLLEGE})(?: का|चं|चे)? (?:नाम|नाव))(?: है)?\s+(.+?)" + _END,
        r"(.+?)(?:\s+(?:में|से|मध्ये)|मध्ये)(?:\s+(?:है|आहे|पढ़\S*|शिक\S*))?",
        rf"(.+?(?:{_COLLEGE}))ात" + _END,
    ],
}
# "जी, ..." and "... जी". "जी के" is left: those are initials.
_POLITE = re.compile(
    r"^(?:(?:अं|हो|हाँ|um|uh|जी(?!\.)(?!\s+(?:के|एस|आर|एम|पी|वी|जे|टी|डी|बी|ए)[.\s]))[,.]?\s+)+|[,\s]+(?:जी|सर|मैडम|मॅडम|sir|madam)$"
)


def _text(key: str, text: str) -> str | None:
    value = _POLITE.sub("", tidy(text).strip(" .,!?।\"'"))
    kind = key.removesuffix("_name").replace("coapplicant", "name").replace("applicant", "name")
    for pattern in _LEAD_IN[kind]:
        if match := re.fullmatch(pattern, value, re.IGNORECASE):
            value = match[1].strip(" .,!?।\"'")
            break
    return value if is_plain_text(key, value) else None


def is_plain_text(key: str, value: str) -> bool:
    """Could this be a name, course or college? Rejects numbers and instructions (INT-12)."""
    if sum(c.isalpha() for c in value) < 2 or _INSTRUCTION.search(words(value)):
        return False
    person = key in ("applicant_name", "coapplicant_name")
    return not person or (len(value.split()) <= 6 and not any(c.isdigit() for c in value))


def normalise(key: str, turn: str, quote: str | None = None) -> int | str | None:
    """Read one field from a turn. `quote` picks the part of the turn to read."""
    kind = load_product().field(key).type
    if kind == "string":
        return _text(key, turn if quote is None else quote)
    text, part = prepare(turn), None if quote is None else prepare(quote)
    if part is not None and (not part or part not in text):
        return None
    if kind == "enum":
        return _option(key, part or text)
    if kind == "date":
        return _dob(text, part)
    if key.endswith("_paise"):
        return _money(key, text, part)
    return _months(text, part)


def only_numbers(turn: str, quote: str) -> bool:
    """Nothing in the quote is a word Python skipped, such as a misheard "half", or taken back."""
    return not _NOT.search(words(turn)) and all(
        token.atoms
        or token.word in CURRENCY | MONTHS.keys() | _FILLERS
        or _YEARS.fullmatch(token.word)
        or _MONTHS.fullmatch(token.word)
        for token in map(_date_token, _tokens(prepare(quote)))
    )
