"""Turn an untrusted upload into a clean file, or say exactly why not (DOC-01, DOC-03, DOC-04).

Nothing the sender wrote is stored as it came. Images are decoded and drawn again, and PDFs are
rebuilt from their pages, so metadata and hidden second files disappear.
"""

from dataclasses import dataclass
from enum import StrEnum
from io import BytesIO
from itertools import islice
from typing import Any

from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter, apply_configuration
from pypdf.generic import ArrayObject, DictionaryObject, IndirectObject

from app.providers.vision import limits, quality_issue

MAX_BYTES = 10 * 1024 * 1024
MAX_PAGES = 10
MAX_PDF_OBJECTS = 20_000
MAX_IMAGES_PER_PAGE = 10
SCAN_MIN_SIDE = 400  # smaller pictures in a PDF are logos, not scans
Image.MAX_IMAGE_PIXELS = 20_000_000  # Pillow refuses more than twice this before decoding
PDF_LIMITS: dict[str, Any] = {
    "zlib_maximum_output_length": 30_000_000,
    "lzw_maximum_output_length": 30_000_000,
    "run_length_maximum_output_length": 30_000_000,
}
SIGNATURES = {b"\x89PNG\r\n\x1a\n": "PNG", b"\xff\xd8\xff": "JPEG", b"%PDF-": "PDF"}
ACTIVE = {
    "/EmbeddedFile",
    "/EmbeddedFiles",
    "/FileAttachment",
    "/GoToE",
    "/ImportData",
    "/JS",
    "/JavaScript",
    "/Launch",
    "/Movie",
    "/Rendition",
    "/RichMedia",
    "/SubmitForm",
    "/XFA",
}


class RejectCode(StrEnum):
    """The web app has a translated, actionable message for each of these."""

    UNSUPPORTED_TYPE = "UNSUPPORTED_TYPE"  # not a JPEG, PNG or PDF. A selfie can't be a PDF
    UNREADABLE = "UNREADABLE"  # damaged, blank, tiny or far too many pixels
    TOO_MANY_PAGES = "TOO_MANY_PAGES"  # more than 10
    PASSWORD_PROTECTED = "PASSWORD_PROTECTED"  # noqa: S105
    ACTIVE_CONTENT = "ACTIVE_CONTENT"  # a PDF with scripts, actions or attached files
    BLURRED = "BLURRED"
    POOR_LIGHT = "POOR_LIGHT"
    NO_FACE = "NO_FACE"  # selfie only
    MULTIPLE_FACES = "MULTIPLE_FACES"  # selfie only


class Rejected(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = RejectCode(code)


@dataclass(frozen=True)
class CleanFile:
    data: bytes
    mime: str
    picture: bytes | None  # the image itself, or the largest scan in a PDF

    @property
    def suffix(self) -> str:
        return self.mime.rsplit("/", 1)[1]


def clean_file(data: bytes, *, allow_pdf: bool = True, check_quality: bool = True) -> CleanFile:
    kind = next((name for sign, name in SIGNATURES.items() if data.startswith(sign)), None)
    if kind is None or (kind == "PDF" and not allow_pdf):
        raise Rejected(RejectCode.UNSUPPORTED_TYPE)
    try:
        clean = _clean_pdf(data) if kind == "PDF" else _clean_image(data, kind)
    except Rejected:
        raise
    except Exception:  # hostile bytes can raise almost anything inside a parser
        raise Rejected(RejectCode.UNREADABLE) from None
    if check_quality and clean.picture and (issue := quality_issue(clean.picture)):
        raise Rejected(issue)
    return clean


def _clean_image(data: bytes, kind: str) -> CleanFile:
    with Image.open(BytesIO(data), formats=[kind]) as image:
        ImageOps.exif_transpose(image, in_place=True)
        redrawn = image.convert("RGB")
    redrawn.info.clear()
    if min(redrawn.size) < limits().quality.min_side_px:
        raise Rejected(RejectCode.UNREADABLE)
    clean = _encode(redrawn, kind)
    return CleanFile(clean, f"image/{kind.lower()}", clean)


def _encode(image: Image.Image, kind: str) -> bytes:
    out = BytesIO()
    image.save(out, kind, quality=92)
    return out.getvalue()


def _clean_pdf(data: bytes) -> CleanFile:
    with apply_configuration(**PDF_LIMITS):
        reader = PdfReader(BytesIO(data))
        if reader.is_encrypted:
            raise Rejected(RejectCode.PASSWORD_PROTECTED)
        if len(reader.pages) > MAX_PAGES:
            raise Rejected(RejectCode.TOO_MANY_PAGES)
        if _has_active_content(reader):
            raise Rejected(RejectCode.ACTIVE_CONTENT)
        picture = largest_picture(reader)
        if picture is None and not any(page.extract_text().strip() for page in reader.pages):
            raise Rejected(RejectCode.UNREADABLE)
        out = BytesIO()
        PdfWriter(clone_from=reader).write(out)
    return CleanFile(out.getvalue(), "application/pdf", picture)


def _has_active_content(reader: PdfReader) -> bool:
    """Walk every object that the document can reach."""
    queue: list[Any] = [reader.root_object]
    seen: set[tuple[int, int]] = set()
    visited = 0
    while queue:
        item = queue.pop()
        if isinstance(item, IndirectObject):
            if (item.idnum, item.generation) in seen:
                continue
            seen.add((item.idnum, item.generation))
            item = item.get_object()
        visited += 1
        if visited > MAX_PDF_OBJECTS:
            raise Rejected(RejectCode.UNREADABLE)
        if isinstance(item, DictionaryObject):
            values = [item.raw_get(key) for key in item]
            if ACTIVE.intersection([*item, *(v for v in values if isinstance(v, str))]):
                return True
            queue += values
        elif isinstance(item, ArrayObject):
            queue += list(item)
    return False


def largest_picture(reader: PdfReader) -> bytes | None:
    """The biggest scan in the file, as a clean image."""
    best: Image.Image | None = None
    for page in reader.pages:
        for found in islice(page.images, MAX_IMAGES_PER_PAGE):
            image = found.image
            if (
                image is not None
                and min(image.size) >= SCAN_MIN_SIDE
                and (best is None or image.width * image.height > best.width * best.height)
            ):
                best = image
    return _encode(best.convert("RGB"), "JPEG") if best else None
