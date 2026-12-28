"""Fixed phrases in English, Hindi and Marathi that need no LLM.

Yes and no at a read-back, "I'm done" and a request for a human are always read here. The rest
gives the fake LLM enough to run a demo interview without a key.
"""

import re

from app.core.enums import Intent, Language
from app.interview.bank import load_bank
from app.interview.text import canonical, fold, words

_YES = set(
    canonical(
        "yes yeah yep yup correct right ok okay sure true haan han haa ha ji sahi theek thik "
        "barobar hoy ho हाँ जी सही ठीक हो होय बरोबर यस exactly ya हा हांजी करेक्ट ओके नक्की"
    ).split()
)
_NO = set(
    canonical(
        "no nope nah not isn't wrong incorrect nahi nahin galat chuk nako नहीं नही नाही गलत चूक "
        "चुकीचं चुकीचे चुकीची चुकीचा नको नो नाहीये चुकलं चुकले चुकलंय"
    ).split()
)
_FILLER = set(
    canonical(
        "that it is the this please sir madam absolutely bilkul agdi hai hain aahe ahe है हैं आहे यह "
        "ये वो हे ते बिल्कुल बिलकुल अगदी सर मैडम मॅडम एकदम ma'am um uh hmm अं हम्म"
    ).split()
)


def yes_or_no(text: str) -> bool | None:
    """None if there is anything more than a clear yes or no."""
    said = set(words(text).split())
    if said - _YES - _NO - _FILLER:
        return None
    return False if said & _NO else True if said & _YES else None


_DONE = {
    words(phrase)
    for phrase in (
        *("done", "no", "nothing", "nothing else", "that's all", "that is all", "no changes"),
        *("finish", "finished", "all good", "everything is fine"),
        *("हो गया", "बस", "नहीं", "कुछ नहीं", "सब ठीक है", "सब सही है"),
        *("झालं", "झाले", "बस झालं", "नाही", "काही नाही", "सगळं बरोबर आहे"),
        *("ho gaya", "bas", "nahi", "kuch nahi", "zhala", "jhala", "kahi nahi"),
    )
}


def is_done(text: str) -> bool:
    return words(text) in _DONE


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile(fold("|".join(patterns)))


_INTENTS = {
    Intent.HUMAN_REQUEST: _any(
        r" (?:talk|talking|speak|speaking|connect|transfer) (?:me )?(?:to|with) (?:a |an |the )?"
        r"(?:real |live )?(?:human|person|agent|officer|someone|representative)",
        r" real (?:person|human) ",
        r"^ (?:a )?(?:human|agent|officer)(?: please)? $",
        r" (?:इंसान|आदमी|अधिकारी|एजेंट|व्यक्ति|किसी) से (?:\S+ )?बात",
        r" (?:माणसाशी|माणसासोबत|अधिकाऱ्याशी|अधिकाऱ्यांशी|एजंटशी|व्यक्तीशी|ऑफिसरशी) (?:\S+ )?बोल",
        r" कोणाशी(?: तरी|तरी) बोलायच",
        r" (?:want|need) (?:a |an )(?:real )?(?:human|person)(?: please)? $",
        r" (?:इंसान चाहिए|माणूस (?:हवा|पाहिजे))(?: है| आहे)? $",
        r" (?:insaan|insan|aadmi|officer) se (?:\S+ )?baat | mansashi (?:\S+ )?bol",
    ),
    Intent.REPEAT: _any(
        r" repeat | pardon | once more ",
        r" (?:say|tell|ask) (?:me )?(?:that |it |the question )?again ",
        r" (?:didn't|did not|couldn't) (?:hear|understand|catch) ",
        r" (?:फिर से|दोबारा|दुबारा|एक बार और) (?:\S+ )?(?:बोल|बता|पूछ|कह|सुना)",
        r" (?:पुन्हा|परत) (?:\S+ )?(?:सांग|बोल|विचार)",
        r" समझ नहीं आया | समजलं नाही | ऐकू (?:आलं|आले|येत) नाही ",
        r" what did you say | सुनाई नहीं (?:दिया|दे रहा) ",
        r"^ (?:आपने )?क्या (?:कहा|बोला)(?: आपने)? $|^ काय (?:म्हणालात|म्हणालास|बोललात) $",
        r" (?:phir se|dobara) (?:bol|bata|puch)| (?:punha|parat) sang",
    ),
    Intent.STOP: _any(
        r"^ (?:please )?(?:stop|quit|exit|pause)(?: it| now| here| please)? $",
        r" (?:want to|let's|let us|let) (?:stop|quit|exit|pause)(?: it| now| here| please)? $",
        r"^ (?:बस )?(?:अब )?(?:रुकिए|रुको|बंद (?:करो|करें|कर दो|कर दीजिए|कीजिए)) $",
        r"^ (?:बस )?(?:आता )?(?:थांबा )?(?:थांबा|थांबूया|बंद (?:करा|करूया|कर)) $",
        r"^ (?:bas )?(?:ruko|thamba|band (?:karo|kara)) $",
        r"^ (?:(?:मुझे|मला) )?(?:(?:अब|आता) )?(?:रुकना है|थांबायच\S* आहे) $",
    ),
}
_ASKS = _any(
    r"^ (?:what|why|how|when|who|which|where) ",
    r"^ (?:can|will|do|does|is|are|am|should) (?:i|you|we|it|this|my|the|there) ",
    r"^ (?:क्या|क्यों|कैसे|कब|कितन\S+|काय|कसं|कधी|किती|kya|kaise|kitna|kay|kiti) ",
)
_CORRECTS = _any(
    r" (?:change|correct|actually|wrong|mistake|update|sorry) ",
    r" (?:गलत|गलती|असल में|ठीक कर\S*|बदल\S*|चूक|चुकल\S*|चुकीच\S*|दुरुस्त|खरं तर) ",
    r" (?:galat|badlo|badal|badla|chuk) ",
)


