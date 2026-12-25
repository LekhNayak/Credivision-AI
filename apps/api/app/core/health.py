"""Can the API reach what it needs? Used by /health/ready and the admin metrics page."""

import logging

from sqlalchemy import text

from app.core.db import engine
from app.core.redis import redis_client
from app.core.schemas import HealthView

log = logging.getLogger(__name__)


def check_health() -> HealthView:
    checks = {"database": False, "redis": False}
    try:
        with engine().connect() as conn:
            checks["database"] = conn.execute(text("SELECT 1")).scalar_one() == 1
    except Exception:
        log.warning("database health check failed")
    try:
        checks["redis"] = bool(redis_client().ping())
    except Exception:
        log.warning("redis health check failed")
    return HealthView(status="ok" if all(checks.values()) else "degraded", checks=checks)
