"""Uploads, extraction and submission (SDD 8.2). Attacks are in test_documents_attacks.py."""

import base64
import hashlib
import json
from io import BytesIO

import pytest
from PIL import Image, ImageEnhance, ImageFilter
from sqlalchemy import select

from app.core import enums as e
from app.core import models as m
from app.core.config import get_settings
from app.core.crypto import decrypt
from app.core.interfaces import DocumentResult
from app.verification import synthetic
from tests.test_entry import COAPPLICANT, CONTACT
from tests.test_verification import (
    COAPPLICANT_CONTACT,
    Case,
    answer,
    audit,
    confirm,
    join_coapplicant,
    open_case,
)

CARD = synthetic.pan_card("Asha Rao", "2004-05-14", CONTACT["pan"])
LETTER = synthetic.admission_letter(
    "Asha Rao", "Sahyadri Institute of Technology", "M.Tech Computer Science", 80_000_000
)
SELFIE = synthetic.selfie()
CO_CARD = synthetic.pan_card("Ravi Rao", "1972-03-09", COAPPLICANT_CONTACT["pan"])


def upload(client, kind: str, data: bytes, name="file", frames=(), **kw):
    files = [("file", (name, data, "application/octet-stream"))]
    files += [("frames", (f"{i}.jpg", frame, "image/jpeg")) for i, frame in enumerate(frames)]
    return client.post("/me/documents", data={"type": kind}, files=files, **kw)


def jpeg(image: Image.Image, **kw) -> bytes:
    out = BytesIO()
    image.convert("RGB").save(out, "JPEG", **kw)
    return out.getvalue()


def stored_files() -> list[str]:
    root = get_settings().storage_local_path
    return sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())


def documents(db, case: Case) -> list[m.Document]:
    db.expire_all()
    return list(
        db.scalars(
            select(m.Document)
            .where(m.Document.application_id == case.application.id)
            .order_by(m.Document.created_at)
        )
    )


def ready_case(staff, db, *, refuse=(), scenario="F1", contact=True) -> Case:
    """An applicant who confirmed their answers and now uploads documents."""
    case = open_case(
        staff, db, e.State.CONFIRMING, refuse=refuse, scenario=scenario, contact=contact
    )
    answer(db, case.application)
    assert confirm(case.client).status_code == 200
    db.expire_all()
    return case


def empty_storage() -> None:
    for name in stored_files():
        (get_settings().storage_local_path / name).unlink()


@pytest.fixture
def case(staff, db) -> Case:
    empty_storage()
    return ready_case(staff, db)


# --- Accepting files -------------------------------------------------------------------------


def test_DOC_01_png_jpeg_and_pdf_are_accepted(case, db):
    photo = jpeg(Image.open(BytesIO(CARD)))
    pdf = synthetic.pan_card("Asha Rao", "2004-05-14", CONTACT["pan"], "PDF")
    for data in (CARD, photo, pdf):
        r = upload(case.client, "PAN_CARD", data)
        assert (r.status_code, r.json()["status"], r.json()["reject_code"]) == (
            201,
            "ACCEPTED",
            None,
        ), r.text
    assert [d.mime for d in documents(db, case)] == ["image/png", "image/jpeg", "application/pdf"]


def test_DOC_02_files_get_random_keys_and_a_server_side_hash(case, db, providers):
    upload(case.client, "PAN_CARD", CARD, name="asha-rao-pan.png")
    upload(case.client, "PAN_CARD", CARD, name="../../asha-rao-pan.png")
    first, second = documents(db, case)
    assert first.storage_key != second.storage_key
    for row in (first, second):
        assert "asha" not in row.storage_key
        data = providers.storage.get(row.storage_key)
        assert (row.sha256, row.size) == (hashlib.sha256(data).hexdigest(), len(data))
    assert len(stored_files()) == 2


