"""Questions and a spoken phrase for the officer to use in the call (KYC-03)."""

import secrets
from typing import Any

from app.core.enums import Language
from app.interview.bank import rupees

_random = secrets.SystemRandom()

QUESTIONS = {
    Language.EN: [
        "You told us you will study {course_name}. Which college or institute is it at?",
        "Your admission is at {institution_name}. Which course will you study there?",
        "You asked for a loan of {amount}. What will the money pay for?",
        "You chose to repay over {tenure_months} months. About how much can you pay each month?",
        "Your co-applicant is your {relation}. What work do they do?",
        "Your course runs for {course_duration_months} months. When does it start?",
        "The whole course costs {cost}. Who pays the part the loan does not cover?",
        "Who is your co-applicant for this loan, and how are you related?",
    ],
    Language.HI: [
        "आपने बताया कि आप {course_name} पढ़ेंगे। यह किस कॉलेज या संस्थान में है?",
        "आपका दाखिला {institution_name} में है। आप वहाँ कौन सा कोर्स पढ़ेंगे?",
        "आपने {amount} का लोन माँगा है। यह पैसा किस काम में लगेगा?",
        "आपने {tenure_months} महीनों में लौटाना चुना है। आप हर महीने लगभग कितना दे पाएँगे?",
        "आपके सह-आवेदक आपके {relation} हैं। वे क्या काम करते हैं?",
        "आपका कोर्स {course_duration_months} महीनों का है। यह कब शुरू होगा?",
        "पूरे कोर्स का खर्च {cost} है। लोन से बाहर का हिस्सा कौन देगा?",
        "इस लोन में आपका सह-आवेदक कौन है, और आपका उनसे क्या रिश्ता है?",
    ],
    Language.MR: [
        "तुम्ही {course_name} शिकणार असल्याचे सांगितले. तो कोणत्या कॉलेजमध्ये किंवा संस्थेत आहे?",
        "तुमचा प्रवेश {institution_name} येथे आहे. तिथे तुम्ही कोणता अभ्यासक्रम शिकणार?",
        "तुम्ही {amount} कर्ज मागितले आहे. हे पैसे कशासाठी वापरणार?",
        "तुम्ही {tenure_months} महिन्यांत परतफेड निवडली आहे. दर महिन्याला साधारण किती भरू शकाल?",
        "तुमचे सह-अर्जदार तुमचे {relation} आहेत. ते काय काम करतात?",
        "तुमचा अभ्यासक्रम {course_duration_months} महिन्यांचा आहे. तो कधी सुरू होणार?",
        "संपूर्ण अभ्यासक्रमाचा खर्च {cost} आहे. कर्जाबाहेरचा भाग कोण भरणार?",
        "या कर्जासाठी तुमचा सह-अर्जदार कोण आहे आणि तुमचे त्यांच्याशी काय नाते आहे?",
    ],
}
RELATIONS = {
    Language.EN: ["parent", "husband or wife", "brother or sister", "guardian", "relative"],
    Language.HI: ["माता या पिता", "पति या पत्नी", "भाई या बहन", "अभिभावक", "रिश्तेदार"],
    Language.MR: ["आई किंवा वडील", "पती किंवा पत्नी", "भाऊ किंवा बहीण", "पालक", "नातेवाईक"],
}
RELATION_ORDER = ["PARENT", "SPOUSE", "SIBLING", "GUARDIAN", "OTHER"]
# Simple words, space separated.
WORDS = {
    Language.EN: (
        "river mango window yellow train garden pencil cloud table orange bridge flower "
        "kettle pillow ladder candle market silver"
    ),
    Language.HI: (
        "नदी आम खिड़की पीला रेल बगीचा बादल मेज़ संतरा पुल फूल तकिया सीढ़ी दीया बाज़ार पतंग किताब चाँद"
    ),
    Language.MR: ("नदी आंबा खिडकी पिवळा रेल्वे बाग ढग टेबल संत्रे पूल फूल उशी शिडी दिवा बाजार पतंग पुस्तक चंद्र"),
}


def build(language: Language, fields: dict[str, Any]) -> dict[str, Any]:
    values = {
        **fields,
        "amount": rupees(fields["requested_amount_paise"]),
        "cost": rupees(fields["course_cost_paise"]),
        "relation": RELATIONS[language][RELATION_ORDER.index(fields["coapplicant_relation"])],
    }
    return {
        "questions": [q.format(**values) for q in _random.sample(QUESTIONS[language], 3)],
        "phrase": " ".join(_random.sample(WORDS[language].split(), _random.choice((3, 4)))),
    }
