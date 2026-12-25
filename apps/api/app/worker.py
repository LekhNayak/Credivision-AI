"""Background worker: arq app.worker.WorkerSettings

Each job polls PostgreSQL for due work. A job is never lost, because the database is the queue.
"""

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from arq import cron
from arq.connections import RedisSettings
from arq.typing import WorkerCoroutine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.db import session_factory
from app.core.logs import setup_logging
from app.core.pipeline import advance_checking
from app.core.retention import purge_expired
from app.entry.service import expire_unopened
from app.ledger.outbox import dispatch
from app.offers.service import run_due
from app.providers.registry import get_providers

log = logging.getLogger(__name__)
EVERY_2_SECONDS = set(range(0, 60, 2))


def _job(name: str, work: Callable[[Session], object]) -> WorkerCoroutine:
    def run() -> None:
        with session_factory().begin() as db:
            work(db)

    async def job(ctx: dict[Any, Any], *args: Any, **kwargs: Any) -> None:
        try:
            await asyncio.to_thread(run)
        except Exception:
            log.exception("job failed", extra={"data": {"job": name}})

    job.__qualname__ = name
    return job


async def _startup(ctx: dict[Any, Any]) -> None:
    setup_logging()
    get_providers()  # a bad adapter setting stops the worker here


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(get_settings().redis_url)
    queue_name = f"{get_settings().redis_prefix}queue"
    on_startup = _startup
    keep_result = 0
    cron_jobs = [  # noqa: RUF012
        cron(
            _job("advance_checking", lambda db: advance_checking(db, get_providers())),
            second=EVERY_2_SECONDS,
        ),
        cron(
            _job("dispatch_outbox", lambda db: dispatch(db, get_providers())),
            second=EVERY_2_SECONDS,
        ),
        cron(_job("run_due_offers", run_due), second=EVERY_2_SECONDS),
        cron(_job("expire_unopened", expire_unopened), second=0),
        cron(
            _job("purge_expired", lambda db: purge_expired(db, get_providers())),
            hour=2,
            minute=30,
        ),
    ]