def test_DOC_02_accepted_files_are_audited_without_personal_data(case, db):
    upload(case.client, "PAN_CARD", CARD)
    [row] = documents(db, case)
    assert audit(db, case.application, e.AuditEventType.DOCUMENT_ACCEPTED) == [
        {
            "document_id": str(row.id),
            "type": "PAN_CARD",
            "role": "APPLICANT",
            "sha256": row.sha256,
        }
    ]


def test_DOC_03_stored_images_carry_no_metadata(case, db, providers):
    exif = Image.Exif()
    exif[0x010E] = "GPS 19.07 72.87 secret"
    photo = jpeg(Image.open(BytesIO(CARD)), exif=exif, comment=b"secret comment")
    assert b"secret" in photo
    upload(case.client, "PAN_CARD", photo)
    upload(case.client, "PAN_CARD", CARD)
    for row in documents(db, case):
        data = providers.storage.get(row.storage_key)
        image = Image.open(BytesIO(data))
        assert b"secret" not in data and b"Asha Rao" not in data
        assert not image.getexif() and not {"comment", "exif", "icc_profile"} & set(image.info)


def test_DOC_03_a_rotated_photo_is_turned_upright_before_its_metadata_goes(case, db, providers):
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90 degrees to view"
    upload(case.client, "PAN_CARD", jpeg(Image.open(BytesIO(CARD)), exif=exif))
    [row] = documents(db, case)
    assert Image.open(BytesIO(providers.storage.get(row.storage_key))).size == (630, 1000)


# --- Rejecting files -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("change", "code"),
    [
        (lambda im: im.filter(ImageFilter.GaussianBlur(6)), "BLURRED"),
        (lambda im: ImageEnhance.Brightness(im).enhance(0.08), "POOR_LIGHT"),
        (lambda im: Image.new("RGB", (900, 600), "white"), "BLURRED"),
        (lambda im: im.resize((160, 100)), "UNREADABLE"),
    ],
    ids=["blur", "dark", "blank", "tiny"],
)
def test_DOC_04_bad_photos_get_a_specific_code_and_are_not_kept(case, db, change, code):
    r = upload(case.client, "PAN_CARD", jpeg(change(Image.open(BytesIO(CARD)))))
    assert (r.status_code, r.json()["status"], r.json()["reject_code"]) == (201, "REJECTED", code)
    [row] = documents(db, case)
    assert (row.storage_key, row.extracted_json) == (None, {})
    assert stored_files() == []
    assert audit(db, case.application, e.AuditEventType.DOCUMENT_REJECTED) == [
        {
            "document_id": str(row.id),
            "type": "PAN_CARD",
            "role": "APPLICANT",
            "reject_code": code,
        }
    ]
    assert audit(db, case.application, e.AuditEventType.DOCUMENT_ACCEPTED) == []


def test_DOC_04_a_blurred_scan_inside_a_pdf_is_rejected_too(case):
    out = BytesIO()
    Image.open(BytesIO(CARD)).filter(ImageFilter.GaussianBlur(6)).save(out, "PDF")
    assert upload(case.client, "PAN_CARD", out.getvalue()).json()["reject_code"] == "BLURRED"


def test_DOC_04_a_blank_pdf_is_unreadable(case):
    from pypdf import PdfWriter

    writer, out = PdfWriter(), BytesIO()
    writer.add_blank_page(595, 842)
    writer.write(out)
    r = upload(case.client, "ADMISSION_LETTER", out.getvalue())
    assert r.json()["reject_code"] == "UNREADABLE"


def test_DOC_04_a_reader_that_cannot_read_the_file_rejects_it(case, providers):
    unreadable = DocumentResult(readable=False, reader_version="test")
    providers.documents.results = {e.DocumentType.PAN_CARD: unreadable}
    assert upload(case.client, "PAN_CARD", CARD).json()["reject_code"] == "UNREADABLE"


