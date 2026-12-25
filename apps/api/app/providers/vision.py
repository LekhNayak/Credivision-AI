"""Vision thresholds, image quality and the real face models (SDD 8.3).

The models load only when the settings ask for them. They need `uv sync --extra vision` and
download their weights on first use. InsightFace's weights are for non-commercial use only.
"""

from functools import cache
from importlib.metadata import version
from itertools import islice
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import yaml
from PIL import Image
from pydantic import BaseModel, ConfigDict
from pypdf import PdfReader

from app.core.enums import FaceResult, LivenessOutcome
from app.core.interfaces import FaceMatchResult, LivenessResult, QualityIssue

CPU = ["CPUExecutionProvider"]
QUALITY_SIDE = 1000
MAX_IMAGES_PER_PAGE = 10
SCAN_MIN_SIDE = 400  # smaller pictures in a PDF are logos, not scans


class _Config(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FaceMatchLimits(_Config):
    match: float
    review: float


class LivenessLimits(_Config):
    live: float
    spoof: float


class QualityLimits(_Config):
    min_side_px: int
    min_brightness: float
    min_sharpness: float


class VisionLimits(_Config):
    calibrated: bool
    face_match: FaceMatchLimits
    liveness: LivenessLimits
    quality: QualityLimits


@cache
def limits() -> VisionLimits:
    path = Path(__file__).with_name("vision.yaml")
    return VisionLimits.model_validate(yaml.safe_load(path.read_text("utf-8")))


def scans(reader: PdfReader) -> list[Image.Image]:
    """The page-sized pictures in a PDF, in page order."""
    found = (
        item.image for page in reader.pages for item in islice(page.images, MAX_IMAGES_PER_PAGE)
    )
    return [image for image in found if image and min(image.size) >= SCAN_MIN_SIDE]


def _pixels(image: bytes, mode: int = cv2.IMREAD_COLOR) -> Any:
    """Decode to the BGR array that OpenCV and both face models expect."""
    return cv2.imdecode(np.frombuffer(image, np.uint8), mode)


def measure(image: bytes) -> tuple[float, float]:
    """Mean brightness and sharpness."""
    grey = _pixels(image, cv2.IMREAD_GRAYSCALE)
    scale = QUALITY_SIDE / max(grey.shape)
    if scale < 1:  # so a large photo and a small one get comparable numbers
        grey = cv2.resize(grey, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    return float(grey.mean()), float(cv2.Laplacian(grey, cv2.CV_64F).var())


def quality_issue(image: bytes) -> QualityIssue | None:
    brightness, sharpness = measure(image)
    if brightness < limits().quality.min_brightness:
        return "POOR_LIGHT"
    return "BLURRED" if sharpness < limits().quality.min_sharpness else None


def _face_count_issue(faces: list[Any]) -> QualityIssue | None:
    if not faces:
        return "NO_FACE"
    return "MULTIPLE_FACES" if len(faces) > 1 else None


def _area(face: Any) -> float:
    left, top, right, bottom = face.bbox[:4]
    return float((right - left) * (bottom - top))


def face_result(score: float) -> FaceResult:
    if score >= limits().face_match.match:
        return FaceResult.MATCH
    return FaceResult.REVIEW if score >= limits().face_match.review else FaceResult.NO_MATCH


def liveness_result(score: float) -> LivenessOutcome:
    if score >= limits().liveness.live:
        return LivenessOutcome.LIKELY_LIVE
    return (
        LivenessOutcome.REVIEW if score >= limits().liveness.spoof else LivenessOutcome.LIKELY_SPOOF
    )


class InsightFaceMatcher:
    """FAC-01. Embeddings live only inside match(): they are never returned or stored."""

    MODEL = "buffalo_l"

    def __init__(self) -> None:
        from insightface.app import FaceAnalysis

        self.app = FaceAnalysis(
            name=self.MODEL, allowed_modules=["detection", "recognition"], providers=CPU
        )
        self.app.prepare(ctx_id=-1)
        self.model_version = f"insightface-{version('insightface')}-{self.MODEL}"

    def match(self, a: bytes, b: bytes) -> FaceMatchResult:
        """`a` is the live selfie and `b` the document. A quality issue is always about `a`."""
        live, document = self.app.get(_pixels(a)), self.app.get(_pixels(b))
        issue = _face_count_issue(live)
        if issue or not document:  # a document without a face is for the officer to look at
            result, score = FaceResult.REVIEW, 0.0
        else:
            photo = max(document, key=_area)
            score = float(np.dot(live[0].normed_embedding, photo.normed_embedding))
            result = face_result(score)
        return FaceMatchResult(
            result=result,
            score=round(score, 4),
            model_version=self.model_version,
            calibrated=limits().calibrated,
            quality_issue=issue,
        )


class MiniFasNetLiveness:
    """FAC-02. A passive check, so it never asks for a gesture (FAC-05)."""

    def __init__(self) -> None:
        from uniface.detection import RetinaFace
        from uniface.spoofing import MiniFASNet

        self.detector = RetinaFace(providers=CPU)
        self.spoofer = MiniFASNet(providers=CPU)
        self.model_version = f"minifasnet-v2-uniface-{version('uniface')}"

    def score(self, frames: list[bytes]) -> LivenessResult:
        """The median over the frames. The first frame is the selfie itself."""
        scores: list[float] = []
        issue: QualityIssue | None = None
        for index, frame in enumerate(frames):
            image = _pixels(frame)
            faces = self.detector.detect(image)
            found = _face_count_issue(faces)
            if found is None:
                verdict = self.spoofer.predict(image, faces[0].bbox)
                scores.append(verdict.confidence if verdict.is_real else 1 - verdict.confidence)
            elif index == 0 or found == "MULTIPLE_FACES":  # a face may leave a later frame
                issue = issue or found
        score = float(np.median(scores)) if scores and not issue else 0.0
        return LivenessResult(
            result=LivenessOutcome.REVIEW if issue else liveness_result(score),
            score=round(score, 4),
            model_version=self.model_version,
            calibrated=limits().calibrated,
            quality_issue=issue,
        )
