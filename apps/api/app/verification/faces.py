"""Face match and liveness (SDD 8.3). Signals for the officer, never a verdict (FAC-03)."""

import logging
from collections.abc import Callable
from typing import Any, NamedTuple

from sqlalchemy.orm import Session

from app.core.enums import (
    CheckStatus,
    CheckType,
    FaceResult,
    LivenessOutcome,
    PersonRole,
    Purpose,
)
from app.core.interfaces import FaceMatchResult, LivenessResult
from app.core.models import Application
from app.entry.consent import has_consent
from app.providers.registry import Providers
from app.verification.records import record_check

log = logging.getLogger(__name__)
STATUS = {
    FaceResult.MATCH: CheckStatus.OK,
    FaceResult.REVIEW: CheckStatus.REVIEW,
    FaceResult.NO_MATCH: CheckStatus.MISMATCH,
    LivenessOutcome.LIKELY_LIVE: CheckStatus.OK,
    LivenessOutcome.REVIEW: CheckStatus.REVIEW,
    LivenessOutcome.LIKELY_SPOOF: CheckStatus.REVIEW,
}


class Finding(NamedTuple):
    kind: CheckType
    provider: object
    status: CheckStatus
    result: dict[str, Any]

    @property
    def quality_issue(self) -> str | None:
        return self.result.get("quality_issue")

    def save(self, db: Session, application: Application) -> None:
        record_check(
            db,
            application,
            self.kind,
            PersonRole.APPLICANT,
            self.provider,
            self.status,
            self.result,
        )


def check_liveness(
    db: Session, application: Application, frames: list[bytes], providers: Providers
) -> Finding:
    model = providers.liveness
    return _refused(db, application, CheckType.LIVENESS, model) or _run(
        CheckType.LIVENESS, model, lambda: model.score(frames)
    )


def match_faces(
    db: Session,
    application: Application,
    selfie: bytes,
    card_picture: bytes | None,
    providers: Providers,
) -> Finding:
    model = providers.face
    if refused := _refused(db, application, CheckType.FACE_MATCH, model):
        return refused
    if card_picture is None:
        return _without_score(CheckType.FACE_MATCH, model, CheckStatus.REVIEW, "NO_DOCUMENT_PHOTO")
    return _run(CheckType.FACE_MATCH, model, lambda: model.match(selfie, card_picture))


def _refused(
    db: Session, application: Application, kind: CheckType, provider: object
) -> Finding | None:
    if has_consent(db, application.id, Purpose.FACE_CHECK):
        return None
    return _without_score(kind, provider, CheckStatus.NOT_RUN, "NO_CONSENT")


def _without_score(kind: CheckType, provider: object, status: CheckStatus, reason: str) -> Finding:
    result = {"calibrated": False, "simulated": False, "reason": reason}
    return Finding(kind, provider, status, result)


def _run(
    kind: CheckType, provider: object, call: Callable[[], FaceMatchResult | LivenessResult]
) -> Finding:
    try:
        found = call()
    except Exception as error:  # a model problem must not stop the applicant
        log.warning("face check failed", extra={"data": {"error": type(error).__name__}})
        return _without_score(kind, provider, CheckStatus.UNAVAILABLE, "MODEL_ERROR")
    simulated = found.model_version.startswith("fake")
    result = {**found.model_dump(mode="json"), "simulated": simulated}
    return Finding(kind, provider, STATUS[found.result], result)
