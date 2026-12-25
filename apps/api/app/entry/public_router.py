"""Signed file links and LiveKit webhooks."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import FileResponse
from livekit import api
from livekit.protocol.models import DisconnectReason

from app.core import recordings
from app.core.config import get_settings
from app.core.crypto import unsign
from app.core.db import Db
from app.core.errors import not_found, unauthenticated, unavailable
from app.core.schemas import Ok
from app.entry.router import Adapters
from app.kyc.rooms import on_room_event
from app.providers.storage import LocalStorage

router = APIRouter(tags=["public"])
USABLE = (api.EgressStatus.EGRESS_COMPLETE, api.EgressStatus.EGRESS_LIMIT_REACHED)


@router.get("/files/{token}", response_class=FileResponse)
def get_file(token: str, providers: Adapters) -> FileResponse:
    """SEC-05: the link is signed for one file and expires within five minutes."""
    data = unsign(token, "file")
    if data is None or not isinstance(providers.storage, LocalStorage):
        raise not_found()
    path = providers.storage.path(data["key"])
    if not path.is_file():
        raise not_found()
    return FileResponse(
        path,
        media_type=data["mime"],
        headers={
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
        },
    )


async def raw_body(request: Request) -> str:
    return (await request.body()).decode()


@router.post("/webhooks/livekit")
def livekit_webhook(
    body: Annotated[str, Depends(raw_body)],
    db: Db,
    providers: Adapters,
    authorization: Annotated[str, Header()] = "",
) -> Ok:
    settings = get_settings()
    if not (settings.livekit_api_key and settings.livekit_api_secret):
        raise unavailable()
    receiver = api.WebhookReceiver(
        api.TokenVerifier(settings.livekit_api_key, settings.livekit_api_secret.get_secret_value())
    )
    try:
        event = receiver.receive(body, authorization)
    except Exception:
        raise unauthenticated() from None
    if event.event == "egress_ended":
        info = event.egress_info
        recordings.finish(db, info.egress_id, info.status in USABLE, providers)
    elif event.participant.disconnect_reason != DisconnectReason.DUPLICATE_IDENTITY:
        # A second tab takes over from the first. The person is still in the call.
        on_room_event(db, event.room.name, event.event, event.participant.identity, providers)
    return Ok()
