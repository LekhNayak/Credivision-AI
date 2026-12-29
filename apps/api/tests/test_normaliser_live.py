"""Answers from real spoken interviews that were misread at first."""

import pytest

from app.core.interfaces import ExtractionCandidate
from app.interview.judge import judge
from app.interview.normalise import normalise


@pytest.mark.parametrize(
    "said",
    [
        "Nothing",
        "He does nothing",
        "She is a housewife",
        "He is not working",
        "She doesn't work",
        "कुछ नहीं",
        "वो कुछ नहीं करते",
        "काम नहीं करती हैं",
        "काही नाही",
        "ते काही करत नाहीत",
        "ती काम करत नाही",
    ],
)
def test_section_7_1_a_coapplicant_without_work_is_other(said):
    assert normalise("coapplicant_employment", said) == "OTHER"


@pytest.mark.parametrize(
    "said",
    [
        "नौकरी नहीं करते",
        "कुछ नहीं, नौकरी करते हैं",
        "He is not working, he is retired",
        "He is not salaried",
    ],
)
def test_section_7_1_an_unclear_answer_about_work_is_asked_again(said):
    assert normalise("coapplicant_employment", said) is None


def verdict(key: str, said: str, value: str) -> str:
    return judge(
        said,
        ExtractionCandidate(
            field_key=key,
            raw_value=said,
            normalized_value=value,
            evidence_quote=said,
            confidence=0.98,
        ),
    ).verdict


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("बीटेक", "B.Tech"),
        ("बीटेक", "BTech"),
        ("बी टेक", "B.Tech"),
        ("btech", "B.Tech"),
        ("एमटेक", "M.Tech"),
        ("बीई", "B.E."),
        ("बीएससी", "B.Sc"),
        ("एमएससी", "M.Sc"),
        ("बीकॉम", "B.Com"),
        ("बीसीए", "BCA"),
        ("बीबीए", "BBA"),
        ("एमबीए", "MBA"),
        ("पीजीडीएम", "PGDM"),
        ("पीएचडी", "PhD"),
        ("मैकेनिकल इंजीनियरिंग", "Mechanical Engineering"),
        ("सिव्हिल इंजिनिअरिंग", "Civil Engineering"),
        ("कंप्यूटर साइंस इंजीनियर", "Computer Science Engineer"),
        ("डेटा सायन्स", "Data Science"),
        ("आर्किटेक्चर", "Architecture"),
        ("बिजनेस एडमिनिस्ट्रेशन", "Business Administration"),
        ("डेमो इंस्टीट्यूट ऑफ टेक्नोलॉजी", "Demo Institute of Technology"),
        ("डेमो कॉलेज ऑफ इंजीनियरिंग", "Demo College of Engineering"),
        ("डेमो युनिव्हर्सिटी", "Demo University"),
    ],
)
def test_INT_04_english_course_and_college_words_match_in_devanagari(said, value):
    key = "institution_name" if "डेमो" in said else "course_name"
    assert verdict(key, said, value) == "OK"


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("बीबीए", "BCA"),
        ("बीटेक", "BCA"),
        ("बीए", "BBA"),
        ("एमसीए", "MBA"),
        ("एमटेक", "B.Tech"),
        ("एमएससी", "B.Sc"),
        ("बीकॉम", "B.Sc"),
        ("बीटेक", "B.Tech Civil"),
        ("मैकेनिकल इंजीनियरिंग", "Chemical Engineering"),
    ],
)
def test_INT_04_a_different_course_is_still_refused(said, value):
    assert verdict("course_name", said, value) == "UNCLEAR"


@pytest.mark.parametrize(
    ("said", "value", "expected"),
    [
        ("किरण मोहन राव", "Kiran Mohan Rao", "OK"),
        ("किरण मोहन राव", "Mohan Rao", "UNCLEAR"),
        ("Kiran Mohan Rao", "Kiran Rao", "UNCLEAR"),
        ("मेरा नाम किरण राव है", "Kiran Rao", "OK"),
        ("श्री किरण राव", "Kiran Rao", "OK"),
        ("किरण राव जी", "Kiran Rao", "OK"),
        ("केतन राव", "Chetan Rao", "UNCLEAR"),
        ("जीत राव", "Geeta Rao", "UNCLEAR"),
    ],
)
def test_INT_04_a_saved_name_has_every_part_that_was_said(said, value, expected):
    assert verdict("applicant_name", said, value) == expected
    assert verdict("coapplicant_name", said, value) == expected


def judged(key: str, said: str, value: str | int, quote: str | None = None, confidence=0.95):
    quote = quote or said
    return judge(
        said,
        ExtractionCandidate(
            field_key=key,
            raw_value=quote,
            normalized_value=value,
            evidence_quote=quote,
            confidence=confidence,
        ),
    )


INCOME = "coapplicant_income_monthly_paise"
LOAN = "requested_amount_paise"
DOB = "applicant_dob"


@pytest.mark.parametrize(
    ("key", "said", "quote", "llm", "right"),
    [
        (INCOME, "पगार पासष्ट हजार आहे आणि नऊ हजारांचा EMI जातो", "पासष्ट हजार", 6_000_000, 6_500_000),
        (INCOME, "वर्षाला चार लाख ऐंशी हजार", "चार लाख ऐंशी हजार", 4_500_000, 4_000_000),
        (DOB, "एकोणीस नोव्हेंबर एकोणीसशे अठ्ठ्याण्णव", None, "1996-11-19", "1998-11-19"),
        (DOB, "पंधरा ऑगस्टला दोन हजार तीन", None, "2004-08-15", "2003-08-15"),
        (DOB, "05/06/2003", None, "2003-05-06", "2003-06-05"),  # day first, as in India
        (LOAN, "₹ 3,50,000", None, 30_000_000, 35_000_000),
        ("tenure_months", "पाच वर्षं", None, 48, 60),
    ],
)
def test_INT_05_a_number_python_reads_clearly_beats_the_llm(key, said, quote, llm, right):
    assert judged(key, said, llm, quote) == ("OK", right)


@pytest.mark.parametrize(
    ("key", "said", "quote", "llm"),
    [
        (LOAN, "सारे तीन लाख", None, 35_000_000),  # साढ़े misheard: Python skips the word
        (LOAN, "two lakh fiftee", None, 25_000_000),
        (DOB, "पाच मे दोन हजार च्यार", None, "2004-05-05"),
        (DOB, "14 May 2004 no 2005", None, "2005-05-14"),
        (DOB, "14 May 2004 no 2005", "14 May 2004", "2005-05-14"),
        (INCOME, "4 lakh 80 thousand", None, 4_000_000),  # yearly, from the turn before
        (INCOME, "4 lakh 80 thousand", None, 4_500_000),
        ("tenure_months", "पाच वर्ष नको चार", None, 48),
        ("coapplicant_obligations_monthly_paise", "nothing much, fifteenhundred", None, 150_000),
        ("coapplicant_relation", "वडील", None, "SPOUSE"),
    ],
)
def test_INT_05_a_reading_that_may_be_wrong_is_asked_again(key, said, quote, llm):
    assert judged(key, said, llm, quote).verdict == "UNCLEAR"


def test_INT_06_a_clear_number_still_needs_a_confident_llm():
    assert judged(LOAN, "₹ 3,50,000", 30_000_000, confidence=0.7).verdict == "UNCLEAR"
