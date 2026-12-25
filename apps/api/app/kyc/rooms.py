"""LiveKit room events for KYC calls (KYC-08). Task T1-F fills this in."""

from sqlalchemy.orm import Session

from app.providers.registry import Providers


def on_room_event(
    db: Session, room_name: str, event: str, identity: str, providers: Providers
) -> None:
    return None
