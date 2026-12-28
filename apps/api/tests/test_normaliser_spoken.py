"""Answers as speech-to-text may write them, and look-alikes that must still be refused."""

import pytest

from app.core.enums import Intent
from app.core.interfaces import ExtractionCandidate
from app.interview import phrases
from app.interview.judge import judge
from app.interview.normalise import normalise

LOAN = "requested_amount_paise"
COST = "course_cost_paise"
INCOME = "coapplicant_income_monthly_paise"
EMI = "coapplicant_obligations_monthly_paise"
DOB = "applicant_dob"
MONTHS = "course_duration_months"
RELATION = "coapplicant_relation"
WORK = "coapplicant_employment"


def verdict(key: str, said: str, value: str | int) -> str:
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
    ("key", "said", "expected"),
    [
        (LOAN, "टेन लैक", 100_000_000),
        (LOAN, "फाइव्ह लाख", 50_000_000),
        (LOAN, "पाच लक्ष", 50_000_000),
        (EMI, "जी नहीं", 0),
        (EMI, "नहीं है", 0),
        (EMI, "नहीं नहीं", 0),
        (EMI, "बिल्कुल नहीं", 0),
        (EMI, "नाही हो", 0),
        (EMI, "ईएमआय नाही", 0),
        (EMI, "कर्ज नाही", 0),
        (EMI, "हप्ता नाही", 0),
        (EMI, "झिरो", 0),
        (EMI, "काही नाहीये", 0),
        (EMI, "not any", 0),
        (EMI, "we don't pay anything", 0),
        (INCOME, "nothing", 0),
        (INCOME, "कुछ नहीं कमाते", 0),
        (INCOME, "काही कमवत नाहीत", 0),
        (INCOME, "काहीच उत्पन्न नाही", 0),
        (DOB, "पन्द्रह अगस्त सन दो हज़ार तीन", "2003-08-15"),
        (DOB, "15 तारीख अगस्त 2003", "2003-08-15"),
        (DOB, "पंधरा ऑगस्टला दोन हजार तीन", "2003-08-15"),
        (DOB, "DOB 15 08 2003", "2003-08-15"),
        (MONTHS, "सवा साल", 15),
        (MONTHS, "सव्वा वर्ष", 15),
        (MONTHS, "फोर इयर्स", 48),
        (MONTHS, "टू इयर", 24),
        (MONTHS, "अठारह मंथ", 18),
        (MONTHS, "half a year", 6),
        (MONTHS, "अर्धं वर्ष", 6),
        (WORK, "no job", None),
    ],
)
def test_section_7_4_spoken_forms(key, said, expected):
    assert normalise(key, said) == expected


@pytest.mark.parametrize(
    ("key", "said"),
    [
        (EMI, "माहीत नाही"),
        (EMI, "पता नहीं"),
        (EMI, "नहीं पता"),
        (EMI, "हो"),
        (EMI, "गलत"),
        (EMI, "एक कर्ज आहे"),
        (INCOME, "नहीं"),
        (COST, "1.5 lakh a semester"),
        (COST, "हर सेमेस्टर एक लाख"),
        (COST, "per term 50000"),
        (LOAN, "कम से कम पांच लाख"),
        (LOAN, "किमान पाच लाख"),
        (MONTHS, "कमीत कमी चार वर्ष"),
        (DOB, "15 or 16 August 2003"),
        (DOB, "15 August 2003 or 2004"),
        (DOB, "पंद्रह या सोलह अगस्त 2003"),
        (DOB, "पंधरा किंवा सोळा ऑगस्ट 2003"),
        (DOB, "5 6 2003 or so"),
        (MONTHS, "more than 2 years"),
        (MONTHS, "चार साल से ज़्यादा"),
        (MONTHS, "चार वर्षांपेक्षा जास्त"),
    ],
)
def test_section_7_4_a_vague_answer_is_asked_again(key, said):
    assert normalise(key, said) is None


@pytest.mark.parametrize(
    ("key", "said", "value"),
    [
        (RELATION, "वडील नाहीत", "PARENT"),
        (RELATION, "पिता नहीं", "PARENT"),
        (RELATION, "not my father", "PARENT"),
        (RELATION, "आईची बहीण", "SIBLING"),
        (RELATION, "भावाची बायको", "SPOUSE"),
        (RELATION, "नवऱ्याचे वडील", "PARENT"),
        (RELATION, "मेरे पिता के भाई", "PARENT"),
        (RELATION, "my father's brother", "SIBLING"),
        (RELATION, "चुलत भाऊ", "SIBLING"),
        (WORK, "he left his job", "SALARIED"),
        (WORK, "used to have a business", "SELF_EMPLOYED"),
        (WORK, "नौकरी छोड़ दी", "SALARIED"),
        (WORK, "नौकरी चली गई", "SALARIED"),
        (WORK, "पहले खेती करते थे", "SELF_EMPLOYED"),
        (WORK, "रिटायर होने वाले हैं", "RETIRED"),
        (WORK, "नोकरी सोडली", "SALARIED"),
        (WORK, "आधी शेती करायचे", "SELF_EMPLOYED"),
        (WORK, "निवृत्त होणार आहेत", "RETIRED"),
        (WORK, "शेतकरी नाहीत", "SELF_EMPLOYED"),
        (WORK, "नौकरी नहीं है", "SALARIED"),
        (WORK, "my father was a teacher", "SALARIED"),
        (WORK, "पिताजी टीचर थे", "SALARIED"),
        (WORK, "वडील शिक्षक होते", "SALARIED"),
        (WORK, "looking for a job", "SALARIED"),
        (WORK, "नौकरी ढूंढ रहे हैं", "SALARIED"),
        (WORK, "नोकरी शोधत आहेत", "SALARIED"),
        (WORK, "लवकरच निवृत्त होतील", "RETIRED"),
        (WORK, "पहले टीचर थे अब रिटायर हैं", "SALARIED"),
        (RELATION, "friend of my father", "PARENT"),
    ],
)
def test_INT_04_an_option_the_words_do_not_support_is_not_saved(key, said, value):
    assert verdict(key, said, value) == "UNCLEAR"


