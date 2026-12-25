"""Storing decisions and moving the application (SDD sections 3.1 and 10.1)."""

import json
import uuid
from datetime import timedelta

import jsonschema
import pytest
from sqlalchemy import select

from app.audit.service import hashed_event
from app.core import enums as e
from app.core import models as m
from app.core.clock import now
from app.core.errors import ApiError
from app.core.interfaces import CheckResults
from app.decision.engine import evaluate
from app.decision.policy import load_policy
from app.decision.service import decide, latest_decision
from tests.conftest import ROOT
from tests.test_decision_engine import FIELDS, checks


def make_application(db, state=e.State.CHECKING, fields=None, **columns) -> m.Application:
    row = m.Application(
        public_ref=uuid.uuid4().hex[:8],
        scenario_id="F1",
        expires_at=now() + timedelta(days=7),
        state=state,
        **columns,
    )
    db.add(row)
    db.flush()
    db.add(
        m.FieldSnapshot(application_id=row.id, version=1, fields_json={**FIELDS, **(fields or {})})
    )
    db.commit()
    return row


def decision_events(db) -> list[m.AuditEvent]:
    return list(
        db.scalars(
            select(m.AuditEvent)
            .where(m.AuditEvent.event_type == "DECISION_MADE")
            .order_by(m.AuditEvent.seq)
        )
    )


@pytest.mark.parametrize(
    ("given", "state", "event", "outcome", "codes"),
    [
        ({}, "KYC_QUEUED", "DECISION_APPROVED", "APPROVE", []),
        (
            {"bureau_score": 680},
            "CREDIT_REVIEW",
            "DECISION_REFERRED",
            "REFER",
            ["SCORE_BORDERLINE"],
        ),
        ({"bureau_score": 600}, "DECLINED", "DECISION_DECLINED", "DECLINE", ["SCORE_BELOW_MIN"]),
    ],
)
def test_section_3_1_the_outcome_moves_a_checking_application(
    db, given, state, event, outcome, codes
):
    application = make_application(db)
    row = decide(db, application, checks(**given))
    db.commit()
    db.refresh(application)
    assert application.state == state
    assert (row.outcome, row.reason_codes) == (outcome, codes)
    [audit] = decision_events(db)
    assert audit.payload_json == {
        "decision_id": str(row.id),
        "outcome": outcome,
        "policy_version": "edu-demo-1.0",
        "reason_codes": codes,
        "event": event,
        "from": "CHECKING",
        "to": state,
    }
    assert db.scalars(select(m.LedgerOutbox)).one().event_id == audit.id


def test_DEC_02_the_stored_inputs_reproduce_the_decision(db):
    application = make_application(db)
    given = checks(bureau_score=680)
    row = decide(db, application, given)
    db.commit()
    db.expire_all()
    assert row.policy_version == "edu-demo-1.0"
    assert row.input_snapshot_json == {"fields": FIELDS, "checks": given.model_dump(mode="json")}
    again = evaluate(
        row.input_snapshot_json["fields"],
        CheckResults.model_validate(row.input_snapshot_json["checks"]),
        load_policy(row.policy_version),
    )
    assert (again.outcome, again.reason_codes) == (row.outcome, row.reason_codes)
    assert again.terms.model_dump() == row.terms_json


def test_section_10_2_no_terms_are_stored_without_verified_income(db):
    application = make_application(db)
    row = decide(db, application, checks(income="UNAVAILABLE", verified_income_monthly_paise=None))
    db.commit()
    assert application.state == "CREDIT_REVIEW"
    assert db.get_one(m.DecisionRow, row.id).terms_json is None
    assert db.scalar(select(m.DecisionRow.id).where(m.DecisionRow.terms_json.is_(None))) == row.id


def test_section_10_2_an_officer_retry_adds_a_decision_and_keeps_the_state(db):
    application = make_application(db)
    first = decide(db, application, checks(bureau="UNAVAILABLE"))
    db.commit()
    assert application.state == "CREDIT_REVIEW"
    for given, outcome in (({}, "APPROVE"), ({"bureau_score": 600}, "DECLINE")):
        retry = decide(db, application, checks(**given))
        db.commit()
        db.refresh(application)
        assert application.state == "CREDIT_REVIEW"
        assert latest_decision(db, application.id).id == retry.id != first.id
        assert decision_events(db)[-1].payload_json == {
            "decision_id": str(retry.id),
            "outcome": outcome,
            "policy_version": "edu-demo-1.0",
            "reason_codes": retry.reason_codes,
        }
    assert len(db.scalars(select(m.DecisionRow)).all()) == 3


@pytest.mark.parametrize("state", ["CONFIRMING", "KYC_QUEUED", "OFFERED", "DECLINED"])
def test_section_3_1_no_decision_outside_checking_and_credit_review(db, state):
    application = make_application(db, state=state)
    with pytest.raises(ApiError) as caught:
        decide(db, application, checks())
    assert (caught.value.status, caught.value.code) == (409, "INVALID_TRANSITION")
    db.commit()
    assert db.scalars(select(m.DecisionRow)).all() == []
    assert db.scalars(select(m.AuditEvent)).all() == []


def test_section_1_7_unconfirmed_fields_never_reach_a_decision(db):
    application = make_application(db)
    # Newer than the snapshot, but not confirmed.
    db.add(
        m.FieldValue(
            application_id=application.id,
            field_key="requested_amount_paise",
            value_json={"value": 90000000},
            status=e.FieldStatus.CANDIDATE,
            source=e.FieldSource.APPLICANT_EDIT,
            version=2,
        )
    )
    row = decide(db, application, checks())
    assert row.terms_json["requested_amount_paise"] == FIELDS["requested_amount_paise"]

    without = m.Application(
        public_ref="no-snap", scenario_id="F1", expires_at=now(), state=e.State.CHECKING
    )
    db.add(without)
    db.flush()
    with pytest.raises(ApiError) as caught:
        decide(db, without, checks())
    assert caught.value.code == "FIELDS_NOT_CONFIRMED"
    assert latest_decision(db, without.id) is None


def test_CNF_05_the_newest_confirmed_snapshot_is_used(db):
    application = make_application(db)
    db.add(
        m.FieldSnapshot(
            application_id=application.id,
            version=2,
            fields_json={**FIELDS, "requested_amount_paise": 40000000},
        )
    )
    assert decide(db, application, checks()).terms_json["offer_amount_paise"] == 40000000


def test_section_14_3_the_audit_payload_has_no_amounts_or_names(db):
    application = make_application(db)
    decide(db, application, checks(bureau_score=680))
    db.commit()
    [audit] = decision_events(db)
    schema = json.loads((ROOT / "contracts/events.schema.json").read_text("utf-8"))
    jsonschema.Draft202012Validator(schema).validate(hashed_event(audit))
    text = json.dumps(audit.payload_json)
    assert "Rao" not in text and "paise" not in text and "680" not in text
