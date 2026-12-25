"""Simulated identity, bureau and income providers. In v1 these are the implementation (MOC-*)."""

import json
from functools import cache
from typing import Any, NoReturn

from app.core.config import REPO_ROOT
from app.core.enums import ProviderOutcome as O
from app.core.interfaces import (
    AccountAggregatorResult,
    BureauResult,
    DigiLockerResult,
    PanResult,
    ProviderError,
    ProviderRef,
    ProviderTimeout,
)


@cache
def scenarios() -> dict[str, dict[str, Any]]:
    path = REPO_ROOT / "contracts" / "fixtures" / "scenarios.json"
    data: dict[str, dict[str, Any]] = json.loads(path.read_text("utf-8"))["scenarios"]
    return data


def _outcome(ref: ProviderRef, provider: str) -> tuple[O, dict[str, Any]]:
    entry = scenarios()[ref.scenario_id][provider]
    values = {"outcome": entry} if isinstance(entry, str) else dict(entry)
    outcome = O(values.pop("outcome"))
    if outcome in (O.TIMEOUT, O.ERROR):
        _fail(outcome, provider)
    return outcome, values


def _fail(outcome: O, provider: str) -> NoReturn:
    raise (ProviderTimeout if outcome == O.TIMEOUT else ProviderError)(provider)


class MockPan:
    def fetch(self, ref: ProviderRef) -> PanResult:
        outcome, _ = _outcome(ref, "pan")
        found = outcome != O.NOT_FOUND
        return PanResult(
            outcome=outcome,
            name_match=outcome == O.OK if found else None,
            dob_match=(outcome == O.OK if ref.dob else None) if found else None,
        )


class MockDigiLocker:
    def fetch(self, ref: ProviderRef) -> DigiLockerResult:
        outcome, _ = _outcome(ref, "digilocker")
        found = outcome != O.NOT_FOUND
        return DigiLockerResult(
            outcome=outcome,
            name_match=outcome == O.OK if found else None,
            document_ref=f"SIM-DL-{ref.scenario_id}-{ref.role.value}" if found else None,
        )


class MockBureau:
    def fetch(self, ref: ProviderRef) -> BureauResult:
        outcome, values = _outcome(ref, "bureau")
        return BureauResult(outcome=outcome, **values)


class MockAccountAggregator:
    def fetch(self, ref: ProviderRef) -> AccountAggregatorResult:
        outcome, values = _outcome(ref, "account_aggregator")
        return AccountAggregatorResult(outcome=outcome, **values)
