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
from tests.test_kyc import join, officer, queued, row, started  # noqa: F401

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
    ended = api.WebhookEvent(event="egress_ended", egress_info=api.EgressInfo(egress_id="EG_real"))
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
