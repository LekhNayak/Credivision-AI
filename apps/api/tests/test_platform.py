"""Transitions, audit writer, sessions, idempotency, limits, files and logs."""

import json
import logging
import threading
import uuid
from datetime import timedelta

import pytest
import time_machine
from sqlalchemy import select, text
from sqlalchemy.exc import ProgrammingError

from app.audit.service import append_event
from app.audit.verify import verify_application
from app.core import crypto
from app.core import enums as e
from app.core import models as m
from app.core.auth import SYSTEM
from app.core.clock import now
from app.core.db import session_factory
from app.core.errors import ApiError
from app.core.interfaces import LedgerConflict, LedgerUnavailable
from app.core.logs import JsonFormatter, setup_logging
from app.core.states import Event
from app.core.transitions import transition
from app.ledger.records import app_ref, ledger_record
from tests.conftest import PASSWORD, ROOT, Client
from tests.test_entry import consent, create, open_link


@pytest.fixture
def application(db) -> m.Application:
    row = m.Application(
        public_ref=uuid.uuid4().hex[:8], scenario_id="F1", expires_at=now() + timedelta(days=7)
    )
    db.add(row)
    db.commit()
    return row


def anchor_all(db, providers) -> None:
    """What the outbox worker does, without its retries (task T1-E)."""
    for item in db.scalars(select(m.LedgerOutbox)):
        event = db.get_one(m.AuditEvent, item.event_id)
        item.tx_id = providers.ledger.anchor(ledger_record(event))
        item.status = e.OutboxStatus.ANCHORED
    db.commit()


# --- State machine ---------------------------------------------------------------------------


def test_section_3_1_a_transition_writes_state_audit_and_outbox_together(db, application):
    application.state = e.State.CONFIRMING
    transition(db, application, Event.FIELDS_CONFIRMED, SYSTEM, {"version": 1})
    db.rollback()
    assert db.scalars(select(m.AuditEvent)).all() == []
    db.refresh(application)
    application.state = e.State.CONFIRMING
    transition(db, application, Event.FIELDS_CONFIRMED, SYSTEM, {"version": 1})
    db.commit()
    event = db.scalars(select(m.AuditEvent)).one()
    assert event.payload_json == {
        "event": "FIELDS_CONFIRMED",
        "from": "CONFIRMING",
        "to": "DOCUMENTS",
        "version": 1,
    }
    assert db.scalars(select(m.LedgerOutbox)).one().event_id == event.id


def test_section_3_1_an_illegal_transition_is_409_and_changes_nothing(db, application):
    before = (application.state, application.version, application.state_changed_at)
    with pytest.raises(ApiError) as caught:
        transition(db, application, Event.OFFER_ACCEPTED, SYSTEM)
    assert (caught.value.status, caught.value.code) == (409, "INVALID_TRANSITION")
    db.commit()
    db.refresh(application)
    assert (application.state, application.version, application.state_changed_at) == before
    assert db.scalars(select(m.AuditEvent)).all() == []


def test_section_3_1_local_events_are_not_sent_to_the_ledger(db, application):
    transition(db, application, Event.CONSENTS_GIVEN, SYSTEM)
    assert db.scalars(select(m.AuditEvent)).one().event_type == "STATE_CHANGED"
    assert db.scalars(select(m.LedgerOutbox)).all() == []


def test_section_5_only_one_of_two_racing_transitions_wins(db, application):
    results: list[str] = []
    barrier = threading.Barrier(2)

    def race() -> None:
        with session_factory()() as other:
            row = other.get_one(m.Application, application.id)
            barrier.wait()
            try:
                transition(other, row, Event.CONSENTS_GIVEN, SYSTEM)
                other.commit()
                results.append("ok")
            except ApiError as error:
                results.append(error.code)

    threads = [threading.Thread(target=race) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["INVALID_TRANSITION", "ok"]
    assert len(db.scalars(select(m.AuditEvent)).all()) == 1


# --- Audit log -------------------------------------------------------------------------------


def test_section_12_2_parallel_writers_keep_one_gapless_chain(db, application, providers):
    def write() -> None:
        with session_factory().begin() as other:
            append_event(other, application.id, e.AuditEventType.CASE_CLAIMED, SYSTEM)

    threads = [threading.Thread(target=write) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    rows = db.scalars(select(m.AuditEvent).order_by(m.AuditEvent.seq)).all()
    assert [r.seq for r in rows] == list(range(1, 9))
    assert verify_application(db, application.id, providers.ledger).status == "VERIFIED"


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_events SET payload_json = '{}'",
        "DELETE FROM audit_events",
        "TRUNCATE audit_events CASCADE",
        "UPDATE field_snapshots SET version = 2",
    ],
)
def test_section_5_the_app_role_cannot_rewrite_history(db, statement):
    with pytest.raises(ProgrammingError, match="permission denied"):
        db.execute(text(statement))


