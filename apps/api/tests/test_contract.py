"""The running API matches contracts/openapi.yaml, and every section 15.2 endpoint exists."""

import json
import re
import uuid
from pathlib import Path

import jsonschema
import pytest
import yaml

from app.core.enums import ANCHORED_EVENTS, AuditEventType, ProviderOutcome
from app.core.interfaces import (
    LedgerRecord,
    ProviderError,
    ProviderRef,
    ProviderTimeout,
)
from app.main import app
from app.manage import openapi_yaml
from app.providers import mocks
from tests.conftest import ROOT, Client
from tests.test_entry import create, open_link

CONTRACTS = Path(ROOT) / "contracts"
V1 = "/api/v1"
SECTION_15_2 = [
    "POST /links/exchange",
    "GET /me/application",
    "POST /me/consents",
    "POST /me/consents/{}/withdraw",
    "POST /me/device-checks",
    "POST /me/interviews",
    "POST /me/interviews/{}/turns",
    "POST /me/interviews/{}/end",
    "GET /me/fields",
    "PATCH /me/fields/{}",
    "POST /me/fields/confirm",
    "PUT /me/contact",
    "POST /me/documents",
    "GET /me/documents",
    "POST /me/documents/submit",
    "POST /me/coapplicant-link",
    "POST /me/income-link",
    "POST /me/kyc/join",
    "GET /me/offer",
    "POST /me/offer/acknowledge",
    "POST /me/offer/accept",
    "POST /me/loan/cooling-off-exit",
    "POST /me/withdraw",
    "POST /staff/login",
    "POST /staff/logout",
    "POST /staff/applications",
    "POST /staff/applications/{}/links",
    "GET /staff/queues/{}",
    "GET /staff/applications/{}",
    "POST /staff/applications/{}/claim",
    "POST /staff/applications/{}/credit-review",
    "POST /staff/applications/{}/kyc-sessions",
    "POST /staff/kyc-sessions/{}/complete",
    "POST /staff/applications/{}/audit-review",
    "GET /staff/applications/{}/audit/verify",
    "POST /staff/ledger/retry",
    "GET /staff/metrics",
    "POST /webhooks/livekit",
]
AT_ROOT = [
    "POST /internal/interviews/{}/turns",
    "GET /health/live",
    "GET /health/ready",
]


def test_contract_openapi_file_matches_the_running_api():
    stored = (CONTRACTS / "openapi.yaml").read_text("utf-8")
    assert stored == openapi_yaml(), "Run: uv run python -m app.manage export-openapi"


def test_section_15_2_every_endpoint_exists():
    paths = yaml.safe_load((CONTRACTS / "openapi.yaml").read_text("utf-8"))["paths"]
    actual = {
        f"{method.upper()} {re.sub(r'{[^}]+}', '{}', path)}"
        for path, item in paths.items()
        for method in item
    }
    expected = {f"{line.split()[0]} {V1}{line.split()[1]}" for line in SECTION_15_2} | set(AT_ROOT)
    assert expected <= actual, expected - actual


def test_section_15_1_every_operation_documents_the_error_shape():
    for path, item in app.openapi()["paths"].items():
        for method, operation in item.items():
            body = operation["responses"]["4XX"]["content"]["application/json"]["schema"]
            assert body["$ref"].endswith("/ErrorResponse"), (method, path)


def test_T0_unbuilt_endpoints_return_a_typed_501_or_a_real_answer(staff):
    applicant = open_link(create(staff)["link"]["url"])
    for path in ("/me/fields", "/me/documents", "/me/offer", "/me/interviews/current"):
        response = applicant.get(path)
        assert response.status_code != 500, path
        if response.status_code >= 400:
            assert set(response.json()["error"]) == {"code", "message", "request_id", "details"}
        if response.status_code == 501:
            assert response.json()["error"]["code"] == "NOT_IMPLEMENTED"


def test_section_15_1_errors_use_one_shape(client):
    for response in (
        client.get("/me/application"),
        client.get("/nope"),
        client.post("/links/exchange", json={}),
        client.get(f"/internal/interviews/{uuid.uuid4()}"),
    ):
        error = response.json()["error"]
        assert set(error) == {"code", "message", "request_id", "details"}
        assert error["request_id"] == response.headers["x-request-id"]


def test_section_15_health_endpoints(client: Client):
    assert client.get("/health/live").json() == {"ok": True}
    ready = client.get("/health/ready")
    assert (ready.status_code, ready.json()["checks"]) == (200, {"database": True, "redis": True})


def test_contract_events_schema_lists_every_event_type():
    schema = json.loads((CONTRACTS / "events.schema.json").read_text("utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    assert set(schema["properties"]["event_type"]["enum"]) == {t.value for t in AuditEventType}
    assert set(schema["x-anchored"]) == {t.value for t in ANCHORED_EVENTS}
    validator = jsonschema.Draft202012Validator(schema)
    vectors = json.loads((CONTRACTS / "fixtures/hash_chain.json").read_text("utf-8"))
    good = {
        **vectors["events"][0]["event"],
        "application_id": str(uuid.uuid4()),
    }
    validator.validate(good)
    assert not validator.is_valid({**good, "payload": {"amount": 1.5}})


def test_contract_ledger_openapi_matches_the_ledger_record():
    contract = yaml.safe_load((CONTRACTS / "ledger.openapi.yaml").read_text("utf-8"))
    assert set(contract["paths"]) == {"/anchors", "/anchors/{eventId}", "/health"}
    record = contract["components"]["schemas"]["LedgerRecord"]
    assert set(record["properties"]) == set(LedgerRecord.model_fields)
    assert set(record["required"]) == set(LedgerRecord.model_fields)
    assert record["additionalProperties"] is False


# --- Mocks (MOC-02, MOC-03) ------------------------------------------------------------------


def _ref(scenario: str) -> ProviderRef:
    return ProviderRef(
        scenario_id=scenario, role="COAPPLICANT", pan="ABCZE1234F", full_name="Ravi Rao"
    )


def test_MOC_02_mocks_are_deterministic_and_simulated():
    for scenario in mocks.scenarios():
        for provider in (mocks.MockPan(), mocks.MockDigiLocker()):
            first, second = provider.fetch(_ref(scenario)), provider.fetch(_ref(scenario))
            assert first == second and first.simulated is True


def test_MOC_02_scenarios_cover_every_outcome():
    seen = set()
    for scenario in mocks.scenarios():
        for provider in (
            mocks.MockPan(),
            mocks.MockBureau(),
            mocks.MockAccountAggregator(),
        ):
            try:
                seen.add(provider.fetch(_ref(scenario)).outcome)
            except ProviderTimeout:
                seen.add(ProviderOutcome.TIMEOUT)
            except ProviderError:
                seen.add(ProviderOutcome.ERROR)
    assert seen == set(ProviderOutcome)


@pytest.mark.parametrize(("case", "score", "income"), [("F1", 780, 6000000), ("F4", 680, 8000000)])
def test_MOC_02_fixture_scenarios_return_the_section_10_7_numbers(case, score, income):
    decision = json.loads((CONTRACTS / "fixtures/decisions.json").read_text("utf-8"))
    given = decision["cases"][case]["input"]
    bureau = mocks.MockBureau().fetch(_ref(case))
    aggregator = mocks.MockAccountAggregator().fetch(_ref(case))
    assert (bureau.score, aggregator.income_monthly_paise) == (score, income)
    assert (given["score"], given["income_monthly_paise"]) == (score, income)
    assert bureau.obligations_monthly_paise == given["obligations_monthly_paise"]
