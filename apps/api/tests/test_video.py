"""LiveKit rooms and recordings (VOI-09, KYC-07, CON-05)."""

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from app.core.config import get_settings
from app.core.models import InterviewSession
from app.providers.video import LiveKitVideo
from tests.test_entry import consent, create, open_link


class _Service:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def __getattr__(self, name: str):
        async def call(request):
            self.calls.append(name)
            return type("Info", (), {"egress_id": "EG_1"})()

        return call


class _Client:
    def __init__(self, calls: list[str]) -> None:
        self.room = self.egress = _Service(calls)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_: object) -> None:
        return None


def test_VOI_09_the_room_exists_before_its_recording_starts(monkeypatch):
    settings = get_settings().model_copy(
        update={
            "livekit_url": "ws://localhost:7880",
            "livekit_api_key": "key",
            "livekit_api_secret": SecretStr("s" * 32),
        }
    )
    calls: list[str] = []
    video = LiveKitVideo(settings)
    monkeypatch.setattr(video, "_client", lambda: _Client(calls))
    assert video.start_recording("interview-1", "recordings/a.mp4") == "EG_1"
    assert calls == ["create_room", "start_room_composite_egress"]


@pytest.fixture
def talking(staff):
    client = open_link(create(staff)["link"]["url"])
    consent(client)
    started = client.post("/me/interviews", json={"mode": "VIDEO"})
    assert started.json()["recording"] is True, started.text
    return client


def _withdraw(client, purpose: str):
    items = client.get("/me/consents").json()["items"]
    row = next(i for i in items if i["purpose"] == purpose)
    return client.post(f"/me/consents/{row['id']}/withdraw")


def test_CON_05_withdrawing_recording_consent_stops_the_recording_at_once(talking, db, providers):
    stopped: list[str] = []
    stop = providers.video.stop_recording
    providers.video.stop_recording = lambda egress: (stopped.append(egress), stop(egress))
    assert _withdraw(talking, "VIDEO_RECORDING").status_code == 200
    session = db.scalars(select(InterviewSession)).one()
    assert stopped == [session.egress_id]
    assert session.recording_sha256 is not None


def test_CON_05_a_livekit_problem_never_blocks_a_withdrawal(talking, providers):
    def broken(egress: str) -> None:
        raise ConnectionError("livekit is down")

    providers.video.stop_recording = broken
    response = _withdraw(talking, "VIDEO_RECORDING")
    assert response.status_code == 200
    row = next(i for i in response.json()["items"] if i["purpose"] == "VIDEO_RECORDING")
    assert row["withdrawn_at"] is not None


def test_CON_05_other_withdrawals_leave_the_recording_alone(talking, db):
    _withdraw(talking, "LOCATION")
    assert db.scalars(select(InterviewSession)).one().recording_sha256 is None