def test_section_12_4_the_ledger_record_has_no_personal_data(db, application):
    row = append_event(
        db, application.id, e.AuditEventType.CONSENT_GRANTED, SYSTEM, {"purpose": "LOCATION"}
    )
    record = ledger_record(row).model_dump()
    assert set(record) == {
        "eventId",
        "appRef",
        "seq",
        "eventType",
        "eventHash",
        "prevHash",
        "occurredAt",
        "schemaVersion",
    }
    assert str(application.id) not in str(record)
    assert record["appRef"] == app_ref(str(application.id))


def _three_events(db, application) -> None:
    for purpose in ("LOCATION", "FACE_CHECK", "AI_INTERVIEW"):
        append_event(
            db, application.id, e.AuditEventType.CONSENT_GRANTED, SYSTEM, {"purpose": purpose}
        )
    db.commit()


def test_LED_05_status_moves_from_pending_to_verified(db, application, providers):
    _three_events(db, application)
    assert verify_application(db, application.id, providers.ledger).status == "PENDING"
    anchor_all(db, providers)
    report = verify_application(db, application.id, providers.ledger)
    assert (report.status, report.first_bad_seq, report.ledger_backend) == (
        "VERIFIED",
        None,
        "fake",
    )


def test_LED_05_an_unreachable_ledger_is_unavailable_not_verified(db, application, providers):
    _three_events(db, application)
    anchor_all(db, providers)

    class Down:
        def get(self, event_id):
            raise LedgerUnavailable

    assert verify_application(db, application.id, Down()).status == "UNAVAILABLE"


def test_LED_06_an_edit_by_a_privileged_role_is_tampering(db, application, providers, admin_engine):
    _three_events(db, application)
    anchor_all(db, providers)
    with admin_engine.begin() as conn:
        conn.exec_driver_sql(
            """UPDATE audit_events SET payload_json = '{"purpose": "BUREAU_CHECK"}' WHERE seq = 2"""
        )
    db.expire_all()
    report = verify_application(db, application.id, providers.ledger)
    assert (report.status, report.first_bad_seq) == ("TAMPERED", 2)


def test_LED_06_a_fully_rebuilt_chain_is_still_caught_by_the_ledger(
    db, application, providers, admin_engine
):
    from app.audit.chain import GENESIS_HASH, compute_hash
    from app.audit.service import hashed_event

    _three_events(db, application)
    anchor_all(db, providers)
    prev = GENESIS_HASH
    rows = db.scalars(select(m.AuditEvent).order_by(m.AuditEvent.seq)).all()
    with admin_engine.begin() as conn:
        for row in rows:
            event = hashed_event(row)
            if row.seq == 2:
                event["payload"] = {"purpose": "BUREAU_CHECK"}
            digest = compute_hash(prev, event)
            conn.execute(
                text(
                    "UPDATE audit_events SET payload_json = CAST(:p AS jsonb), prev_hash = :prev,"
                    " event_hash = :hash WHERE id = :id"
                ),
                {"p": json.dumps(event["payload"]), "prev": prev, "hash": digest, "id": row.id},
            )
            prev = digest
    db.expire_all()
    report = verify_application(db, application.id, providers.ledger)
    assert (report.status, report.first_bad_seq) == ("TAMPERED", 2)


def test_LED_06_a_removed_outbox_row_is_not_reported_as_verified(
    db, application, providers, admin_engine
):
    _three_events(db, application)
    anchor_all(db, providers)
    db.execute(
        text(
            "DELETE FROM ledger_outbox WHERE event_id IN"
            " (SELECT id FROM audit_events WHERE seq = 3)"
        )
    )
    db.commit()
    db.expire_all()
    report = verify_application(db, application.id, providers.ledger)
    assert (report.status, report.first_bad_seq) == ("TAMPERED", 3)


def test_section_12_5_the_fake_ledger_accepts_repeats_and_refuses_conflicts(
    db, application, providers
):
    record = ledger_record(
        append_event(db, application.id, e.AuditEventType.CONSENT_GRANTED, SYSTEM)
    )
    assert providers.ledger.anchor(record) == providers.ledger.anchor(record)
    with pytest.raises(LedgerConflict):
        providers.ledger.anchor(record.model_copy(update={"seq": 9}))


# --- Sessions --------------------------------------------------------------------------------


def test_SEC_02_passwords_use_argon2id(staff, db):
    staff("ADMIN")
    assert db.scalars(select(m.StaffUser)).one().password_hash.startswith("$argon2id$")


