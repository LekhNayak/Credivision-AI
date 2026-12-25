"""LiveKit webhooks: signature, recording hash and lost calls (SDD 15.2, KYC-07, KYC-08)."""

import base64
import hashlib

import pytest
from google.protobuf.json_format import MessageToJson
from livekit import api
from livekit.protocol import models
from pydantic import SecretStr

from app.core.config import get_settings
from app.core.models import KycSession
from tests.conftest import Client
from tests.test_kyc import (  # noqa: F401
    captured,
    complete,
    join,
    officer,
    queued,
    row,
    started,
)
from tests.test_staff import error

KEY, SECRET = "devkey", "webhook-secret-for-tests-0123456789"


@pytest.fixture(autouse=True)
def _livekit_keys(monkeypatch):
    monkeypatch.setattr(get_settings(), "livekit_api_key", KEY)
    monkeypatch.setattr(get_settings(), "livekit_api_secret", SecretStr(SECRET))


def send(event: api.WebhookEvent, secret: str = SECRET, changed: str = ""):
    body = MessageToJson(event)
    digest = base64.b64encode(hashlib.sha256(body.encode()).digest()).decode()
    token = api.AccessToken(KEY, secret).with_sha256(digest).to_jwt()
    return Client().post(
        "/webhooks/livekit", content=body + changed, headers={"Authorization": token}
    )


@pytest.fixture
def call(db, officer, queued) -> KycSession:  # noqa: F811
    session = started(officer, queued)
    assert join(queued).status_code == 200
    return row(db, session)


def left(room: str, reason: int, identity: str = "applicant-1") -> api.WebhookEvent:
    return api.WebhookEvent(
        event="participant_left",
        room=models.Room(name=room),
        participant=models.ParticipantInfo(identity=identity, disconnect_reason=reason),
    )


def finished(egress_id: str, status: int) -> api.WebhookEvent:
    info = api.EgressInfo(egress_id=egress_id, status=status)
    return api.WebhookEvent(event="egress_ended", egress_info=info)


@pytest.mark.parametrize("trick", [{"secret": "x" * 36}, {"changed": " "}])
def test_section_15_2_a_webhook_with_a_bad_signature_is_refused(db, call, trick):
    gone = left(call.room_name, models.DisconnectReason.CONNECTION_TIMEOUT)
    assert send(gone, **trick).status_code == 401
    db.refresh(call)
    assert call.status == "IN_CALL"


def test_section_15_2_without_livekit_keys_the_webhook_is_off(monkeypatch):
    monkeypatch.setattr(get_settings(), "livekit_api_key", None)
    assert send(api.WebhookEvent(event="room_started")).status_code == 503


def test_KYC_07_the_finished_file_is_hashed_once(db, call, providers):
    call.recording_sha256 = None  # as with a real recorder, which finishes later
    call.egress_id = "EG_real"
    db.commit()
    providers.storage.put(call.recording_key, b"the whole call", "video/mp4")
    ended = finished("EG_real", api.EgressStatus.EGRESS_COMPLETE)
    assert [send(ended).status_code, send(ended).status_code] == [200, 200]
    db.refresh(call)
    assert call.recording_sha256 == hashlib.sha256(b"the whole call").hexdigest()


def test_KYC_08_a_lost_applicant_drops_the_call(db, call):
    gone = left(call.room_name, models.DisconnectReason.CONNECTION_TIMEOUT)
    assert send(gone).status_code == 200
    db.refresh(call)
    assert call.status == "DROPPED"


def test_KYC_08_a_second_tab_of_the_applicant_does_not_drop_the_call(db, call):
    replaced = left(call.room_name, models.DisconnectReason.DUPLICATE_IDENTITY)
    assert send(replaced).status_code == 200
    db.refresh(call)
    assert call.status == "IN_CALL"


@pytest.mark.parametrize("status", ["EGRESS_ABORTED", "EGRESS_FAILED"])
def test_KYC_07_a_recording_that_failed_is_not_left_in_progress(db, officer, queued, status):  # noqa: F811
    session = started(officer, queued)
    join(queued)
    call = row(db, session)
    call.recording_sha256, call.egress_id = None, "EG_broken"
    db.commit()
    assert send(finished("EG_broken", api.EgressStatus.Value(status))).status_code == 200
    view = officer.get(f"/staff/kyc-sessions/{session['id']}").json()
    assert view["recording"]["status"] == "NOT_RECORDED"
    captured(officer, session)
    refused = complete(officer, session)
    assert refused.json()["error"]["details"]["missing"] == ["RECORDING"]


def test_AUD_03_a_call_whose_recording_failed_later_can_only_be_returned(
    db,
    staff,
    officer,  # noqa: F811
    queued,  # noqa: F811
):
    session = started(officer, queued)
    join(queued)
    captured(officer, session)
    call = row(db, session)
    call.egress_id = "EG_late"
    db.commit()
    assert complete(officer, session).status_code == 200
    call = row(db, session)
    call.recording_sha256 = None  # a real recorder reports after the call has ended
    db.commit()
    assert send(finished("EG_late", api.EgressStatus.EGRESS_ABORTED)).status_code == 200
    auditor, case = staff("AUDITOR"), f"/staff/applications/{queued.application.id}/audit-review"
    passed = auditor.post(case, json={"outcome": "PASS", "reason_codes": ["SESSION_ACCEPTED"]})
    assert error(passed) == (409, "RECORDING_MISSING")
    returned = auditor.post(
        case,
        json={"outcome": "RETURN", "reason_codes": ["RECORDING_UNCLEAR"], "notes": "No recording"},
    )
    assert returned.json()["state"] == "KYC_QUEUED"
