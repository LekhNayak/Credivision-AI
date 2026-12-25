"""The outbox worker: LED-03 retries and LED-04 honest status."""

import threading
import uuid
from collections import defaultdict
from datetime import timedelta

import pytest
import time_machine
from sqlalchemy import select

from app.audit.service import append_event
from app.audit.verify import verify_application
from app.core import enums as e
from app.core import models as m
from app.core.auth import SYSTEM
from app.core.clock import now
from app.core.db import session_factory
from app.core.interfaces import LedgerConflict, LedgerRecord, LedgerUnavailable
from app.ledger import outbox
from app.ledger.outbox import MAX_ATTEMPTS, dispatch, requeue_failed

PENDING, ANCHORED, FAILED = e.OutboxStatus.PENDING, e.OutboxStatus.ANCHORED, e.OutboxStatus.FAILED


class StubLedger:
    """Records every call. `fail` maps an event ID to the error it raises."""

    def __init__(self) -> None:
        self.sent: list[LedgerRecord] = []
        self.fail: dict[str, Exception] = {}
        self.down = False

    def anchor(self, event: LedgerRecord) -> str:
        self.sent.append(event)
        if self.down:
            raise LedgerUnavailable
        if error := self.fail.get(event.eventId):
            raise error
        return f"tx-{event.eventId}"

    def get(self, event_id: str) -> LedgerRecord | None:
        return next((r for r in self.sent if r.eventId == event_id), None)


@pytest.fixture
def ledger(providers) -> StubLedger:
    providers.ledger = StubLedger()
    return providers.ledger


def enqueue(db, events: int = 1) -> list[uuid.UUID]:
    """A new application with this many anchored events, in sequence order."""
    application = m.Application(
        public_ref=uuid.uuid4().hex[:8], scenario_id="F1", expires_at=now() + timedelta(days=7)
    )
    db.add(application)
    db.flush()
    ids = [
        append_event(db, application.id, e.AuditEventType.CONSENT_GRANTED, SYSTEM).id
        for _ in range(events)
    ]
    db.commit()
    return ids


def row(event_id: uuid.UUID) -> m.LedgerOutbox:
    with session_factory()() as fresh:
        return fresh.get_one(m.LedgerOutbox, event_id)


def make_due(db) -> None:
    db.query(m.LedgerOutbox).update({"next_attempt_at": now()})
    db.commit()


def test_LED_04_anchored_rows_keep_their_transaction_id(db, providers, ledger):
    ids = enqueue(db, 3)
    assert dispatch(db, providers) == 3
    for event_id in ids:
        item = row(event_id)
        assert (item.status, item.tx_id, item.last_error) == (ANCHORED, f"tx-{event_id}", None)
    assert dispatch(db, providers) == 0
    assert len(ledger.sent) == 3


def test_section_12_4_the_worker_sends_the_stored_event_in_sequence_order(db, providers, ledger):
    ids = enqueue(db, 4)
    dispatch(db, providers)
    assert [r.eventId for r in ledger.sent] == [str(i) for i in ids]
    assert [r.seq for r in ledger.sent] == [1, 2, 3, 4]
    events = db.scalars(select(m.AuditEvent).order_by(m.AuditEvent.seq)).all()
    assert [r.eventHash for r in ledger.sent] == [event.event_hash for event in events]


def test_LED_03_an_unavailable_ledger_stops_the_tick_after_one_call(db, providers, ledger):
    ids = [*enqueue(db, 2), *enqueue(db, 2)]
    ledger.down = True
    assert dispatch(db, providers) == 0
    assert len(ledger.sent) == 1
    tried = row(uuid.UUID(ledger.sent[0].eventId))
    assert (tried.status, tried.attempts, tried.last_error) == (PENDING, 1, "UNAVAILABLE")
    assert tried.next_attempt_at > now()
    others = [row(i) for i in ids if i != tried.event_id]
    assert {(o.status, o.attempts, o.last_error) for o in others} == {(PENDING, 0, None)}


