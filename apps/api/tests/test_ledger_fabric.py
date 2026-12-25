"""The outbox against the running local Fabric network, through the real ledger service.

Skipped when the network is not up (make fabric-up, make fabric-deploy).
"""

import os
import shutil
import socket
import subprocess
import time
from collections.abc import Iterator

import httpx
import pytest
from sqlalchemy import text

from app.audit.verify import verify_application
from app.core import models as m
from app.core.interfaces import LedgerConflict
from app.ledger.client import HttpLedger
from app.ledger.outbox import dispatch
from app.ledger.records import ledger_record
from tests.conftest import ROOT
from tests.test_outbox import ANCHORED, FAILED, PENDING, enqueue, make_due, row

SERVICE = ROOT / "apps" / "ledger-service"
TOKEN = "integration-token-that-is-long-enough-0123456789"


def _network_is_up() -> bool:
    try:
        socket.create_connection(("127.0.0.1", 7051), timeout=0.3).close()
    except OSError:
        return False
    return (SERVICE / "node_modules").exists() and shutil.which("node") is not None


pytestmark = pytest.mark.skipif(not _network_is_up(), reason="the Fabric network is not running")


class LedgerService:
    """The real service on a free port, so a developer's own copy on 8200 is left alone."""

    def __init__(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.url = f"http://127.0.0.1:{probe.getsockname()[1]}"
        self.process: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self.process = subprocess.Popen(  # noqa: S603
            [str(shutil.which("node")), "src/main.ts"],
            cwd=SERVICE,
            env={**os.environ, "LEDGER_SERVICE_URL": self.url, "LEDGER_SERVICE_TOKEN": TOKEN},
            stdout=subprocess.DEVNULL,
        )
        for _ in range(100):
            try:
                if httpx.get(f"{self.url}/health", timeout=5).status_code == 200:
                    return
            except httpx.HTTPError:
                time.sleep(0.1)
        pytest.fail("the ledger service did not become healthy")

    def stop(self) -> None:
        if self.process:
            self.process.kill()
            self.process.wait()
            self.process = None


@pytest.fixture
def service(providers) -> Iterator[LedgerService]:
    """Not started yet. The worker and the verifier already point at it."""
    service = LedgerService()
    providers.ledger = HttpLedger(service.url, TOKEN)
    yield service
    service.stop()


def verdict(db, application_id, providers) -> tuple[str, int | None]:
    db.expire_all()
    report = verify_application(db, application_id, providers.ledger)
    return report.status, report.first_bad_seq


def test_LED_04_events_written_during_an_outage_anchor_after_recovery(db, providers, service):
    ids = enqueue(db, 3)
    application_id = db.get_one(m.AuditEvent, ids[0]).application_id
    assert dispatch(db, providers) == 0
    assert [row(i).status for i in ids] == [PENDING] * 3
    assert row(ids[0]).last_error == "UNAVAILABLE"
    assert verdict(db, application_id, providers) == ("PENDING", None)

    service.start()
    make_due(db)
    assert dispatch(db, providers) == 3
    transactions = [row(i).tx_id for i in ids]
    assert [row(i).status for i in ids] == [ANCHORED] * 3
    assert len(set(transactions)) == 3 and all(len(tx) == 64 for tx in transactions)
    assert verdict(db, application_id, providers) == ("VERIFIED", None)

    service.stop()
    assert verdict(db, application_id, providers) == ("UNAVAILABLE", None)


def test_LED_06_a_privileged_edit_is_caught_by_the_real_ledger(
    db, providers, service, admin_engine
):
    service.start()
    ids = enqueue(db, 3)
    application_id = db.get_one(m.AuditEvent, ids[0]).application_id
    assert dispatch(db, providers) == 3
    assert verdict(db, application_id, providers) == ("VERIFIED", None)
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(
            """UPDATE audit_events SET payload_json = '{"purpose": "LOCATION"}' WHERE seq = 2"""
        )
    assert verdict(db, application_id, providers) == ("TAMPERED", 2)


def test_LED_06_a_rebuilt_last_event_still_differs_from_the_real_ledger(
    db, providers, service, admin_engine
):
    """The local chain alone is valid again here. Only the ledger copy can show the change."""
    from app.audit.chain import compute_hash
    from app.audit.service import hashed_event

    service.start()
    ids = enqueue(db, 2)
    last = db.get_one(m.AuditEvent, ids[1])
    assert dispatch(db, providers) == 2
    forged = {**hashed_event(last), "payload": {"purpose": "LOCATION"}}
    with admin_engine.begin() as conn:
        conn.execute(
            text(
                'UPDATE audit_events SET payload_json = \'{"purpose": "LOCATION"}\','
                " event_hash = :hash WHERE id = :id"
            ),
            {"hash": compute_hash(last.prev_hash, forged), "id": last.id},
        )
    assert verdict(db, last.application_id, providers) == ("TAMPERED", 2)

    # Sending the forged event again must not replace the anchored one.
    make_due(db)
    db.query(m.LedgerOutbox).filter_by(event_id=last.id).update({"status": PENDING})
    db.commit()
    assert dispatch(db, providers) == 0
    assert (row(last.id).status, row(last.id).last_error) == (FAILED, "CONFLICT")


def test_section_12_5_duplicates_and_conflicts_over_http(db, providers, service):
    service.start()
    (event_id,) = enqueue(db)
    record = ledger_record(db.get_one(m.AuditEvent, event_id))
    first = providers.ledger.anchor(record)
    assert providers.ledger.anchor(record) == first
    with pytest.raises(LedgerConflict):
        providers.ledger.anchor(record.model_copy(update={"eventHash": "f" * 64}))
    assert providers.ledger.get(str(event_id)) == record
