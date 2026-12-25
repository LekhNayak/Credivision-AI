"""Build the on-chain record from a stored event (SDD 12.4)."""

import hashlib
import hmac

from app.core.config import get_settings
from app.core.interfaces import LedgerRecord
from app.core.models import AuditEvent


def app_ref(application_id: str) -> str:
    key = get_settings().ledger_hmac_key.get_secret_value().encode()
    return hmac.new(key, application_id.encode(), hashlib.sha256).hexdigest()


def ledger_record(row: AuditEvent) -> LedgerRecord:
    return LedgerRecord(
        eventId=str(row.id),
        appRef=app_ref(str(row.application_id)),
        seq=row.seq,
        eventType=row.event_type.value,
        eventHash=row.event_hash,
        prevHash=row.prev_hash,
        occurredAt=row.occurred_at,
    )
