"""Draw clearly fictional documents for tests and the demo (SDD 14.1).

    uv run python -m app.verification.synthetic --name "Asha Rao" --dob 2004-05-14 \
        --pan ABCZE1234F --institution "Sahyadri Institute of Technology" \
        --course "M.Tech Computer Science" --fee 800000 --out ../../.data/demo

Each file carries its facts as metadata, which the fake document reader looks up. Nothing here
copies a real card: no emblem, no official wording, and a PAN that can't exist (SC-08).
"""

import argparse
import json
import re
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Literal

from PIL import Image, ImageDraw, ImageFont
from PIL.PngImagePlugin import PngInfo

from app.providers.fakes import FACTS_KEY

Format = Literal["PNG", "PDF"]
WATERMARK = "SPECIMEN / FICTIONAL"
INK, MUTED, MARK = "#1f2937", "#6b7280", "#d1d5db"
FICTIONAL_PAN = re.compile(r"[A-Z]{3}Z[A-Z]\d{4}[A-Z]")


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return ImageFont.load_default(size)


def _page(width: int, height: int, title: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    page = Image.new("RGB", (width, height), "#f8fafc")
    mark = Image.new("RGBA", (width, height))
    pen = ImageDraw.Draw(mark)
    for y in range(-height, height * 2, 170):
        pen.text((-60, y), f"{WATERMARK}      " * 4, font=_font(34), fill=MARK)
    mark = mark.rotate(24, resample=Image.Resampling.BICUBIC)
    page.paste(mark, (0, 0), mark)
    draw = ImageDraw.Draw(page)
    draw.rectangle((0, 0, width, 84), fill="#334155")
    draw.text((32, 22), title, font=_font(34), fill="white")
    return page, draw


def _face(draw: ImageDraw.ImageDraw, left: int, top: int, size: int) -> None:
    """A cartoon, not a person."""

    def box(x1: float, y1: float, x2: float, y2: float) -> tuple[float, float, float, float]:
        return (left + x1 * size, top + y1 * size, left + x2 * size, top + y2 * size)

    draw.rectangle(box(0, 0, 1, 1.2), fill="#bfdbfe", outline=INK, width=3)
    draw.pieslice(box(0.05, 0.85, 0.95, 1.55), 180, 360, fill="#0f766e", outline=INK, width=3)
    draw.ellipse(box(0.18, 0.08, 0.82, 0.8), fill="#3f2d20")
    draw.ellipse(box(0.24, 0.2, 0.76, 0.92), fill="#d9a066", outline=INK, width=3)
    for x in (0.37, 0.55):
        draw.ellipse(box(x, 0.46, x + 0.09, 0.54), fill=INK)
    draw.arc(box(0.38, 0.55, 0.62, 0.78), 20, 160, fill=INK, width=5)


def _lines(draw: ImageDraw.ImageDraw, x: int, y: int, step: int, rows: dict[str, str]) -> None:
    for label, value in rows.items():
        draw.text((x, y), label, font=_font(20), fill=MUTED)
        draw.text((x, y + 24), value, font=_font(32), fill=INK)
        y += step


def _save(image: Image.Image, facts: dict[str, str | int], format: Format) -> bytes:
    out, text = BytesIO(), json.dumps(facts)
    if format == "PDF":
        image.save(out, "PDF", resolution=120, title=WATERMARK, keywords=text)
    else:
        info = PngInfo()
        info.add_text(FACTS_KEY, text)
        image.save(out, "PNG", pnginfo=info)
    return out.getvalue()


def pan_card(name: str, dob: str, pan: str, format: Format = "PNG") -> bytes:
    if not FICTIONAL_PAN.fullmatch(pan):
        raise ValueError("Use a fictional PAN: its fourth letter must be Z, as in ABCZE1234F")
    date.fromisoformat(dob)
    page, draw = _page(1000, 630, "FICTIONAL TAX ID CARD (demo only)")
    _face(draw, 40, 130, 270)
    _lines(draw, 370, 130, 100, {"Name": name, "Date of birth": dob, "PAN (not real)": pan})
    draw.text((40, 570), "Made by Credivision AI for testing.", font=_font(20), fill=MUTED)
    return _save(page, {"name": name, "dob": dob, "pan": pan}, format)


def admission_letter(
    name: str, institution: str, course: str, fee_paise: int, format: Format = "PDF"
) -> bytes:
    page, draw = _page(1000, 1414, "FICTIONAL ADMISSION LETTER (demo only)")
    _lines(
        draw,
        60,
        150,
        130,
        {
            "Institution (fictional)": institution,
            "Student": name,
            "Course": course,
            "Total course fee": f"Rs {fee_paise / 100:,.2f}",
        },
    )
    draw.text((60, 1340), "Made by Credivision AI for testing.", font=_font(20), fill=MUTED)
    facts: dict[str, str | int] = {
        "name": name,
        "institution": institution,
        "course": course,
        "fee_paise": fee_paise,
    }
    return _save(page, facts, format)


def selfie() -> bytes:
    """A cartoon stand-in for a camera capture, for journeys that run without a camera."""
    page, draw = _page(720, 720, "FICTIONAL SELFIE")
    _face(draw, 160, 130, 400)
    return _save(page, {}, "PNG")


def main() -> None:
    parser = argparse.ArgumentParser(description="Write fictional documents for the demo.")
    parser.add_argument("--name", required=True)
    parser.add_argument("--dob", default="2004-05-14", help="YYYY-MM-DD")
    parser.add_argument("--pan", default="ABCZE1234F", help="the fourth letter must be Z")
    parser.add_argument("--institution", help="also writes an admission letter")
    parser.add_argument("--course", default="M.Tech Computer Science")
    parser.add_argument("--fee", type=int, default=800_000, help="total course fee in rupees")
    parser.add_argument("--out", type=Path, required=True, help="folder for the files")
    args = parser.parse_args()
    files = {"pan-card.png": pan_card(args.name, args.dob, args.pan), "selfie.png": selfie()}
    if args.institution:
        files["admission-letter.pdf"] = admission_letter(
            args.name, args.institution, args.course, args.fee * 100
        )
    args.out.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (args.out / name).write_bytes(data)
        print(args.out / name)


if __name__ == "__main__":
    main()
