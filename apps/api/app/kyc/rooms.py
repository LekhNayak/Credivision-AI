"""LiveKit room events for KYC calls (KYC-08)."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import SYSTEM
from app.core.models import KycSession
from app.kyc.sessions import on_lost_connection
from app.providers.registry import Providers


def on_room_event(
    db: Session, room_name: str, event: str, identity: str, providers: Providers
) -> None:
    # shortcut: the webhook gives no disconnect reason, so a second tab that takes over the
    # applicant's identity also reads as "left" and drops the call. Pass the reason through
    # app/entry/public_router.py if that happens in practice.
    lost = event == "room_finished" or (
        event == "participant_left" and identity.startswith("applicant-")
    )
    if not (lost and room_name.startswith("kyc-")):
        return
    row = db.scalar(select(KycSession).where(KycSession.room_name == room_name))
    if row is not None:
        on_lost_connection(db, row, SYSTEM, providers)
