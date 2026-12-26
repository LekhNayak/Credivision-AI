"""Answers from real spoken interviews that were misread at first."""

import pytest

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