def intent(text: str) -> Intent | None:
    """A clear request in fixed words. None means it may be an answer."""
    said = words(text)
    for name, pattern in _INTENTS.items():
        if pattern.search(said):
            return name
    if text.rstrip().endswith("?") or _ASKS.search(said):
        return Intent.QUESTION
    return Intent.CORRECTION if _CORRECTS.search(said) else None


_FAQ = [
    (topic, words(phrase).rstrip())
    for language in Language
    for topic, phrases in load_bank(language).faq_words.items()
    for phrase in phrases
]


def faq_topic(text: str) -> str | None:
    """INT-10: the approved answer that fits, if there is one."""
    said = words(text)
    return next((topic for topic, phrase in _FAQ if phrase in said), None)


_FIELDS = {
    "coapplicant_obligations_monthly_paise": _any(
        r" (?:emis?|existing loans?|other loans?) | (?:ईएमआई|ईएमआय|किस्त|हप्ता|हप्ते) "
    ),
    "coapplicant_income_monthly_paise": _any(
        r" (?:income|salary|earns?|earning) | (?:कमाई|आय|आमदनी|सैलरी|इनकम|वेतन|उत्पन्न|पगार) "
        r"| (?:kamai|aay|utpanna|pagar) "
    ),
    "course_cost_paise": _any(r" (?:cost|fees?) | (?:खर्च|फीस|फी|शुल्क) | kharch "),
    "requested_amount_paise": _any(r" loan | (?:लोन|कर्ज|कर्जाची|ऋण) | karj "),
    "tenure_months": _any(r" (?:tenure|repay|repayment) | चुका\S* | फेड\S* "),
    "applicant_dob": _any(r" (?:birth|born|birthday) | जन्म\S* | janm\S* "),
    "coapplicant_name": _any(
        r" co applicant name | (?:his|her|their|father|mother) name ",
        r" सह आवेदक का नाम | उनका नाम | सहअर्जदार\S* नाव | त्यांचं नाव ",
    ),
    "applicant_name": _any(r" name | नाम | नाव | naam "),
    "coapplicant_relation": _any(r" (?:relation|relationship|related) | रिश्ता | नातं "),
    "course_duration_months": _any(r" (?:duration|long) | अवधि | कालावधी "),
    "institution_name": _any(
        r" (?:college|university|institute|institution) | (?:कॉलेज|यूनिवर्सिटी|विद्यापीठ) "
    ),
    "course_name": _any(r" course | कोर्स "),
}


def mentioned_field(text: str) -> str | None:
    """Which answer someone wants to correct. The more specific words come first."""
    said = words(text)
    return next((key for key, pattern in _FIELDS.items() if pattern.search(said)), None)
