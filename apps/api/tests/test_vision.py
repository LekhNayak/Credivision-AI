"""Face match and liveness in the upload flow (SDD 8.3). No model, camera or key is needed."""

import json
from io import BytesIO

import pytest
from PIL import Image, ImageFilter
from sqlalchemy import select, text

from app.core import enums as e
from app.core import models as m
from app.core.interfaces import CheckResults, FaceMatchResult, LivenessResult
from app.verification import synthetic
from tests.test_documents import CARD, LETTER, SELFIE, empty_storage, jpeg, stored_files, upload
from tests.test_verification import Case, audit
from tests.test_verification import open_case as _open_case


class Spy:
    """Stands in for a model and remembers what it was shown."""

    def __init__(self, result=None, error: Exception | None = None) -> None:
        self.result, self.error, self.seen = result, error, []

    def _answer(self, *images):
        self.seen.append(images)
        if self.error:
            raise self.error
        return self.result

    def match(self, a, b):
        return self._answer(a, b)

    def score(self, frames):
        return self._answer(*frames)


def face(result="MATCH", score=0.71, issue=None) -> FaceMatchResult:
    return FaceMatchResult(
        result=result, score=score, model_version="test-face", quality_issue=issue
    )


def live(result="LIKELY_LIVE", score=0.93, issue=None) -> LivenessResult:
    return LivenessResult(
        result=result, score=score, model_version="test-live", quality_issue=issue
    )


def checks(db, case: Case) -> dict[str, m.Check]:
    db.expire_all()
    rows = db.scalars(
        select(m.Check)
        .where(m.Check.application_id == case.application.id)
        .order_by(m.Check.created_at)
    )
    return {row.type.value: row for row in rows}


def frame(colour: str) -> bytes:
    image = Image.open(BytesIO(SELFIE)).convert("RGB")
    image.paste(colour, (0, 600, 720, 720))
    return jpeg(image)


FRAMES = [frame(c) for c in ("red", "green", "blue")]


@pytest.fixture
def case(staff, db) -> Case:
    empty_storage()
    return _open_case(staff, db, e.State.DOCUMENTS)


@pytest.fixture
def models(providers):
    providers.face, providers.liveness = Spy(face()), Spy(live())
    return providers


# --- Results ---------------------------------------------------------------------------------


def test_FAC_01_the_selfie_is_compared_with_the_pan_photo(case, db, models):
    upload(case.client, "PAN_CARD", CARD)
    assert models.face.seen == []
    assert upload(case.client, "SELFIE", SELFIE).json()["status"] == "ACCEPTED"
    check = checks(db, case)["FACE_MATCH"]
    assert (check.status, check.subject_role) == ("OK", "APPLICANT")
    assert check.result_json == {
        "result": "MATCH",
        "score": 0.71,
        "model_version": "test-face",
        "calibrated": False,
        "quality_issue": None,
        "simulated": False,
    }
    [(selfie, card)] = models.face.seen
    assert (Image.open(BytesIO(selfie)).size, Image.open(BytesIO(card)).size) == (
        (720, 720),
        (1000, 630),
    )


def test_FAC_01_a_pan_card_after_the_selfie_is_compared_too(case, db, models):
    upload(case.client, "SELFIE", SELFIE)
    assert set(checks(db, case)) == {"LIVENESS"}
    upload(case.client, "PAN_CARD", CARD)
    assert set(checks(db, case)) == {"LIVENESS", "FACE_MATCH"}
    [(selfie, card)] = models.face.seen
    assert Image.open(BytesIO(selfie)).size == (720, 720)
    assert Image.open(BytesIO(card)).size == (1000, 630)


def test_FAC_01_the_photo_is_found_inside_a_pdf_card(case, db, models):
    pdf = synthetic.pan_card("Asha Rao", "2004-05-14", "ABCZE1234F", "PDF")
    upload(case.client, "PAN_CARD", pdf)
    upload(case.client, "SELFIE", SELFIE)
    [(_, card)] = models.face.seen
    assert Image.open(BytesIO(card)).size == (1000, 630)


def text_card() -> bytes:
    from fpdf import FPDF

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", size=14)
    pdf.cell(text="FICTIONAL card without a photo")
    return bytes(pdf.output())


def test_FAC_01_a_card_without_a_picture_goes_to_the_officer(case, db, models):
    upload(case.client, "PAN_CARD", text_card())
    assert upload(case.client, "SELFIE", SELFIE).json()["status"] == "ACCEPTED"
    check = checks(db, case)["FACE_MATCH"]
    assert (check.status, check.result_json["reason"]) == ("REVIEW", "NO_DOCUMENT_PHOTO")
    assert models.face.seen == []


@pytest.mark.parametrize(
    ("result", "status"), [("MATCH", "OK"), ("REVIEW", "REVIEW"), ("NO_MATCH", "MISMATCH")]
)
def test_FAC_01_each_result_has_a_check_status(case, db, models, result, status):
    models.face = Spy(face(result, 0.1))
    upload(case.client, "PAN_CARD", CARD)
    assert upload(case.client, "SELFIE", SELFIE).json()["status"] == "ACCEPTED"
    assert checks(db, case)["FACE_MATCH"].status == status


