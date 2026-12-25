"""The downloadable KFS (OFR-01, OFR-02, OFR-05, OFR-09)."""

from io import BytesIO

import pytest
from fontTools.ttLib import TTFont
from pypdf import PdfReader

from app.core.enums import Language
from app.core.schemas import KeyFactStatement
from app.offers.pdf import FONTS, LABELS, KfsPdf, kfs_pdf, rupees
from tests.test_decision_service import make_application
from tests.test_offers import error, offer_for, offered  # noqa: F401  (offered is a fixture)

MARK = "DEMO: NOT A LOAN OFFER"


@pytest.fixture
def kfs(db) -> KeyFactStatement:
    offer = offer_for(db, make_application(db))
    return KeyFactStatement.model_validate(offer.kfs_json)


def pages(pdf: bytes) -> list[str]:
    return [" ".join(page.extract_text().split()) for page in PdfReader(BytesIO(pdf)).pages]


@pytest.mark.parametrize("language", list(Language))
def test_OFR_05_every_page_is_marked_as_a_demo(kfs, language):
    found = pages(kfs_pdf(kfs, language))
    assert len(found) >= 2
    assert all(MARK in page for page in found)


@pytest.mark.parametrize("language", list(Language))
def test_OFR_01_the_pdf_has_every_required_item(kfs, language):
    text = " ".join(pages(kfs_pdf(kfs, language)))
    for value in (
        kfs.proposal_no,
        "₹5,00,000.00",  # amount
        "60",  # tenure
        "11.00%",
        "₹10,871.21",  # EMI
        "₹10,871.31",  # last instalment
        "₹5,000.00",  # fee
        "₹900.00",  # tax on the fee
        "₹4,94,100.00",  # net disbursal
        "₹1,52,272.70",  # total interest
        "₹6,52,272.70",  # total payable
        "11.52%",  # APR
        kfs.grievance.email,
        kfs.grievance.phone,
        "Asha Rao",
        "Ravi Rao",
        kfs.lender_name,
    ):
        assert value in text, value
    for row in kfs.schedule:  # the complete repayment schedule
        assert rupees(row.opening_paise)[1:] in text
    last = kfs.schedule[-1]
    assert f"60 {rupees(last.opening_paise)[1:]} 10,871.31" in text


def test_OFR_02_every_label_exists_in_every_language_with_real_glyphs():
    for font in FONTS.values():
        glyphs = TTFont(font).getBestCmap()
        for key, texts in LABELS.items():
            assert set(texts) == set(Language), key
            assert len(set(texts.values())) == 3, key
            missing = {c for text in texts.values() for c in text if ord(c) not in glyphs}
            assert not missing, (key, missing)


def glyphs(pdf: KfsPdf, text: str) -> list[int]:
    return [g["mapped_char"] for g in pdf.current_font.shape_text(text, 10, pdf.text_shaping)]


@pytest.mark.parametrize("language", list(Language))
def test_OFR_02_devanagari_is_shaped_wherever_the_line_starts(language):
    pdf, text = KfsPdf("KFS-TEST", language), "प्रोसेसिंग शुल्क"
    shaped = glyphs(pdf, text)
    assert len(shaped) < len(text)  # conjuncts were joined
    # HarfBuzz guesses one script per line from its first letter, which broke "APR ऋण की ...".
    assert glyphs(pdf, f"APR {text}")[4:] == shaped


def test_OFR_05_the_mark_is_also_in_the_applicants_language():
    assert LABELS["demo"]["hi-IN"] != MARK != LABELS["demo"]["mr-IN"]


def test_OFR_02_names_in_devanagari_do_not_break_the_pdf(kfs):
    named = kfs.model_copy(update={"borrower_name": "आशा राव", "coapplicant_name": "x" * 100})
    assert MARK in pages(kfs_pdf(named, Language.EN))[0]


@pytest.mark.parametrize(
    ("paise", "text"),
    [
        (0, "₹0.00"),
        (99, "₹0.99"),
        (100000, "₹1,000.00"),
        (10000000, "₹1,00,000.00"),
        (200000000, "₹20,00,000.00"),
        (1234567890, "₹1,23,45,678.90"),
    ],
)
def test_UX_05_money_uses_indian_grouping(paise, text):
    assert rupees(paise) == text


def test_OFR_05_the_applicant_downloads_the_pdf(offered):  # noqa: F811
    client, _ = offered(language="mr-IN")
    response = client.get("/me/offer/kfs.pdf")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["cache-control"] == "no-store"
    number = client.get("/me/offer").json()["kfs"]["proposal_no"]
    assert response.headers["content-disposition"] == f'attachment; filename="{number}.pdf"'
    found = PdfReader(BytesIO(response.content))
    assert found.trailer["/Root"]["/Lang"] == "mr-IN"
    client.put("/me/language", json={"language": "hi-IN"})
    changed = PdfReader(BytesIO(client.get("/me/offer/kfs.pdf").content))
    assert changed.trailer["/Root"]["/Lang"] == "hi-IN"


def test_SEC_01_the_pdf_needs_the_applicants_session(client):
    assert error(client.get("/me/offer/kfs.pdf")) == (401, "UNAUTHENTICATED")
