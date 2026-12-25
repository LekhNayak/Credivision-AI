"""LiveKit rooms and recording (VOI-01, VOI-09, KYC-07), with a fake for work without a server."""

import asyncio
from datetime import timedelta
from typing import Protocol

from livekit import api

from app.core.config import Settings
from app.core.interfaces import StorageProvider
from app.core.schemas import LiveKitJoin

TOKEN_TTL = timedelta(minutes=15)
FAKE_RECORDING = b"SIMULATED RECORDING: no LiveKit server is configured.\n"


class VideoProvider(Protocol):
    simulated: bool

    def join(self, room_name: str, identity: str, name: str) -> LiveKitJoin:
        """A short-lived token that works for this room only."""
        ...

    def start_recording(self, room_name: str, key: str) -> str:
        """Start recording to a storage key. Returns the egress ID."""
        ...

    def stop_recording(self, egress_id: str) -> None: ...
    def close_room(self, room_name: str) -> None: ...


class FakeVideo:
    simulated = True

    def __init__(self, storage: StorageProvider) -> None:
        self.storage = storage

    def join(self, room_name: str, identity: str, name: str) -> LiveKitJoin:
        return LiveKitJoin(
            url="ws://simulated.invalid",
            token=f"simulated:{identity}",
            room_name=room_name,
            simulated=True,
        )

    def start_recording(self, room_name: str, key: str) -> str:
        self.storage.put(key, FAKE_RECORDING, "text/plain")
        return f"simulated:{key}"

    def stop_recording(self, egress_id: str) -> None:
        return None

    def close_room(self, room_name: str) -> None:
        return None


class LiveKitVideo:
    simulated = False

    def __init__(self, settings: Settings) -> None:
        if not (settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret):
            raise ValueError("LIVEKIT_URL, LIVEKIT_API_KEY and LIVEKIT_API_SECRET go together")
        self.url = settings.livekit_url
        self.key = settings.livekit_api_key
        self.secret = settings.livekit_api_secret.get_secret_value()

    def join(self, room_name: str, identity: str, name: str) -> LiveKitJoin:
        token = (
            api.AccessToken(self.key, self.secret)
            .with_identity(identity)
            .with_name(name)
            .with_ttl(TOKEN_TTL)
            .with_grants(api.VideoGrants(room_join=True, room=room_name))
            .to_jwt()
        )
        return LiveKitJoin(url=self.url, token=token, room_name=room_name, simulated=False)

    def _client(self) -> api.LiveKitAPI:
        return api.LiveKitAPI(self.url, self.key, self.secret)

    def start_recording(self, room_name: str, key: str) -> str:
        async def call() -> str:
            async with self._client() as client:
                # LiveKit refuses to record a room that doesn't exist, and nobody has joined yet.
                await client.room.create_room(api.CreateRoomRequest(name=room_name))
                info = await client.egress.start_room_composite_egress(
                    api.RoomCompositeEgressRequest(
                        room_name=room_name,
                        layout="grid",
                        # The egress container mounts the storage folder at /out.
                        file_outputs=[
                            api.EncodedFileOutput(
                                file_type=api.EncodedFileType.MP4, filepath=f"/out/{key}"
                            )
                        ],
                    )
                )
                return str(info.egress_id)

        return asyncio.run(call())

    def stop_recording(self, egress_id: str) -> None:
        async def call() -> None:
            async with self._client() as client:
                await client.egress.stop_egress(api.StopEgressRequest(egress_id=egress_id))

        asyncio.run(call())

    def close_room(self, room_name: str) -> None:
        async def call() -> None:
            async with self._client() as client:
                await client.room.delete_room(api.DeleteRoomRequest(room=room_name))

        asyncio.run(call())