def test_SEC_02_wrong_password_and_unknown_email_look_the_same(staff):
    staff("OFFICER")
    bodies = []
    for email in ("officer@demo.example", "nobody@demo.example"):
        r = Client("staff").post("/staff/login", json={"email": email, "password": "wrong"})
        assert r.status_code == 401
        bodies.append({k: v for k, v in r.json()["error"].items() if k != "request_id"})
    assert bodies[0] == bodies[1]


def test_SEC_02_an_inactive_user_cannot_sign_in(staff, db):
    staff("OFFICER")
    db.query(m.StaffUser).update({"active": False})
    db.commit()
    r = Client("staff").post(
        "/staff/login", json={"email": "officer@demo.example", "password": PASSWORD}
    )
    assert r.status_code == 401


def test_SEC_02_a_post_without_the_csrf_header_is_refused(staff):
    client = staff("ADMIN")
    r = client.post("/staff/applications", json={}, headers={"X-CSRF-Token": "wrong"})
    assert (r.status_code, r.json()["error"]["code"]) == (403, "CSRF_FAILED")


def test_SEC_02_sign_out_ends_copied_cookies_too(staff):
    client = staff("OFFICER")
    stolen = Client("staff")
    stolen.cookies.update(dict(client.cookies))
    assert stolen.get("/staff/me").status_code == 200
    assert client.post("/staff/logout").status_code == 200
    assert stolen.get("/staff/me").status_code == 401


def test_SEC_02_a_changed_cookie_is_refused(staff):
    client = staff("OFFICER")
    value = client.cookies["cv_staff"]
    forged = Client("staff")
    forged.cookies.set("cv_staff", value[:-2] + ("00" if value[-2:] != "00" else "11"))
    assert forged.get("/staff/me").status_code == 401


def test_SEC_02_staff_sessions_end_after_eight_hours(staff):
    client = staff("OFFICER")
    with time_machine.travel(now() + timedelta(hours=8, seconds=5)):
        assert client.get("/staff/me").status_code == 401


def test_SEC_01_an_applicant_cookie_is_not_a_staff_cookie(staff):
    applicant = open_link(create(staff)["link"]["url"])
    applicant.cookies.set("cv_staff", applicant.cookies["cv_applicant"])
    assert applicant.get("/staff/me").status_code == 401


def test_SEC_08_internal_routes_need_the_service_token(client):
    path = f"/internal/interviews/{uuid.uuid4()}"
    assert client.get(path).status_code == 401
    assert client.get(path, headers={"Authorization": "Bearer nope"}).status_code == 401
    assert client.get(f"/api/v1{path}").status_code == 404


# --- Idempotency and limits ------------------------------------------------------------------


def test_section_15_1_a_repeat_returns_the_first_response_once(staff, db):
    applicant = open_link(create(staff)["link"]["url"])
    version = applicant.get("/me/consents").json()["text_version"]
    body = {
        "text_version": version,
        "language": "en-IN",
        "items": [
            {"purpose": p, "granted": True}
            for p in (
                "DATA_PROCESSING",
                "AI_INTERVIEW",
                "VIDEO_RECORDING",
                "LOCATION",
                "FACE_CHECK",
            )
        ],
    }
    key = {"Idempotency-Key": "same-key-1"}
    first = applicant.post("/me/consents", json=body, headers=key)
    again = applicant.post("/me/consents", json=body, headers=key)
    assert first.status_code == 200 and first.json() == again.json()
    assert len(db.scalars(select(m.Consent)).all()) == 5
    body["language"] = "hi-IN"
    reused = applicant.post("/me/consents", json=body, headers=key)
    assert (reused.status_code, reused.json()["error"]["code"]) == (409, "IDEMPOTENCY_KEY_REUSED")


def test_section_15_1_a_failed_request_can_be_repeated(staff):
    applicant = open_link(create(staff)["link"]["url"])
    key = {"Idempotency-Key": "same-key-2"}
    assert applicant.post("/me/coapplicant-link", headers=key).status_code == 409
    assert applicant.post("/me/coapplicant-link", headers=key).status_code == 409


def test_ENT_01_a_repeated_create_never_stores_or_replays_the_link(staff, db):
    admin = staff("ADMIN")
    key = {"Idempotency-Key": "same-key-3"}
    created = admin.post("/staff/applications", json={}, headers=key)
    token = created.json()["link"]["url"].rsplit("/", 1)[1]
    repeat = admin.post("/staff/applications", json={}, headers=key)
    assert (repeat.status_code, repeat.json()["error"]["code"]) == (409, "ALREADY_PROCESSED")
    assert len(db.scalars(select(m.Application)).all()) == 1
    assert token not in str(db.execute(text("SELECT response_json FROM idempotency_keys")).all())