def test_FAC_02_liveness_uses_the_selfie_and_the_extra_frames(case, db, models):
    r = upload(case.client, "SELFIE", SELFIE, frames=FRAMES)
    assert r.json()["status"] == "ACCEPTED", r.text
    [frames] = models.liveness.seen
    assert len(frames) == 4
    check = checks(db, case)["LIVENESS"]
    assert (check.status, check.result_json["result"]) == ("OK", "LIKELY_LIVE")
    assert (check.result_json["score"], check.result_json["calibrated"]) == (0.93, False)


@pytest.mark.parametrize("result", ["REVIEW", "LIKELY_SPOOF"])
def test_FAC_02_a_doubtful_result_still_accepts_the_selfie(case, db, models, result):
    models.liveness = Spy(live(result, 0.2))
    assert upload(case.client, "SELFIE", SELFIE).json()["status"] == "ACCEPTED"
    check = checks(db, case)["LIVENESS"]
    assert (check.status, check.result_json["result"]) == ("REVIEW", result)


def test_FAC_02_checks_are_audited_without_scores(case, db, models):
    upload(case.client, "SELFIE", SELFIE)
    [event] = audit(db, case.application, e.AuditEventType.CHECK_COMPLETED)
    assert event == {
        "check_id": str(checks(db, case)["LIVENESS"].id),
        "type": "LIVENESS",
        "role": "APPLICANT",
        "status": "OK",
    }


def test_MOC_01_the_fake_models_are_labelled_simulated(case, db):
    upload(case.client, "PAN_CARD", CARD)
    upload(case.client, "SELFIE", SELFIE)
    for kind in ("FACE_MATCH", "LIVENESS"):
        assert checks(db, case)[kind].result_json["simulated"] is True


# --- Signals only ----------------------------------------------------------------------------


def test_FAC_03_bad_results_change_no_state_or_flag(case, db, models):
    models.face, models.liveness = Spy(face("NO_MATCH", -0.4)), Spy(live("LIKELY_SPOOF", 0.01))
    before = (case.application.state, list(case.application.flags))
    upload(case.client, "PAN_CARD", CARD)
    upload(case.client, "ADMISSION_LETTER", LETTER)
    upload(case.client, "SELFIE", SELFIE)
    db.expire_all()
    assert (case.application.state, list(case.application.flags)) == before
    assert case.client.post("/me/documents/submit").status_code == 200


def test_FAC_03_the_decision_input_has_no_face_data():
    assert not [f for f in CheckResults.model_fields if "face" in f or "live" in f]


def test_FAC_05_no_gesture_or_extra_frame_is_needed(case, models):
    assert upload(case.client, "SELFIE", SELFIE).json()["status"] == "ACCEPTED"


# --- Retry guidance --------------------------------------------------------------------------


@pytest.mark.parametrize("issue", ["NO_FACE", "MULTIPLE_FACES", "POOR_LIGHT", "BLURRED"])
@pytest.mark.parametrize("source", ["liveness", "face"])
def test_FAC_06_a_poor_selfie_asks_for_a_retry_and_flags_nothing(case, db, models, issue, source):
    if source == "liveness":
        models.liveness = Spy(live("REVIEW", 0, issue))
    else:
        models.face = Spy(face("REVIEW", 0, issue))
    upload(case.client, "PAN_CARD", CARD)
    r = upload(case.client, "SELFIE", SELFIE)
    assert (r.status_code, r.json()["status"], r.json()["reject_code"]) == (201, "REJECTED", issue)
    assert checks(db, case) == {}
    assert case.application.flags == []
    assert len(stored_files()) == 1  # the PAN card


def test_FAC_06_a_dark_selfie_is_caught_before_any_model_runs(case, models):
    from PIL import ImageEnhance

    dark = jpeg(ImageEnhance.Brightness(Image.open(BytesIO(SELFIE)).convert("RGB")).enhance(0.1))
    assert upload(case.client, "SELFIE", dark).json()["reject_code"] == "POOR_LIGHT"
    assert models.liveness.seen == []


def test_FAC_06_an_issue_found_later_never_rejects_the_pan_card(case, db, models):
    upload(case.client, "SELFIE", SELFIE)
    models.face = Spy(face("REVIEW", 0, "NO_FACE"))
    assert upload(case.client, "PAN_CARD", CARD).json()["status"] == "ACCEPTED"
    assert checks(db, case)["FACE_MATCH"].status == "REVIEW"


def test_FAC_02_a_model_failure_never_blocks_the_applicant(case, db, models):
    models.face, models.liveness = Spy(error=RuntimeError("x")), Spy(error=RuntimeError("x"))
    upload(case.client, "PAN_CARD", CARD)
    assert upload(case.client, "SELFIE", SELFIE).json()["status"] == "ACCEPTED"
    assert {c.status for c in checks(db, case).values()} == {"UNAVAILABLE"}


# --- Consent and storage ---------------------------------------------------------------------