def test_DOC_04_a_text_pdf_needs_no_picture(case):
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(text="FICTIONAL admission letter for Asha Rao")
    r = upload(case.client, "ADMISSION_LETTER", bytes(pdf.output()))
    assert r.json()["status"] == "ACCEPTED", r.text


# --- Reading ---------------------------------------------------------------------------------


def test_section_8_2_the_facts_in_a_synthetic_file_are_extracted(case, db):
    upload(case.client, "PAN_CARD", CARD)
    upload(case.client, "ADMISSION_LETTER", LETTER)
    card, letter = documents(db, case)
    assert (card.extracted_json["name"], card.extracted_json["dob"]) == ("Asha Rao", "2004-05-14")
    assert letter.extracted_json == {
        "name": "Asha Rao",
        "institution": "Sahyadri Institute of Technology",
        "course": "M.Tech Computer Science",
        "fee_paise": 80_000_000,
        "reader": "fake-reader-1",
    }


def test_SEC_03_the_extracted_pan_is_stored_encrypted(case, db):
    upload(case.client, "PAN_CARD", CARD)
    [row] = documents(db, case)
    assert CONTACT["pan"] not in json.dumps(row.extracted_json)
    assert row.extracted_json["pan_last4"] == CONTACT["pan"][-4:]
    blob = base64.b64decode(row.extracted_json["pan_enc"])
    assert decrypt(blob, "pan") == CONTACT["pan"]


def test_SC_08_a_real_looking_pan_is_never_stored(case, db, providers):
    real = DocumentResult(readable=True, fields={"pan": "ABCPE1234F"}, reader_version="test")
    providers.documents.results = {e.DocumentType.PAN_CARD: real}
    upload(case.client, "PAN_CARD", CARD)
    assert documents(db, case)[0].extracted_json == {"reader": "test"}


def test_section_8_2_a_file_without_facts_is_accepted_with_empty_fields(case, db):
    upload(case.client, "ADMISSION_LETTER", jpeg(Image.open(BytesIO(CARD))))
    assert documents(db, case)[0].extracted_json == {"reader": "fake-reader-1"}


def test_section_8_2_a_failing_reader_never_blocks_the_applicant(case, db, providers):
    class Down:
        def read(self, file, type, mime):
            raise TimeoutError

    providers.documents = Down()
    assert upload(case.client, "PAN_CARD", CARD).json()["status"] == "ACCEPTED"
    assert documents(db, case)[0].extracted_json == {"reader": "unavailable"}


def test_DOC_05_reading_a_document_never_changes_confirmed_answers(case, db):
    other = synthetic.pan_card("Someone Else", "1990-01-01", CONTACT["pan"])
    assert upload(case.client, "PAN_CARD", other).json()["status"] == "ACCEPTED"
    db.expire_all()
    names = db.scalars(select(m.FieldValue).filter_by(field_key="applicant_name")).all()
    assert [n.value_json["value"] for n in names] == ["Asha Rao"]
    assert db.get_one(m.Person, case.person.id).full_name == "Asha Rao"


# --- Who may upload what, and when -----------------------------------------------------------


def test_section_8_2_the_list_shows_what_each_role_needs(case, db):
    upload(case.client, "PAN_CARD", CARD)
    upload(case.client, "ADMISSION_LETTER", b"not a document")
    body = case.client.get("/me/documents").json()
    assert body["required"] == [
        {"type": "PAN_CARD", "accepted": True},
        {"type": "ADMISSION_LETTER", "accepted": False},
        {"type": "SELFIE", "accepted": False},
    ]
    assert [(i["type"], i["status"]) for i in body["items"]] == [
        ("PAN_CARD", "ACCEPTED"),
        ("ADMISSION_LETTER", "REJECTED"),
    ]


