"""The arithmetic of eval/vision (SDD 16.4) and the live document check. No model, no network."""

import importlib.util
from pathlib import Path

import pytest

from app.core.interfaces import DocumentResult, FaceMatchResult, LivenessResult, LLMError
from tests.conftest import ROOT
from tests.test_documents import SELFIE


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "eval" / "vision" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


evaluate = _load("evaluate")
live_check = _load("read_documents")


def _answer(live: str, face: str | None = None, issue=None):
    return evaluate.Answer(live, face, issue)


@pytest.mark.parametrize(
    ("kind", "answers", "expected"),
    [
        # A live person called a spoof is a false reject.
        ("live", ["LIKELY_LIVE", "LIKELY_LIVE", "LIKELY_SPOOF", "REVIEW"], (4, 0, 1, 1)),
        # A photo or a screen called live is a false accept.
        ("printed", ["LIKELY_LIVE", "LIKELY_SPOOF", "REVIEW", "REVIEW"], (4, 1, 0, 2)),
        ("replay", ["LIKELY_LIVE", "LIKELY_LIVE"], (2, 2, 0, 0)),
        ("replay", [], (0, 0, 0, 0)),
    ],
)
def test_section_16_4_false_accepts_and_rejects(kind, answers, expected):
    row = evaluate.tally(kind, [_answer(a) for a in answers])
    assert (row.captures, row.false_accepts, row.false_rejects, row.reviews) == expected


def test_section_16_4_unusable_captures_are_counted_apart():
    row = evaluate.tally(
        "live", [_answer("REVIEW", issue="NO_FACE"), _answer("LIKELY_SPOOF"), _answer("REVIEW")]
    )
    assert (row.captures, row.unusable, row.false_rejects, row.reviews) == (3, 1, 1, 1)


def test_section_16_4_face_match_counts_only_wrong_refusals_of_live_captures():
    row = evaluate.tally(
        "live",
        [
            _answer("LIKELY_LIVE", "MATCH"),
            _answer("LIKELY_LIVE", "NO_MATCH"),
            _answer("LIKELY_LIVE", "REVIEW"),
        ],
    )
    assert (row.face_compared, row.face_false_rejects) == (3, 1)


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    for path in (
        "live/bright/a.png",
        "live/bright/b.png",
        "live/dim/c/1.png",
        "live/dim/c/2.png",
        "printed/bright/d.png",
        "replay/dim/e.png",
        "live/bright/notes.txt",
    ):
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / path).write_bytes(SELFIE)
    return tmp_path


def test_section_16_4_captures_are_grouped_by_kind_and_condition(folder):
    found = evaluate.find_captures(folder)
    assert {key: [len(frames) for frames in captures] for key, captures in found.items()} == {
        ("live", "bright"): [1, 1],
        ("live", "dim"): [2],  # one folder of frames is one capture
        ("printed", "bright"): [1],
        ("replay", "dim"): [1],
    }


class Models:
    def score(self, frames):
        return LivenessResult(result="LIKELY_LIVE", score=0.9, model_version="stub-live")

    def match(self, a, b):
        return FaceMatchResult(result="MATCH", score=0.9, model_version="stub-face")


def test_section_16_4_the_report_shows_every_condition_and_its_sample_size(folder):
    (folder / "reference.png").write_bytes(SELFIE)
    report = evaluate.run(folder, Models(), Models())
    assert "| live | bright | 2 | 0 | 0 | 0 | 0 | 0 of 2 |" in report
    assert "| live | dim | 1 | 0 | 0 | 0 | 0 | 0 of 1 |" in report
    assert "| printed | bright | 1 | 0 | 1 | 0 | 0 | - |" in report
    assert "stub-live" in report and "stub-face" in report
    assert "not evidence of production accuracy" in report
    assert "uncalibrated" in report


def test_section_16_4_an_unusable_file_is_reported_not_skipped(folder):
    (folder / "live/bright/broken.png").write_bytes(b"\x89PNG\r\n\x1a\n nope")
    assert "| live | bright | 3 | 1 | 0 | 0 | 0 | - |" in evaluate.run(folder, Models(), None)


def test_section_16_4_an_empty_folder_gives_no_report(tmp_path):
    with pytest.raises(SystemExit, match="No captures"):
        evaluate.run(tmp_path, Models(), None)


def test_section_16_4_the_template_claims_no_result():
    template = (ROOT / "eval/vision/REPORT.md").read_text("utf-8")
    assert "Not run: needs the owner's camera and consent" in template


# --- The live document check -----------------------------------------------------------------


class Reader:
    def __init__(self, change=None, error=False) -> None:
        self.change, self.error = change or {}, error

    def read(self, file, type, mime):
        if self.error:
            raise LLMError("Groq returned 429")
        from app.providers.fakes import embedded_facts

        fields = {**embedded_facts(file, mime), **self.change}
        return DocumentResult(readable=True, fields=fields, reader_version="stub")


def test_section_4_3_the_live_check_passes_only_when_every_value_is_right(capsys):
    assert live_check.check(Reader()) is True
    assert "3 documents, 0 wrong values" in capsys.readouterr().out
    assert live_check.check(Reader({"name": "Someone Else"})) is False
    assert "WRONG name" in capsys.readouterr().out


def test_section_4_3_the_live_check_reports_a_groq_failure(capsys):
    assert live_check.check(Reader(error=True)) is False
    assert "Groq returned 429" in capsys.readouterr().out
