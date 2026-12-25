"""Redis: rate limits and the fake ledger. The job queue uses the same server."""

from functools import cache
from typing import Annotated

import redis
from fastapi import Depends, Request

from app.core.config import get_settings
from app.core.errors import ApiError


@cache
def redis_client() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url, decode_responses=True, socket_timeout=2)


def prefixed(name: str) -> str:
    return f"{get_settings().redis_prefix}{name}"


def rate_limit(scope: str, limit: int, window_seconds: int, subject: str) -> None:
    """Fixed-window counter (SEC-06). Raises 429 when the limit is passed."""
    key = prefixed(f"rl:{scope}:{subject}")
    pipe = redis_client().pipeline()
    pipe.incr(key)
    pipe.expire(key, window_seconds, nx=True)
    count, _ = pipe.execute()
    if int(count) > limit:
        raise ApiError("RATE_LIMITED", "Too many attempts. Wait a minute and try again.", 429)


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


ClientIp = Annotated[str, Depends(client_ip)]