def test_SEC_01_a_coapplicant_sees_only_their_own_documents(case, db):
    upload(case.client, "PAN_CARD", CARD)
    other = join_coapplicant(case, db)
    body = other.get("/me/documents").json()
    assert body == {"required": [{"type": "PAN_CARD", "accepted": False}], "items": []}
    assert upload(other, "PAN_CARD", CO_CARD).json()["status"] == "ACCEPTED"
    assert len(case.client.get("/me/documents").json()["items"]) == 1


def test_SEC_01_documents_do_not_cross_applications(case, staff, db):
    upload(case.client, "PAN_CARD", CARD)
    other = ready_case(staff, db)
    body = other.client.get("/me/documents").json()
    assert body["items"] == [] and not any(r["accepted"] for r in body["required"])
    r = other.client.post("/me/documents/submit")
    assert r.json()["error"]["details"]["missing"] == ["PAN_CARD", "ADMISSION_LETTER", "SELFIE"]


@pytest.mark.parametrize("kind", ["KYC_CUSTOMER_PHOTO", "KYC_PAN_IMAGE"])
def test_SEC_01_an_applicant_cannot_upload_officer_evidence(case, kind):
    r = upload(case.client, kind, CARD)
    assert (r.status_code, r.json()["error"]["details"]) == (422, {"field": "type"})


@pytest.mark.parametrize("kind", ["ADMISSION_LETTER", "SELFIE"])
def test_SEC_01_a_coapplicant_can_upload_only_a_pan_card(case, db, kind):
    other = join_coapplicant(case, db)
    assert upload(other, kind, CARD).status_code == 422


@pytest.mark.parametrize("state", [e.State.CONFIRMING, e.State.COAPPLICANT_PENDING, "CHECKING"])
def test_section_3_1_an_applicant_uploads_only_in_documents(case, db, state):
    case.application.state = e.State(state)
    db.commit()
    r = upload(case.client, "PAN_CARD", CARD)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "INVALID_TRANSITION")
    assert stored_files() == []


def test_COA_01_a_coapplicant_uploads_only_after_consent(case, db):
    other = join_coapplicant(case, db, purposes=())
    r = upload(other, "PAN_CARD", CO_CARD)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "CONSENT_REQUIRED")
    assert documents(db, case) == []


def test_SEC_06_uploads_are_rate_limited(case):
    codes = [upload(case.client, "PAN_CARD", b"x").status_code for _ in range(11)]
    assert codes == [201] * 10 + [429]


def test_section_15_1_a_repeated_upload_is_stored_once(case, db):
    """The same bytes and key, as a retrying client sends them."""
    boundary = "----same"
    body = (
        f'--{boundary}\r\nContent-Disposition: form-data; name="type"\r\n\r\nPAN_CARD\r\n'
        f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.png"\r\n'
        "Content-Type: image/png\r\n\r\n"
    ).encode()
    headers = {
        "Idempotency-Key": "upload-once",
        "Content-Type": f"multipart/form-data; boundary={boundary}",
    }
    content = body + CARD + f"\r\n--{boundary}--\r\n".encode()
    first, again = (
        case.client.post("/me/documents", content=content, headers=headers) for _ in range(2)
    )
    assert first.status_code == 201, first.text
    assert first.json() == again.json()
    assert len(documents(db, case)) == len(stored_files()) == 1


# --- Submitting ------------------------------------------------------------------------------


def upload_all(case: Case) -> None:
    for kind, data in (("PAN_CARD", CARD), ("ADMISSION_LETTER", LETTER), ("SELFIE", SELFIE)):
        r = upload(case.client, kind, data)
        assert r.json()["status"] == "ACCEPTED", r.text


def test_section_3_1_submitting_needs_contact_details(staff, db):
    case = ready_case(staff, db, contact=False)
    upload_all(case)
    r = case.client.post("/me/documents/submit")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "CONTACT_REQUIRED")


