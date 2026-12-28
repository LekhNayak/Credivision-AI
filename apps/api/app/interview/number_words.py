"""Number words. Position in each list is the value, and "/" separates spellings."""

from app.interview.text import canonical


def _table(words: str) -> dict[str, int]:
    return {
        canonical(word): value
        for value, group in enumerate(words.split())
        for word in group.split("/")
    }


HINDI = _table("""
शून्य/ज़ीरो एक दो तीन चार पाँच/पांच छह/छः/छे/छ सात आठ नौ
दस ग्यारह बारह तेरह चौदह पंद्रह/पन्द्रह सोलह सत्रह अठारह/अट्ठारह उन्नीस
बीस इक्कीस बाईस/बाइस तेईस/तेइस चौबीस पच्चीस छब्बीस सत्ताईस/सत्ताइस अट्ठाईस/अट्ठाइस/अठाईस उनतीस/उन्तीस
तीस इकतीस/इकत्तीस बत्तीस तैंतीस/तेंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस/उन्तालीस
चालीस इकतालीस बयालीस तैंतालीस चौवालीस/चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास/उन्चास
पचास इक्यावन बावन तिरपन/तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन/अठावन उनसठ
साठ इकसठ बासठ तिरसठ/तिरेसठ चौंसठ/चौसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर
सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर/पिचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी/उन्यासी
अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी/सतासी अट्ठासी/अठासी नवासी
नब्बे इक्यानवे/इक्यानबे बानवे/बानबे तिरानवे/तिरानबे चौरानवे/चौरानबे पचानवे/पंचानवे/पचानबे/पंचानबे
छियानवे/छियानबे सत्तानवे/सत्तानबे अट्ठानवे/अट्ठानबे/अठानवे निन्यानवे/निन्यानबे
""")

MARATHI = _table("""
शून्य एक दोन तीन चार पाच सहा सात आठ नऊ
दहा अकरा बारा तेरा चौदा पंधरा सोळा सतरा अठरा एकोणीस
वीस एकवीस बावीस तेवीस चोवीस पंचवीस सव्वीस सत्तावीस अठ्ठावीस/अठावीस एकोणतीस
तीस एकतीस बत्तीस तेहतीस/तेहेतीस चौतीस पस्तीस छत्तीस सदतीस/सदोतीस अडतीस/अडोतीस एकोणचाळीस
चाळीस एक्केचाळीस बेचाळीस त्रेचाळीस चव्वेचाळीस पंचेचाळीस सेहेचाळीस/शेहेचाळीस सत्तेचाळीस अठ्ठेचाळीस एकोणपन्नास
पन्नास एक्कावन्न बावन्न त्रेपन्न चोपन्न पंचावन्न छप्पन्न सत्तावन्न अठ्ठावन्न एकोणसाठ
साठ एकसष्ट/एकसष्ठ बासष्ट/बासष्ठ त्रेसष्ट चौसष्ट पासष्ट सहासष्ट सदुसष्ट अडुसष्ट एकोणसत्तर
सत्तर एकाहत्तर बाहत्तर त्र्याहत्तर चौऱ्याहत्तर पंच्याहत्तर/पंचाहत्तर शहात्तर सत्याहत्तर अठ्ठ्याहत्तर एकोणऐंशी
ऐंशी एक्याऐंशी/एक्क्याऐंशी ब्याऐंशी त्र्याऐंशी चौऱ्याऐंशी पंच्याऐंशी शहाऐंशी सत्याऐंशी अठ्ठ्याऐंशी एकोणनव्वद
नव्वद एक्याण्णव/एक्क्याण्णव ब्याण्णव त्र्याण्णव चौऱ्याण्णव पंच्याण्णव शहाण्णव सत्याण्णव अठ्ठ्याण्णव नव्याण्णव
""")

ENGLISH = _table("""
zero/nil one two three four five six seven eight nine
ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty
""") | {
    "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90
}  # fmt: skip

# English words written in Devanagari, as speech recognition does in mixed speech.
ENGLISH_IN_DEVANAGARI = _table("""
ज़ीरो/झिरो वन टू थ्री फोर फाइव/फाईव/फाइव्ह/फाईव्ह सिक्स सेवन एट नाइन/नाईन
टेन इलेवन ट्वेल्व थर्टीन फोर्टीन फिफ्टीन सिक्सटीन सेवनटीन एटीन नाइनटीन ट्वेंटी
""") | {
    "थर्टी": 30, "फोर्टी": 40, "फिफ्टी": 50, "सिक्सटी": 60, "सिक्स्टी": 60, "सेवेंटी": 70,
    "सेवंटी": 70, "एटी": 80, "नाइंटी": 90, "नाइन्टी": 90,
}  # fmt: skip

# Hindi and Marathi in Latin letters. "saath" and "sath" are left out: they can mean 7 or 60.
ROMANISED = _table("""
- ek do/don teen char/chaar paanch/panch/paach/pach chhe/chhah/chheh/saha saat aath nau
das/dus/daha gyarah/akra barah/baara terah chaudah/chauda pandrah/pandhra solah satrah
atharah/athra unnis bees/vees/vis
""") | {
    "pachees": 25, "pachis": 25, "panchvis": 25, "tees": 30, "tis": 30, "paintis": 35,
    "pastis": 35, "chalis": 40, "chaalis": 40, "paintalis": 45, "pachas": 50, "pachaas": 50,
    "pannas": 50, "sattar": 70, "pachattar": 75, "pachhattar": 75, "assi": 80, "nabbe": 90,
    "navvad": 90,
}  # fmt: skip
del ROMANISED["-"]

MONTHS = _table("""
- january/jan/जनवरी/जानेवारी february/feb/फ़रवरी/फेब्रुवारी march/mar/मार्च
april/apr/अप्रैल/एप्रिल may/मई/मे june/jun/जून july/jul/जुलाई/जुलै august/aug/agast/अगस्त/ऑगस्ट
september/sept/sep/सितंबर/सितम्बर/सप्टेंबर october/oct/अक्टूबर/अक्तूबर/ऑक्टोबर
november/nov/नवंबर/नवम्बर/नोव्हेंबर december/dec/दिसंबर/दिसम्बर/डिसेंबर
""")
del MONTHS["-"]

ORDINALS = _table("""
- first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth
fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth
""") | {"thirtieth": 30}
del ORDINALS["-"]
