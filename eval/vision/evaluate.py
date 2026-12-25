"""Measure liveness and face match on your own captures (SDD 16.4). See README.md.

cd apps/api
uv run --extra vision python ../../eval/vision/evaluate.py ../../eval/vision/local
"""

import argparse
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.core.interfaces import FaceProvider, LivenessProvider  # noqa: E402
from app.providers import vision  # noqa: E402
from app.verification.files import Rejected, clean_file  # noqa: E402

KINDS = ("live", "printed", "replay")
IMAGES = {".jpg", ".jpeg", ".png"}
type Captures = dict[tuple[str, str], list[list[Path]]]


@dataclass(frozen=True)
class Answer:
    """What the models said about one capture. An `issue` means "take another picture"."""

    liveness: str
    face: str | None = None
    issue: str | None = None


@dataclass(frozen=True)
class Row:
    captures: int
    unusable: int
    false_accepts: int
    false_rejects: int
    reviews: int
    face_compared: int
    face_false_rejects: int


def tally(kind: str, answers: list[Answer]) -> Row:
    usable = [a for a in answers if a.issue is None]
    live = kind == "live"
    faces = [a.face for a in usable if a.face is not None]
    return Row(
        captures=len(answers),
        unusable=len(answers) - len(usable),
        false_accepts=0 if live else sum(a.liveness == "LIKELY_LIVE" for a in usable),
        false_rejects=sum(a.liveness == "LIKELY_SPOOF" for a in usable) if live else 0,
        reviews=sum(a.liveness == "REVIEW" for a in usable),
        face_compared=len(faces),
        face_false_rejects=faces.count("NO_MATCH"),
    )


def find_captures(folder: Path) -> Captures:
    """<kind>/<condition>/<file or folder of frames>."""
    found: Captures = {}
    for kind in KINDS:
        for condition in sorted(p for p in (folder / kind).glob("*") if p.is_dir()):
            captures = []
            for item in sorted(condition.iterdir()):
                files = sorted(item.iterdir()) if item.is_dir() else [item]
                if frames := [f for f in files if f.suffix.lower() in IMAGES]:
                    captures.append(frames)
            if captures:
                found[kind, condition.name] = captures
    return found


def judge(
    kind: str,
    frames: list[Path],
    liveness: LivenessProvider,
    face: FaceProvider | None,
    reference: bytes | None,
) -> Answer:
    """The same steps as an upload: only the first picture must pass the quality check."""
    try:
        pictures = [
            clean_file(path.read_bytes(), allow_pdf=False, check_quality=index == 0).data
            for index, path in enumerate(frames)
        ]
    except Rejected as error:
        return Answer("REVIEW", issue=error.code.value)
    result = liveness.score(pictures)
    matched = None
    if kind == "live" and face and reference:
        matched = face.match(pictures[0], reference).result.value
    return Answer(result.result.value, matched, result.quality_issue)


def run(folder: Path, liveness: LivenessProvider, face: FaceProvider | None) -> str:
    found = find_captures(folder)
    if not found:
        raise SystemExit(f"No captures in {folder}. README.md shows the layout.")
    photo = next((p for p in folder.glob("reference.*") if p.suffix.lower() in IMAGES), None)
    reference = clean_file(photo.read_bytes(), allow_pdf=False).data if photo else None
    sample = clean_file(next(iter(found.values()))[0][0].read_bytes(), check_quality=False).data
    models = [liveness.score([sample]).model_version]
    if face and reference:
        models.append(face.match(sample, reference).model_version)
    limits = vision.limits()
    lines = [
        "# Face and liveness evaluation",
        "",
        f"Run on {date.today().isoformat()} with {' and '.join(models)}.",
        "",
        "> A small personal test. It is not evidence of production accuracy.",
        "",
        "| Capture | Condition | Captures | Unusable | False accepts | False rejects |"
        " Sent to review | Face match: wrong refusals |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for (kind, condition), captures in found.items():
        row = tally(kind, [judge(kind, c, liveness, face, reference) for c in captures])
        faces = f"{row.face_false_rejects} of {row.face_compared}" if row.face_compared else "-"
        lines.append(
            f"| {kind} | {condition} | {row.captures} | {row.unusable} | {row.false_accepts} |"
            f" {row.false_rejects} | {row.reviews} | {faces} |"
        )
    state = "calibrated" if limits.calibrated else "uncalibrated"
    return "\n".join(
        [
            *lines,
            "",
            f"Thresholds ({state}): live from {limits.liveness.live}, spoof below"
            f" {limits.liveness.spoof}, face match from {limits.face_match.match}, review from"
            f" {limits.face_match.review}.",
            "",
            "Not measured: whether another person's face would wrongly match.",
            "",
        ]
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path, help="write the report here as well")
    args = parser.parse_args()
    has_reference = any(args.folder.glob("reference.*"))
    face = vision.InsightFaceMatcher() if has_reference else None
    report = run(args.folder, vision.MiniFasNetLiveness(), face)
    print(report)
    if args.out:
        args.out.write_text(report, "utf-8")


if __name__ == "__main__":
    main()
