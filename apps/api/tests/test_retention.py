"""Section 14.3: personal data is removed on time and the audit chain stays verifiable."""

from datetime import timedelta

import time_machine
from sqlalchemy import select

from app.core import enums as e
from app.core import models as m
from app.core.clock import now
from app.core.retention import purge_expired
from tests.conftest import Client
from tests.test_entry import CONTACT, consent, create, open_link


def _filled(staff, db, providers) -> m.Application:
    created = create(staff)
    client: Client = open_link(created["link"]["url"])
    consent(client)
    client.put("/me/contact", json=CONTACT)
    client.post(
        "/me/device-checks", json={"session_type": "INTERVIEW", "lat": 19.0, "lng": 72.9}
    )
    application = db.scalars(select(m.Application)).one()
    person = db.scalars(select(m.Person)).one()
    person.full_name = "Asha Rao"
    session = m.InterviewSession(
        application_id=application.id, mode=e.InterviewMode.CHAT, recording_key="recordings/a.txt"
    )
    db.add(session)
    db.flush()
    turn = m.TranscriptTurn(
        session_id=session.id,
        seq=1,
        speaker=e.Speaker.APPLICANT,
        text="I am Asha Rao",
        language=e.Language.EN,
    )
    db.add(turn)
    db.flush()
    db.add(
        m.FieldValue(
            application_id=application.id,
            field_key="applicant_name",
            value_json={"value": "Asha Rao"},
            status=e.FieldStatus.CONFIRMED,
            source=e.FieldSource.INTERVIEW,
            source_turn_id=turn.id,
            version=1,
        )
    )
    db.add(m.FieldSnapshot(application_id=application.id, version=1, fields_json={"a": "Asha"}))
    db.add(
        m.Document(
            application_id=application.id,
            person_id=person.id,
            type=e.DocumentType.PAN_CARD,
            storage_key="documents/a.png",
            sha256="0" * 64,
            mime="image/png",
            size=1,
            status=e.DocumentStatus.ACCEPTED,
            extracted_json={"name": "Asha Rao"},
        )
    )
    db.add(
        m.DecisionRow(
            application_id=application.id,
            policy_version="edu-demo-1.0",
            input_snapshot_json={"name": "Asha Rao"},
            outcome=e.DecisionOutcome.APPROVE,
            reason_codes=[],
        )
    )
    db.commit()
    for key in ("documents/a.png", "recordings/a.txt"):
        providers.storage.put(key, b"x", "image/png")
    return application


def _purge_after(db, providers, days: int) -> dict[str, int]:
    with time_machine.travel(now() + timedelta(days=days)):
        result = purge_expired(db, providers)
        db.commit()
    return result


def test_section_14_3_nothing_is_removed_before_30_days(staff, db, providers):
    _filled(staff, db, providers)
    result = _purge_after(db, providers, 29)
    assert (result["files"], result["applications"]) == (0, 0)
    assert providers.storage.path("documents/a.png").exists()


def test_section_14_3_files_go_after_30_days_and_answers_stay(staff, db, providers):
    _filled(staff, db, providers)
    assert _purge_after(db, providers, 31)["files"] == 2
    assert not providers.storage.path("documents/a.png").exists()
    assert not providers.storage.path("recordings/a.txt").exists()
    assert db.scalars(select(m.Document)).one().storage_key is None
    assert db.scalars(select(m.FieldValue)).one().value_json == {"value": "Asha Rao"}


def test_section_14_3_personal_data_goes_after_90_days(staff, db, providers, admin_engine):
    application = _filled(staff, db, providers)
    assert _purge_after(db, providers, 91)["applications"] == 1
    assert _purge_after(db, providers, 92)["applications"] == 0
    for table in (m.TranscriptTurn, m.FieldValue, m.FieldSnapshot, m.Document, m.DecisionRow):
        assert db.scalars(select(table)).all() == [], table
    person = db.scalars(select(m.Person)).one()
    assert (person.full_name, person.phone_enc, person.pan_last4) == (None, None, None)
    assert db.scalars(select(m.DeviceCheck)).one().lat is None

    from app.audit.verify import verify_application

    report = verify_application(db, application.id, providers.ledger)
    assert report.status != "TAMPERED"
    assert report.events[-1].event_type == "PERSONAL_DATA_DELETED"
    with admin_engine.connect() as conn:
        everything = "".join(
            str(conn.exec_driver_sql(f'SELECT * FROM "{t}"').all()) for t in m.Base.metadata.tables
        )
    assert "Asha" not in everything