def test_LED_03_waits_grow_exponentially_with_jitter(db, providers, ledger):
    waits = defaultdict(set)
    ledger.down = True
    for _ in range(4):
        (event_id,) = enqueue(db)
        for attempt in range(1, MAX_ATTEMPTS):
            make_due_only(db, event_id)
            dispatch(db, providers)
            item = row(event_id)
            assert item.attempts == attempt
            waits[attempt].add((item.next_attempt_at - now()).total_seconds())
    for attempt, seen in waits.items():
        longest = outbox.FIRST_WAIT_SECONDS * 2 ** (attempt - 1)
        assert all(longest / 2 - 1 <= wait <= longest for wait in seen), (attempt, seen)
    # Whole seconds, because the time each test step takes also differs a little.
    last = {round(wait) for wait in waits[MAX_ATTEMPTS - 1]}
    assert len(last) > 1, "every wait is the same, so there is no jitter"


def make_due_only(db, event_id: uuid.UUID) -> None:
    db.query(m.LedgerOutbox).update({"next_attempt_at": now() + timedelta(days=1)})
    db.query(m.LedgerOutbox).filter_by(event_id=event_id).update({"next_attempt_at": now()})
    db.commit()


def test_LED_03_the_tenth_failure_is_final_until_an_admin_retries(db, providers, ledger):
    (event_id,) = enqueue(db)
    ledger.down = True
    for _ in range(MAX_ATTEMPTS + 3):
        make_due(db)
        dispatch(db, providers)
    item = row(event_id)
    assert (MAX_ATTEMPTS, len(ledger.sent)) == (10, 10)
    assert (item.status, item.attempts, item.last_error) == (FAILED, 10, "UNAVAILABLE")

    ledger.down = False
    assert dispatch(db, providers) == 0
    assert requeue_failed(db) == 1
    db.commit()
    assert (row(event_id).status, row(event_id).attempts) == (PENDING, 0)
    assert dispatch(db, providers) == 1
    assert row(event_id).status == ANCHORED


def test_LED_03_a_conflict_fails_at_once_and_does_not_stop_the_queue(db, providers, ledger):
    bad, after = enqueue(db, 2)
    (other,) = enqueue(db)
    ledger.fail[str(bad)] = LedgerConflict("content")
    assert dispatch(db, providers) == 2
    assert (row(bad).status, row(bad).attempts, row(bad).last_error) == (FAILED, 1, "CONFLICT")
    assert row(bad).tx_id is None
    assert row(after).status == row(other).status == ANCHORED


def test_LED_03_one_bad_row_does_not_block_other_applications(db, providers, ledger):
    bad, waiting = enqueue(db, 2)
    (other,) = enqueue(db)
    ledger.fail[str(bad)] = RuntimeError("Asha Rao, 98765")
    assert dispatch(db, providers) == 1
    assert (row(bad).status, row(bad).attempts) == (PENDING, 1)
    assert row(bad).last_error == "ERROR", "the text of an error may hold personal data"
    assert row(other).status == ANCHORED
    # Its own application waits, so the ledger keeps the order of the chain.
    assert (row(waiting).status, row(waiting).attempts) == (PENDING, 0)


def test_LED_03_rows_are_not_locked_while_the_ledger_is_slow(db, providers, ledger):
    first, second = enqueue(db), enqueue(db)
    inside, release = threading.Event(), threading.Event()

    class Slow(StubLedger):
        def anchor(self, event):
            inside.set()
            assert release.wait(10)
            return super().anchor(event)

    providers.ledger = slow = Slow()
    worker = threading.Thread(target=lambda: dispatch(db, providers))
    worker.start()
    assert inside.wait(10)
    with session_factory().begin() as other:
        # An open transaction in the worker would make this wait or fail.
        locked = other.scalars(select(m.LedgerOutbox).with_for_update(nowait=True)).all()
        assert len(locked) == 2
    release.set()
    worker.join(10)
    assert {r.eventId for r in slow.sent} == {str(first[0]), str(second[0])}


