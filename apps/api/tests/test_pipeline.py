"""The worker's CHECKING step (SDD 3.1, D-03)."""

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.core import pipeline
from app.core.clock import now
from app.core.enums import State
from app.core.models import Application


@pytest.fixture
def waiting(db) -> list[Application]:
    rows = [
        Application(
            public_ref=f"CV-{i}",
            scenario_id="F1",
            state=State.CHECKING,
            state_changed_at=now() - timedelta(minutes=10 - i),
            expires_at=now() + timedelta(days=7),
        )
        for i in range(3)
    ]
    db.add_all(rows)
    db.commit()
    return rows


def test_MOC_04_one_failing_case_does_not_block_the_others(db, waiting, providers, monkeypatch):
    def decide(session, application, providers):
        application.scenario_id = "touched"
        session.flush()
        if application.public_ref == "CV-0":  # the oldest case always fails
            raise RuntimeError("broken case")
        application.state = State.CREDIT_REVIEW

    monkeypatch.setattr(pipeline, "check_and_decide", decide)
    assert pipeline.advance_checking(db, providers) == 2
    db.commit()
    db.expire_all()
    rows = {r.public_ref: r for r in db.scalars(select(Application))}
    assert (rows["CV-0"].state, rows["CV-0"].scenario_id) == ("CHECKING", "F1")  # rolled back
    assert {rows["CV-1"].state, rows["CV-2"].state} == {"CREDIT_REVIEW"}