def test_section_8_2_submitting_needs_every_required_document(case):
    upload(case.client, "PAN_CARD", CARD)
    upload(case.client, "SELFIE", b"nope")
    r = case.client.post("/me/documents/submit")
    assert (r.status_code, r.json()["error"]["code"]) == (409, "DOCUMENTS_REQUIRED")
    assert r.json()["error"]["details"] == {"missing": ["ADMISSION_LETTER", "SELFIE"]}


def test_section_3_1_submitting_moves_to_the_coapplicant(case, db):
    upload_all(case)
    r = case.client.post("/me/documents/submit")
    assert (r.status_code, r.json()["state"], r.json()["next_step"]) == (
        200,
        "COAPPLICANT_PENDING",
        "INVITE_COAPPLICANT",
    )
    late = case.client.post("/me/documents/submit")
    assert (late.status_code, late.json()["error"]["code"]) == (409, "INVALID_TRANSITION")


# --- The income link -------------------------------------------------------------------------


def coapplicant_ready(case: Case, db, refuse=()):
    client = join_coapplicant(case, db, refuse=refuse)
    assert upload(client, "PAN_CARD", CO_CARD).json()["status"] == "ACCEPTED"
    return client


@pytest.mark.parametrize("approved", [True, False])
def test_SC_07_the_income_link_starts_the_checks_and_records_the_answer(case, db, approved):
    client = coapplicant_ready(case, db)
    r = client.post("/me/income-link", json={"approved": approved})
    assert (r.status_code, r.json()["state"]) == (200, "CHECKING")
    assert r.json()["coapplicant_tasks"]["income_link"] is True
    event = audit(db, case.application, e.AuditEventType.STATE_CHANGED)[-1]
    assert event == {
        "event": "COAPPLICANT_COMPLETED",
        "from": "COAPPLICANT_PENDING",
        "to": "CHECKING",
        "income_link_approved": approved,
    }


def test_COA_01_the_income_link_needs_consent_contact_and_a_pan_card(case, db):
    client = join_coapplicant(case, db, purposes=())
    r = client.post("/me/income-link", json={"approved": True})
    assert (r.status_code, r.json()["error"]["code"]) == (403, "CONSENT_REQUIRED")

    from tests.test_entry import consent

    consent(client, COAPPLICANT)
    r = client.post("/me/income-link", json={"approved": True})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "CONTACT_REQUIRED")
    client.put("/me/contact", json=COAPPLICANT_CONTACT)
    r = client.post("/me/income-link", json={"approved": True})
    assert (r.status_code, r.json()["error"]["code"]) == (409, "DOCUMENTS_REQUIRED")
    assert r.json()["error"]["details"] == {"missing": ["PAN_CARD"]}
    db.expire_all()
    assert case.application.state == e.State.COAPPLICANT_PENDING


def test_COA_01_the_applicant_cannot_answer_the_income_link(case, db):
    join_coapplicant(case, db)
    assert case.client.post("/me/income-link", json={"approved": True}).status_code == 403


# --- The generator ---------------------------------------------------------------------------


def test_section_14_1_the_generator_refuses_a_real_looking_pan():
    with pytest.raises(ValueError, match="fourth letter"):
        synthetic.pan_card("Asha Rao", "2004-05-14", "ABCPE1234F")


def test_section_14_1_the_command_writes_files_that_pass_the_checks(case, tmp_path, monkeypatch):
    out = tmp_path / "docs"
    args = ["x", "--name", "Asha Rao", "--institution", "Sahyadri Institute", "--out", str(out)]
    monkeypatch.setattr("sys.argv", args)
    synthetic.main()
    kinds = {
        "pan-card.png": "PAN_CARD",
        "admission-letter.pdf": "ADMISSION_LETTER",
        "selfie.png": "SELFIE",
    }
    assert {p.name for p in out.iterdir()} == set(kinds)
    for name, kind in kinds.items():
        r = upload(case.client, kind, (out / name).read_bytes(), name=name)
        assert r.json()["status"] == "ACCEPTED", (name, r.text)
