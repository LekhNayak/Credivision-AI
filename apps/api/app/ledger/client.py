"""LedgerClient over HTTP. The ledger service talks to Fabric (SDD 12.6)."""

import httpx
from pydantic import BaseModel, ConfigDict, ValidationError

from app.core.interfaces import LedgerConflict, LedgerRecord, LedgerUnavailable


class _Receipt(BaseModel):
    model_config = ConfigDict(strict=True)

    txId: str
    existing: bool


class HttpLedger:
    def __init__(self, url: str, token: str) -> None:
        self.http = httpx.Client(
            base_url=url,
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(5, connect=2),
            trust_env=False,  # an internal service is never behind a proxy
        )

    def anchor(self, event: LedgerRecord) -> str:
        # The service gives up on a commit after 25 seconds, so this waits a little longer.
        response = self._send("POST", "/anchors", json=event.model_dump(), timeout=28)
        return self._read(_Receipt, response).txId

    def get(self, event_id: str) -> LedgerRecord | None:
        response = self._send("GET", f"/anchors/{event_id}")
        return None if response.status_code == 404 else self._read(LedgerRecord, response)

    def _send(self, method: str, path: str, **options: object) -> httpx.Response:
        try:
            response = self.http.request(method, path, **options)  # type: ignore[arg-type]
        except httpx.HTTPError as error:
            raise LedgerUnavailable(type(error).__name__) from None
        if response.status_code == 409:
            raise LedgerConflict
        if response.status_code == 400:
            raise ValueError("The ledger service refused the record")
        if response.status_code not in (200, 201, 404):
            raise LedgerUnavailable(f"HTTP {response.status_code}")
        return response

    @staticmethod
    def _read[T: BaseModel](model: type[T], response: httpx.Response) -> T:
        try:
            return model.model_validate_json(response.content)
        except ValidationError:
            # An answer nobody can read proves nothing.
            raise LedgerUnavailable("unreadable answer") from None
