"""DEC-05 and UX-08: every code has plain-language text in all three languages."""

import re

import pytest

from app.core.enums import Language
from app.core.reasons import CreditReason, KycReason
from app.decision.explain import OfferLimit, explain
from app.decision.policy import PolicyCode

EVERY_CODE = sorted({*PolicyCode, *CreditReason, *KycReason, *OfferLimit})
DEVANAGARI = re.compile(r"[\u0900-\u097f]")


@pytest.mark.parametrize("language", list(Language))
def test_DEC_05_every_code_is_explained_in_every_language(language):
    views = explain(EVERY_CODE, language)
    assert [v.code for v in views] == EVERY_CODE
    fallback = explain(["NOT_A_CODE"], language)[0].message
    for view in views:
        assert view.code not in view.message and "_" not in view.message
        assert len(view.message) > 20
        if view.code != "OTHER":  # "other" is the one code whose text is the general one
            assert view.message != fallback, view.code
        assert bool(DEVANAGARI.search(view.message)) == (language != Language.EN), view.code


def test_DEC_05_each_language_has_its_own_text():
    for code in EVERY_CODE:
        texts = {explain([code], language)[0].message for language in Language}
        assert len(texts) == 3, code


def test_DEC_05_different_codes_are_told_apart():
    for language in Language:
        messages = [v.message for v in explain(EVERY_CODE, language)]
        assert len(set(messages)) == len(messages)


@pytest.mark.parametrize("language", list(Language))
def test_DEC_05_an_unknown_code_gets_a_safe_text_and_never_raises(language):
    view = explain(["SOMETHING_NEW"], language)[0]
    assert view.code == "SOMETHING_NEW"
    assert "SOMETHING_NEW" not in view.message and len(view.message) > 20
    assert explain([], language) == []


def test_UX_08_the_text_names_no_threshold_and_gives_no_score_advice():
    advice = re.compile(r"improve|increase|raise your|boost|try again|reapply|\d{3}|\d%", re.I)
    for view in explain(EVERY_CODE, Language.EN):
        assert not advice.search(view.message), view.message
    for language in (Language.HI, Language.MR):
        for view in explain(EVERY_CODE, language):
            assert not re.search(r"[\d०-९]{3}|[\d०-९]\s*%", view.message), view.message
