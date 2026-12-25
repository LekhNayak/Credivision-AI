"""One place for time, so tests can move it and storage stays in UTC."""

from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now() -> datetime:
    return datetime.now(UTC)


def today_ist() -> date:
    return now().astimezone(IST).date()


def iso_millis(moment: datetime) -> str:
    """UTC with milliseconds and Z, as the hash chain requires."""
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")
