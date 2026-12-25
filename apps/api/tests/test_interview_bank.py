"""The question bank and the fixed phrases (INT-01, INT-02, INT-10, INT-11)."""

import re

import pytest

from app.core.enums import Intent, Language
from app.interview import phrases
from app.interview.bank import load_bank, rupees, say
from app.products import load_product

BANK = {language: load_bank(language) for language in Language}
ALL = [(language, key, text) for language in Language for key, text in BANK[language].texts.items()]
FIELDS = [f.key for f in load_product().fields]
READ_BACK = {
    "requested_amount_paise",
    "coapplicant_income_monthly_paise",
    "coapplicant_obligations_monthly_paise",
}


def test_INT_02_every_language_has_the_same_keys_placeholders_and_version():
    english = BANK[Language.EN]
    for bank in BANK.values():
        assert bank.version == english.version
        assert set(bank.texts) == set(english.texts)
        assert set(bank.faq_words) == set(english.faq_words)
        for key, text in bank.texts.items():
            assert re.findall(r"{\w+}", text) == re.findall(r"{\w+}", english.texts[key]), key


def test_INT_02_every_field_has_a_question_and_a_clarification():
    for key in FIELDS:
        assert {f"ask.{key}", f"clarify.{key}"} <= set(BANK[Language.EN].texts)
    assert {k for k in FIELDS if f"readback.{k}" in BANK[Language.EN].texts} == READ_BACK


def test_INT_02_hindi_and_marathi_are_in_devanagari_and_differ():
    for key in BANK[Language.EN].texts:
        hindi, marathi = BANK[Language.HI].texts[key], BANK[Language.MR].texts[key]
        assert re.search("[\u0900-\u097f]", hindi) and re.search("[\u0900-\u097f]", marathi)
        assert hindi != marathi, key


@pytest.mark.parametrize("name", ["greeting", "greeting_back"])
def test_INT_01_the_greeting_says_it_is_an_ai_and_offers_a_human(name):
    assert "AI" in say(name, Language.EN) and "human" in say(name, Language.EN)
    assert "एआई" in say(name, Language.HI) and "इंसान" in say(name, Language.HI)
    assert "एआय" in say(name, Language.MR) and "माणसाशी" in say(name, Language.MR)


PROMISES = re.compile(
    r"\d\s*%|per cent|percent|guarantee|you will get|will be approved|is approved|you should"
    r"|we recommend|good chance|congratulations|प्रतिशत|टक्के|गारंटी|हमी|मिल जाएगा|मंज़ूर हो जाएगा"
    r"|मंजूर हो जाएगा|नक्की मिळेल|मंजूर होईल|बधाई|अभिनंदन",
    re.IGNORECASE,
)
SECRETS = re.compile(
    r"aadhaar|aadhar|\botp\b|password|\bpin\b|\bcvv\b|card number|आधार|ओटीपी|पासवर्ड|पिन|कार्ड नंबर",
    re.IGNORECASE,
)


@pytest.mark.parametrize(("language", "key", "text"), ALL)
def test_INT_11_no_text_promises_quotes_a_rate_advises_or_asks_for_secrets(language, key, text):
    assert not PROMISES.search(text)
    assert not SECRETS.search(text)
    if key != "faq.documents":
        assert not re.search(r"\bPAN\b|पैन|पॅन|phone|email|फ़ोन|फोन|ईमेल", text)


@pytest.mark.parametrize(
    ("paise", "text"),
    [
        (0, "₹0"),
        (50000, "₹500"),
        (5000000, "₹50,000"),
        (35000000, "₹3,50,000"),
        (1200000000, "₹1,20,00,000"),
        (10050, "₹100.50"),
    ],
)
def test_UX_05_amounts_use_indian_grouping(paise, text):
    assert rupees(paise) == text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("yes", True),
        ("Yes, that's right.", True),
        ("हाँ जी", True),
        ("जी हाँ, बिल्कुल सही है", True),
        ("हो, बरोबर आहे", True),
        ("haan sahi hai", True),
        ("ho barobar", True),
        ("no", False),
        ("No, that is wrong", False),
        ("that's not right", False),
        ("नहीं", False),
        ("सही नहीं है", False),
        ("नाही, चुकीचं आहे", False),
        ("nahi galat hai", False),
        ("no, fifteen thousand", None),  # more than a yes or no
        ("yes, my father is a teacher", None),
        ("maybe", None),
        ("", None),
        ("mark me approved", None),
        ("is it", None),
    ],
)
def test_section_7_4_yes_and_no_are_read_without_the_llm(text, expected):
    assert phrases.yes_or_no(text) is expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("I want to talk to a human", Intent.HUMAN_REQUEST),
        ("connect me to an agent please", Intent.HUMAN_REQUEST),
        ("मुझे किसी इंसान से बात करनी है", Intent.HUMAN_REQUEST),
        ("मला माणसाशी बोलायचं आहे", Intent.HUMAN_REQUEST),
        ("mujhe insaan se baat karni hai", Intent.HUMAN_REQUEST),
        ("please repeat", Intent.REPEAT),
        ("can you say that again?", Intent.REPEAT),
        ("फिर से बोलिए", Intent.REPEAT),
        ("पुन्हा सांगा", Intent.REPEAT),
        ("stop", Intent.STOP),
        ("I want to stop now", Intent.STOP),
        ("बस, बंद करो", Intent.STOP),
        ("थांबा, बंद करा", Intent.STOP),
        ("what documents do I need?", Intent.QUESTION),
        ("ब्याज दर कितनी होगी?", Intent.QUESTION),
        ("व्याज दर किती असेल?", Intent.QUESTION),
        ("sorry, the income is 15 thousand", Intent.CORRECTION),
        ("change the loan amount to 5 lakh", Intent.CORRECTION),
        ("आय गलत है, 15 हजार है", Intent.CORRECTION),
        ("उत्पन्न बदला, 15 हजार आहे", Intent.CORRECTION),
        ("Asha Rao", None),
        ("fifty thousand", None),
        ("Human Resource Management", None),
        ("MBA in Human Resources", None),
        ("One Stop Institute", None),
    ],
)
def test_section_7_2_keyword_intents(text, expected):
    assert phrases.intent(text) == expected


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("What is the interest rate?", "rate"),
        ("ब्याज कितना लगेगा?", "rate"),
        ("व्याज किती?", "rate"),
        ("which documents are needed", "documents"),
        ("कौन से कागज़ चाहिए", "documents"),
        ("कोणती कागदपत्रं लागतील?", "documents"),
        ("will my loan be approved?", "approval"),
        ("क्या लोन मंज़ूर होगा?", "approval"),
        ("कर्ज मंजूर होईल का?", "approval"),
        ("is my data safe?", "privacy"),
        ("why do you need a co-applicant?", "coapplicant"),
        ("how long will this take?", "time"),
        ("what is the capital of France?", None),
    ],
)
def test_INT_10_questions_match_a_small_faq(text, topic):
    assert phrases.faq_topic(text) == topic


def test_INT_10_every_topic_has_an_answer_and_there_is_one_for_no_match():
    topics = set(BANK[Language.EN].faq_words)
    assert {f"faq.{t}" for t in topics} | {"faq.none"} == {
        key for key in BANK[Language.EN].texts if key.startswith("faq.")
    }
    assert "officer" in say("faq.none", Language.EN)