@pytest.mark.parametrize("selfie_first", [True, False])
def test_CON_03_without_face_consent_no_model_runs(staff, db, models, selfie_first):
    empty_storage()
    case = _open_case(staff, db, e.State.DOCUMENTS, refuse=["FACE_CHECK"])
    files = [("SELFIE", SELFIE), ("PAN_CARD", CARD)]
    for kind, data in files if selfie_first else files[::-1]:
        assert upload(case.client, kind, data).json()["status"] == "ACCEPTED"
    rows = checks(db, case)
    assert {kind: row.status for kind, row in rows.items()} == {
        "FACE_MATCH": "NOT_RUN",
        "LIVENESS": "NOT_RUN",
    }
    assert rows["LIVENESS"].result_json["reason"] == "NO_CONSENT"
    assert models.face.seen == models.liveness.seen == []


def test_CON_03_no_consent_wins_over_a_card_without_a_photo(staff, db, models):
    empty_storage()
    case = _open_case(staff, db, e.State.DOCUMENTS, refuse=["FACE_CHECK"])
    upload(case.client, "PAN_CARD", text_card())
    upload(case.client, "SELFIE", SELFIE)
    assert checks(db, case)["FACE_MATCH"].status == "NOT_RUN"


def test_FAC_05_an_officer_can_take_over_when_a_selfie_never_works(case, db, models):
    """Withdrawing face consent skips the models and marks the case for an officer."""
    models.liveness = Spy(live("REVIEW", 0, "NO_FACE"))
    assert upload(case.client, "SELFIE", SELFIE).json()["reject_code"] == "NO_FACE"
    items = case.client.get("/me/consents").json()["items"]
    [consent_id] = [i["id"] for i in items if i["purpose"] == "FACE_CHECK"]
    assert case.client.post(f"/me/consents/{consent_id}/withdraw").status_code == 200
    assert upload(case.client, "SELFIE", SELFIE).json()["status"] == "ACCEPTED"
    db.expire_all()
    assert case.application.flags == ["OFFICER_HANDLING"]
    assert checks(db, case)["LIVENESS"].status == "NOT_RUN"


def test_section_14_3_scoring_frames_are_not_kept(case, db, models):
    upload(case.client, "SELFIE", SELFIE, frames=FRAMES)
    [only] = stored_files()
    row = db.scalars(select(m.Document)).one()
    assert only.replace("\\", "/") == row.storage_key


def test_section_5_no_embedding_is_stored_anywhere(case, db, models):
    upload(case.client, "PAN_CARD", CARD)
    upload(case.client, "SELFIE", SELFIE, frames=FRAMES)
    for row in checks(db, case).values():
        assert set(row.result_json) == {
            "result",
            "score",
            "model_version",
            "calibrated",
            "quality_issue",
            "simulated",
        }
    for model in (FaceMatchResult, LivenessResult):
        assert not any("embed" in name or "vector" in name for name in model.model_fields)
    for name, table in m.Base.metadata.tables.items():
        assert not [c for c in table.columns if "embed" in c.name or "vector" in c.name], name
        for (value,) in db.execute(text(f'SELECT row_to_json(t) FROM "{name}" t')):
            # An embedding is a list of hundreds of numbers. Nothing stored comes close.
            assert not _long_number_list(value), name


def _long_number_list(value) -> bool:
    if isinstance(value, dict):
        return any(_long_number_list(v) for v in value.values())
    if isinstance(value, list):
        return len(value) > 32 and all(isinstance(v, int | float) for v in value)
    return False


# --- Frames as input -------------------------------------------------------------------------


def test_FAC_02_a_blurred_extra_frame_is_fine_but_a_broken_one_is_not(case, models):
    blurred = jpeg(Image.open(BytesIO(SELFIE)).filter(ImageFilter.GaussianBlur(8)))
    assert upload(case.client, "SELFIE", SELFIE, frames=[blurred]).json()["status"] == "ACCEPTED"
    r = upload(case.client, "SELFIE", SELFIE, frames=[b"\xff\xd8\xff nope"])
    assert r.json()["reject_code"] == "UNREADABLE"


@pytest.mark.parametrize(("kind", "count"), [("SELFIE", 9), ("PAN_CARD", 1)])
def test_FAC_02_extra_frames_are_limited_and_only_for_a_selfie(case, models, kind, count):
    r = upload(case.client, kind, CARD, frames=FRAMES[:1] * count)
    assert (r.status_code, r.json()["error"]["details"]) == (422, {"field": "frames"})


def test_SEC_04_no_scores_or_names_reach_the_logs(case, models, caplog):
    from app.core.logs import JsonFormatter

    models.face = Spy(error=RuntimeError("Asha Rao looks like 0.71"))
    upload(case.client, "PAN_CARD", CARD, name="asha.png")
    upload(case.client, "SELFIE", SELFIE)
    lines = [JsonFormatter().format(r) for r in caplog.records if r.name.startswith("app")]
    assert any("face check failed" in line for line in lines)
    assert not any("asha" in json.dumps(line).lower() for line in lines)