def test_LED_03_two_workers_never_send_the_same_row_at_the_same_time(db, providers, monkeypatch):
    enqueue(db, 3), enqueue(db, 3), enqueue(db, 3)
    # Two processes would each have their own lock.
    monkeypatch.setattr(outbox, "_running", _NoLock())
    guard, active, overlaps, sent = threading.Lock(), set(), [], []

    class Watch(StubLedger):
        def anchor(self, event):
            with guard:
                if event.eventId in active:
                    overlaps.append(event.eventId)
                active.add(event.eventId)
                sent.append(event.eventId)
            threading.Event().wait(0.02)
            with guard:
                active.discard(event.eventId)
            return "tx"

    providers.ledger = Watch()

    def work() -> None:
        with session_factory().begin() as own:
            dispatch(own, providers)

    threads = [threading.Thread(target=work) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert overlaps == []
    assert (len(sent), len(set(sent))) == (9, 9)


class _NoLock:
    def acquire(self, blocking: bool = True) -> bool:
        return True

    def release(self) -> None:
        pass


def test_LED_04_a_slow_tick_does_not_pile_up_more_ticks(db, providers, ledger):
    enqueue(db)
    outbox._running.acquire()
    try:
        assert dispatch(db, providers) == 0
    finally:
        outbox._running.release()
    assert ledger.sent == []
    assert dispatch(db, providers) == 1


def test_LED_03_a_worker_that_dies_loses_no_event(db, providers, ledger):
    (event_id,) = enqueue(db)
    assert outbox._claim(session_factory()) is not None  # and then the process stops
    assert dispatch(db, providers) == 0, "the claim still protects the row"
    with time_machine.travel(now() + outbox.CLAIM + timedelta(seconds=1)):
        assert dispatch(db, providers) == 1
    assert row(event_id).status == ANCHORED


def test_LED_04_a_late_failure_never_hides_an_anchored_row(db, providers, ledger):
    (event_id,) = enqueue(db)

    class Late(StubLedger):
        def anchor(self, event):
            # Another worker finished this row after our claim ran out.
            with session_factory().begin() as other:
                item = other.get_one(m.LedgerOutbox, event_id)
                item.status, item.tx_id = ANCHORED, "tx-other"
            raise LedgerUnavailable

    providers.ledger = Late()
    dispatch(db, providers)
    assert (row(event_id).status, row(event_id).tx_id) == (ANCHORED, "tx-other")


def test_LED_04_an_outage_then_recovery_ends_verified(db, providers, ledger):
    ids = enqueue(db, 3)
    application_id = db.get_one(m.AuditEvent, ids[0]).application_id
    ledger.down = True
    dispatch(db, providers)
    assert verify_application(db, application_id, ledger).status == "PENDING"
    ledger.down = False
    make_due(db)
    ledger.sent.clear()
    assert dispatch(db, providers) == 3
    db.expire_all()
    assert verify_application(db, application_id, ledger).status == "VERIFIED"


def test_LED_03_requeue_touches_only_failed_rows(db):
    failed, anchored, pending = enqueue(db, 3)
    db.get_one(m.LedgerOutbox, failed).status = FAILED
    db.get_one(m.LedgerOutbox, anchored).status = ANCHORED
    db.commit()
    assert requeue_failed(db) == 1
    db.commit()
    assert [row(i).status for i in (failed, anchored, pending)] == [PENDING, ANCHORED, PENDING]


def test_LED_03_only_an_admin_can_retry_and_a_repeat_counts_once(db, staff):
    (event_id,) = enqueue(db)
    db.get_one(m.LedgerOutbox, event_id).status = FAILED
    db.commit()
    for role in ("OFFICER", "AUDITOR"):
        assert staff(role).post("/staff/ledger/retry").status_code == 403
    assert row(event_id).status == FAILED
    admin, key = staff("ADMIN"), {"Idempotency-Key": "retry-ledger-1"}
    for _ in range(2):
        response = admin.post("/staff/ledger/retry", headers=key)
        assert (response.status_code, response.json()) == (200, {"requeued": 1})
    assert row(event_id).status == PENDING
    assert admin.post("/staff/ledger/retry").json() == {"requeued": 0}
