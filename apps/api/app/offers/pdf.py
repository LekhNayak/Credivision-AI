"""The Key Fact Statement as a PDF in the applicant's language (OFR-01, OFR-05)."""

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import yaml
from fpdf import FPDF
from fpdf.fonts import FontFace

from app.core.clock import IST
from app.core.enums import Language
from app.core.schemas import KeyFactStatement

HERE = Path(__file__).parent
LABELS: dict[str, dict[str, str]] = yaml.safe_load((HERE / "kfs_labels.yaml").read_text("utf-8"))
FONT = "NotoSansDevanagari"  # it also covers Latin letters, digits and the rupee sign
FONTS = {
    "": HERE / "fonts" / "NotoSansDevanagari-Regular.ttf",
    "B": HERE / "fonts" / "NotoSansDevanagari-Bold.ttf",
}


def rupees(paise: int) -> str:
    """₹5,00,000.00: the last three digits, then pairs."""
    whole, part = divmod(paise, 100)
    head, groups = str(whole)[:-3], [str(whole)[-3:]]
    while head:
        head, pair = head[:-2], head[-2:]
        groups.insert(0, pair)
    return f"₹{','.join(groups)}.{part:02d}"


def _percent(bps: int) -> str:
    return f"{bps // 100}.{bps % 100:02d}%"


def _moment(moment: datetime) -> str:
    return moment.astimezone(IST).strftime("%d-%m-%Y %H:%M IST")


class KfsPdf(FPDF):
    def __init__(self, proposal_no: str, language: Language) -> None:
        super().__init__()
        self.proposal_no, self.language = proposal_no, language
        for style, path in FONTS.items():
            self.add_font(FONT, style, path)
        # Without a script, HarfBuzz guesses it from the first letter of each line and breaks
        # Devanagari lines that start with "APR". Latin text is not affected.
        self.set_text_shaping(True, script="Deva", language=language.value[:2])
        self.set_lang(language.value)
        self.set_title(f"{proposal_no} - {LABELS['demo'][Language.EN]}")
        self.set_auto_page_break(True, margin=18)
        self.set_font(FONT, size=10)

    def label(self, key: str) -> str:
        return LABELS[key][self.language]

    def header(self) -> None:
        self.set_font(FONT, "B", 12)
        self.set_fill_color(17, 24, 39)
        self.set_text_color(255)
        lines = [LABELS["demo"][Language.EN]]
        if self.language != Language.EN:
            lines.append(self.label("demo"))
        self.multi_cell(0, 8, "\n".join(lines), align="C", fill=True, new_x="LMARGIN", new_y="NEXT")
        self.set_text_color(0)
        self.ln(4)

    def footer(self) -> None:
        self.set_y(-13)
        self.set_font(FONT, size=8)
        self.cell(0, 5, f"{self.proposal_no}   {self.page_no()}/{{nb}}", align="C")

    def heading(self, key: str) -> None:
        self.ln(3)
        self.set_font(FONT, "B", 12)
        self.multi_cell(0, 8, self.label(key), new_x="LMARGIN", new_y="NEXT")

    def paragraph(self, text: str) -> None:
        self.set_font(FONT, size=10)
        self.multi_cell(0, 6, text, align="L", new_x="LMARGIN", new_y="NEXT")

    def facts(self, rows: Sequence[tuple[str, str]]) -> None:
        self.set_font(FONT, size=10)
        with self.table(
            [(self.label(key), value) for key, value in rows],
            first_row_as_headings=False,
            borders_layout="HORIZONTAL_LINES",
            col_widths=(3, 2),
            text_align=("LEFT", "RIGHT"),
            line_height=6,
            padding=(0.6, 1),
        ):
            pass


def kfs_pdf(kfs: KeyFactStatement, language: Language) -> bytes:
    pdf, terms = KfsPdf(kfs.proposal_no, language), kfs.terms
    pdf.set_creation_date(kfs.issued_at)
    pdf.add_page()
    pdf.set_font(FONT, "B", 16)
    pdf.multi_cell(0, 10, pdf.label("title"), new_x="LMARGIN", new_y="NEXT")
    pdf.paragraph(pdf.label("demo_note"))
    pdf.ln(2)
    pdf.facts(
        [
            ("proposal_no", kfs.proposal_no),
            ("issued_at", _moment(kfs.issued_at)),
            ("valid_until", _moment(kfs.valid_until)),
            ("lender", kfs.lender_name),
            ("borrower", kfs.borrower_name),
            ("coapplicant", kfs.coapplicant_name),
        ]
    )
    pdf.heading("terms")
    pdf.facts(
        [
            ("amount", rupees(terms.offer_amount_paise)),
            ("tenure", pdf.label("months").format(months=terms.tenure_months)),
            ("rate", _percent(terms.annual_rate_bps)),
            ("emi", rupees(terms.emi_paise)),
            ("final_instalment", rupees(terms.final_instalment_paise)),
            ("fee", rupees(terms.processing_fee_paise)),
            ("fee_tax", rupees(terms.fee_tax_paise)),
            ("net", rupees(terms.net_disbursed_paise)),
            ("total_interest", rupees(terms.total_interest_paise)),
            ("total_payable", rupees(terms.total_payable_paise)),
            ("apr", _percent(terms.apr_bps)),
        ]
    )
    pdf.ln(1)
    pdf.paragraph(pdf.label("apr_note"))
    pdf.heading("cooling_off")
    pdf.paragraph(pdf.label("cooling_off_note").format(days=kfs.cooling_off_days))
    pdf.heading("grievance")
    contact = kfs.grievance
    pdf.paragraph(f"{contact.name}\n{contact.email}\n{contact.phone}")

    pdf.add_page()
    pdf.heading("schedule")
    pdf.set_font(FONT, size=9)
    columns = ("number", "opening", "instalment", "principal", "interest", "closing")
    with pdf.table(
        [
            [pdf.label(column) for column in columns],
            *(
                [
                    str(row.number),
                    *(
                        rupees(amount)[1:]
                        for amount in (
                            row.opening_paise,
                            row.instalment_paise,
                            row.principal_paise,
                            row.interest_paise,
                            row.closing_paise,
                        )
                    ),
                ]
                for row in kfs.schedule
            ),
        ],
        borders_layout="HORIZONTAL_LINES",
        headings_style=FontFace(emphasis="BOLD", fill_color=(234, 234, 234)),
        col_widths=(1, 2, 2, 2, 2, 2),
        text_align="RIGHT",
        line_height=5.5,
        padding=(0.3, 1),
    ):
        pass
    return bytes(pdf.output())
