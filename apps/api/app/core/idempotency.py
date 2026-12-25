"""Idempotency-Key handling (SDD 15.1). The key and the work commit together."""

import hashlib
from collections.abc import Callable
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, Header, Request
from pydantic import BaseModel
from sqlalchemy.dialects.postgresql import insert

from app.core.clock import now
from app.core.db import Db
from app.core.errors import conflict
from app.core.models import IdempotencyKey

KEEP = timedelta(hours=24)


class Idempotency:
    def __init__(self, db: Db, key: str, route: str, request_hash: str) -> None:
        self.db, self.key, self.route, self.request_hash = db, key, route, request_hash

    def run[T: BaseModel](
        self, actor: str, model: type[T], work: Callable[[], T], *, store: bool = True
    ) -> T:
        """Do the work once. A repeat returns the first response.

        `store=False` is for one-time secrets. A repeat then gets a clear 409 instead.
        """
        claimed = self.db.execute(
            insert(IdempotencyKey)
            .values(
                key=self.key,
                actor=actor,
                route=self.route,
                request_hash=self.request_hash,
                expires_at=now() + KEEP,
            )
            .on_conflict_do_nothing()
            .returning(IdempotencyKey.key)
        ).scalar_one_or_none()
        row = self.db.get_one(IdempotencyKey, (self.key, actor, self.route))
        if claimed is None:
            if row.request_hash != self.request_hash:
                raise conflict("IDEMPOTENCY_KEY_REUSED", "This key was used for another request.")
            if row.response_json is None:
                raise conflict("ALREADY_PROCESSED", "This request was already completed.")
            return model.model_validate(row.response_json)
        result = work()
        if store:
            row.response_json = result.model_dump(mode="json")
        return result


async def _idempotency(
    request: Request,
    db: Db,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=100)],
) -> Idempotency:
    body = hashlib.sha256(await request.body()).hexdigest()
    return Idempotency(db, idempotency_key, f"{request.method} {request.url.path}", body)


Idem = Annotated[Idempotency, Depends(_idempotency)]