def test_section_15_1_the_idempotency_key_is_required(staff):
    admin = staff("ADMIN")
    r = admin.post("/staff/applications", json={}, headers={"Idempotency-Key": ""})
    assert r.status_code == 422


def test_SEC_06_link_exchange_and_login_are_rate_limited(client):
    codes = [
        client.post("/links/exchange", json={"token": "x" * 43}).status_code for _ in range(21)
    ]
    assert codes == [404] * 20 + [429]
    guesses = [
        client.post("/staff/login", json={"email": "a@b.example", "password": "x"}).status_code
        for _ in range(11)
    ]
    assert guesses[-1] == 429 and set(guesses[:-1]) == {401}


# --- Crypto, files, logs ---------------------------------------------------------------------


def test_SEC_03_ciphertext_is_randomised_and_bound_to_its_field():
    first, second = crypto.encrypt("ABCZE1234F", "pan"), crypto.encrypt("ABCZE1234F", "pan")
    assert first != second
    assert crypto.decrypt(first, "pan") == "ABCZE1234F"
    with pytest.raises(crypto.InvalidTag):
        crypto.decrypt(first, "phone")


def test_SEC_05_file_links_are_signed_and_expire_in_five_minutes(client, providers):
    providers.storage.put("documents/a.png", b"png-bytes", "image/png")
    url = providers.storage.signed_url("documents/a.png", "image/png")
    r = client.get(url)
    assert (r.status_code, r.content, r.headers["content-type"]) == (200, b"png-bytes", "image/png")
    assert "sandbox" in r.headers["content-security-policy"]
    assert client.get(url[:-1] + ("0" if url[-1] != "0" else "1")).status_code == 404
    with time_machine.travel(now() + timedelta(minutes=5, seconds=1)):
        assert client.get(url).status_code == 404


def test_DOC_02_storage_keys_cannot_leave_the_storage_folder(providers):
    with pytest.raises(ValueError, match="outside"):
        providers.storage.put("../../evil.txt", b"x", "text/plain")


def test_SEC_04_request_logs_hold_no_tokens_or_personal_data(staff, caplog, providers):
    caplog.set_level(logging.DEBUG)
    created = create(staff)
    token = created["link"]["url"].rsplit("/", 1)[1]
    applicant = open_link(created["link"]["url"])
    consent(applicant)
    applicant.put(
        "/me/contact",
        json={"phone": "9000000001", "email": "asha@demo.example", "pan": "ABCZE1234F"},
    )
    applicant.put("/me/contact", json={"phone": "bad", "email": "x", "pan": "ABCPE9999F"})
    file_url = providers.storage.signed_url("documents/a.png", "image/png")
    applicant.get(file_url)
    lines = [
        JsonFormatter().format(r)
        for r in caplog.records
        if r.name.startswith(("credivision", "app"))
    ]
    assert any('"route": "/me/contact"' in line for line in lines)
    for secret in (token, "9000000001", "asha@", "ABCZE1234F", "ABCPE9999F", file_url[-20:]):
        assert not any(secret in line for line in lines), secret


def test_SEC_04_crash_logs_name_the_error_but_not_its_text():
    try:
        raise ValueError("phone 9000000001")
    except ValueError as error:
        record = logging.LogRecord(
            "app", logging.ERROR, "x", 1, "unhandled", (), (ValueError, error, error.__traceback__)
        )
    line = JsonFormatter().format(record)
    assert '"error": "ValueError"' in line and "9000000001" not in line


def test_SEC_04_the_web_server_never_prints_raw_tracebacks(capsys):
    """uvicorn logs every crash again, with the exception text, through its own handlers."""
    server = logging.getLogger("uvicorn.error")
    own = logging.StreamHandler()
    logging.getLogger("uvicorn").addHandler(own)  # what uvicorn sets up before it loads the app
    try:
        setup_logging()
        try:
            raise ValueError("phone 9000000001")
        except ValueError:
            server.exception("Exception in ASGI application")
        printed = capsys.readouterr().err
    finally:
        logging.getLogger("uvicorn").removeHandler(own)
    assert '"error": "ValueError"' in printed
    assert "9000000001" not in printed and "Traceback" not in printed


def test_SEC_06_the_start_command_ignores_forwarded_addresses():
    """A client could fake X-Forwarded-For and get a fresh rate limit for every try."""
    package = json.loads((ROOT / "apps/api/package.json").read_text("utf-8"))
    assert "--no-proxy-headers" in package["scripts"]["dev"]


def test_OD_06_the_web_app_listens_on_this_machine_only():
    scripts = json.loads((ROOT / "apps/web/package.json").read_text("utf-8"))["scripts"]
    assert all("--hostname localhost" in scripts[name] for name in ("dev", "start"))