@pytest.mark.parametrize(
    ("key", "said", "value"),
    [
        (RELATION, "आईची बहीण", "OTHER"),
        (RELATION, "मेरे पिता के भाई", "OTHER"),
        (RELATION, "mother in law", "OTHER"),
        (RELATION, "चुलत भाऊ", "OTHER"),
        (RELATION, "वडील नाहीत, आई आहे", "PARENT"),
        (RELATION, "पप्पा", "PARENT"),
        (RELATION, "मी त्यांचा मुलगा आहे", "PARENT"),
        (RELATION, "I am her daughter", "PARENT"),
        (RELATION, "माझे मिस्टर", "SPOUSE"),
        (WORK, "नौकरी नहीं है", "OTHER"),
        (WORK, "He is not working, he is retired", "RETIRED"),
        (WORK, "retired from government job", "RETIRED"),
        (WORK, "रिक्षा चालवतात", "SELF_EMPLOYED"),
        (WORK, "काहीच करत नाहीत", "OTHER"),
        (WORK, "पहले टीचर थे अब रिटायर हैं", "RETIRED"),
        (WORK, "पहले टीचर थे अब रिटायर हो गए हैं", "RETIRED"),
        (WORK, "आधी शिक्षक होते आता निवृत्त आहेत", "RETIRED"),
        (WORK, "he was a teacher now he is retired", "RETIRED"),
        (WORK, "पहले नौकरी करते थे अब दुकान है", "SELF_EMPLOYED"),
        (WORK, "retired teacher", "RETIRED"),
    ],
)
def test_section_7_1_a_clear_option_is_saved(key, said, value):
    assert verdict(key, said, value) == "OK"


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("Miss Asha Rao", "Asha Rao"),
        ("Late Ravi Rao", "Ravi Rao"),
        ("Ravi Rao sir", "Ravi Rao"),
        ("डॉ. आशा राव", "Asha Rao"),
        ("मिस्टर रवि राव", "Ravi Rao"),
        ("कुमारी आशा राव", "Asha Rao"),
        ("सौ. सुनीता राव", "Sunita Rao"),
        ("ज्ञानेश्वर पाटील", "Dnyaneshwar Patil"),
        ("ज्ञानेश्वर तिवारी", "Gyaneshwar Tiwari"),
        ("प्रज्ञा जोशी", "Pradnya Joshi"),
        ("ऋतुजा शिंदे", "Rutuja Shinde"),
        ("ऋषि कपूर", "Rishi Kapoor"),
        ("सुरेश सिंह", "Suresh Singh"),
        ("आशा रवी राव", "Asha Ravi Rao"),
        ("ए आर राव", "A R Rao"),
    ],
)
def test_INT_04_a_spoken_name_is_saved(said, value):
    assert verdict("applicant_name", said, value) == "OK"


@pytest.mark.parametrize(
    ("said", "value"),
    [
        ("आशा रवी राव", "Asha Rao"),
        ("अनिल", "Nil"),
        ("उषा राव", "Asha Rao"),
        ("ईशा राव", "Asha Rao"),
        ("मीना कुमारी", "Meena"),
        ("आशा राव", "Asha Rao Patil"),
    ],
)
def test_INT_04_a_different_or_shortened_name_is_refused(said, value):
    assert verdict("applicant_name", said, value) == "UNCLEAR"


@pytest.mark.parametrize(
    ("key", "said", "value"),
    [
        ("course_name", "साइबर सिक्योरिटी", "Cyber Security"),
        ("course_name", "फिजियोथेरेपी", "Physiotherapy"),
        ("course_name", "आयटीआय", "ITI"),
        ("institution_name", "नेशनल इंस्टीट्यूट ऑफ टेक्नोलॉजी", "National Institute of Technology"),
        ("institution_name", "पुणे विद्यापीठ", "University of Pune"),
        ("institution_name", "डेमो महाविद्यालय", "Demo College"),
        ("institution_name", "डेमो विश्वविद्यालय", "Demo University"),
        ("institution_name", "आयआयटी बॉम्बे", "IIT Bombay"),
    ],
)
def test_INT_04_a_course_or_college_said_in_devanagari_is_saved(key, said, value):
    assert verdict(key, said, value) == "OK"


@pytest.mark.parametrize(
    ("key", "said", "value"),
    [
        ("course_name", "आईटीआई", "IIT"),
        ("course_name", "आयटीआय", "IIT"),
        ("institution_name", "आयआयटी बॉम्बे", "ITI Bombay"),
        ("institution_name", "डेमो महाविद्यालय", "Demo University"),
        ("institution_name", "पुणे विद्यापीठ", "Mumbai University"),
    ],
)
def test_INT_04_a_different_course_or_college_is_refused(key, said, value):
    assert verdict(key, said, value) == "UNCLEAR"


@pytest.mark.parametrize(
    "said",
    ["exactly", "ya", "yes ma'am", "करेक्ट", "ओके", "हा", "हांजी", "अं हो", "एकदम सही", "नक्की"],
)
def test_section_7_4_a_clear_yes(said):
    assert phrases.yes_or_no(said) is True


@pytest.mark.parametrize("said", ["चुकलं", "नाहीये", "बरोबर नाहीये", "नाही बरोबर नाहीये"])
def test_section_7_4_a_clear_no(said):
    assert phrases.yes_or_no(said) is False


@pytest.mark.parametrize(
    ("said", "intent"),
    [
        ("I want a person", Intent.HUMAN_REQUEST),
        ("I need a human", Intent.HUMAN_REQUEST),
        ("मुझे इंसान चाहिए", Intent.HUMAN_REQUEST),
        ("माणूस हवा आहे", Intent.HUMAN_REQUEST),
        ("मला कोणाशी तरी बोलायचं आहे", Intent.HUMAN_REQUEST),
        ("ऑफिसरशी बोलायचं आहे", Intent.HUMAN_REQUEST),
        ("sorry, what did you say", Intent.REPEAT),
        ("क्या कहा", Intent.REPEAT),
        ("काय म्हणालात", Intent.REPEAT),
        ("सुनाई नहीं दिया", Intent.REPEAT),
        ("let's stop here", Intent.STOP),
        ("मला थांबायचं आहे", Intent.STOP),
        ("मुझे रुकना है", Intent.STOP),
        ("बंद कर दीजिए", Intent.STOP),
    ],
)
def test_section_7_2_common_requests(said, intent):
    assert phrases.intent(said) == intent


@pytest.mark.parametrize(
    "said",
    [
        "I need a person to co-sign the loan",
        "मेरे पिता अधिकारी हैं",
        "बस स्टॉप के पास",
    ],
)
def test_section_7_2_an_answer_is_not_a_request(said):
    assert phrases.intent(said) not in (Intent.HUMAN_REQUEST, Intent.STOP)


@pytest.mark.parametrize(
    ("key", "said", "expected"),
    [
        ("applicant_name", "मेरा नाम है आशा राव", "आशा राव"),
        ("applicant_name", "आशा राव आहे माझं नाव", "आशा राव"),
        ("applicant_name", "जी आशा राव", "आशा राव"),
        ("applicant_name", "आशा राव जी", "आशा राव"),
        ("applicant_name", "जी के शर्मा", "जी के शर्मा"),
        ("coapplicant_name", "मेरे पापा रवि राव", "रवि राव"),
        ("coapplicant_name", "माझे बाबा रवी राव", "रवी राव"),
        ("coapplicant_name", "सहअर्जदार रवी राव आहेत", "रवी राव"),
        ("course_name", "मेरा कोर्स बीटेक है", "बीटेक"),
        ("course_name", "बीटेकचा कोर्स", "बीटेक"),
        ("course_name", "जी मैं नर्सिंग करूँगी", "नर्सिंग"),
        ("course_name", "मी फार्मसी करतेय", "फार्मसी"),
        ("institution_name", "मेरा कॉलेज डेमो कॉलेज है", "डेमो कॉलेज"),
        ("institution_name", "कॉलेजचं नाव डेमो कॉलेज आहे", "डेमो कॉलेज"),
        ("institution_name", "डेमो कॉलेज में पढ़ूँगा", "डेमो कॉलेज"),
        ("institution_name", "डेमो कॉलेजमध्ये आहे", "डेमो कॉलेज"),
        ("institution_name", "डेमो विद्यापीठात", "डेमो विद्यापीठ"),
    ],
)
def test_section_4_3_without_a_model_only_the_name_itself_is_kept(key, said, expected):
    assert normalise(key, said) == expected


@pytest.mark.parametrize(
    ("key", "said", "expected"),
    [
        ("tenure_months", "I want to repay over 5 years", 60),
        ("applicant_name", "जी. के. शर्मा", "जी. के. शर्मा"),
        (RELATION, "पापा आते हैं", "PARENT"),
    ],
)
def test_section_7_4_a_clear_answer_near_a_vague_one(key, said, expected):
    assert normalise(key, said) == expected
