import json
from pathlib import Path

import pytest

from app.audit.chain import GENESIS_HASH, canonical_json, compute_hash, first_bad_seq

VECTORS = json.loads(
    (Path(__file__).parents[3] / "contracts/fixtures/hash_chain.json").read_text("utf-8")
)


def _chain() -> list[dict]:
    prev, rows = GENESIS_HASH, []
    for item in VECTORS["events"]:
        rows.append({**item["event"], "prev_hash": prev, "event_hash": item["event_hash"]})
        prev = item["event_hash"]
    return rows


def test_section_12_2_hash_vectors_match():
    prev = GENESIS_HASH
    for item in VECTORS["events"]:
        prev = compute_hash(prev, item["event"])
        assert prev == item["event_hash"]


def test_section_12_2_canonical_json_sorts_keys_and_keeps_unicode():
    assert canonical_json({"b": 1, "a": "हिं"}) == '{"a":"हिं","b":1}'.encode()


@pytest.mark.parametrize("payload", [{"x": 1.5}, {"x": {"y": [0.1]}}])
def test_section_12_2_floats_are_rejected(payload):
    with pytest.raises(ValueError, match="float"):
        compute_hash(GENESIS_HASH, {**VECTORS["events"][0]["event"], "payload": payload})


def test_section_12_2_hashed_event_has_exactly_the_specified_keys():
    with pytest.raises(ValueError, match="exactly"):
        compute_hash(GENESIS_HASH, {**VECTORS["events"][0]["event"], "extra": 1})


def test_LED_05_intact_chain_has_no_bad_sequence():
    assert first_bad_seq(_chain()) is None


def test_LED_05_edited_payload_reports_its_own_sequence():
    rows = _chain()
    rows[1]["payload"] = {"version": 2}
    assert first_bad_seq(rows) == 2


def test_LED_05_rehashed_event_breaks_the_next_link():
    rows = _chain()
    rows[0]["payload"] = {"purpose": "LOCATION"}
    rows[0]["event_hash"] = compute_hash(
        GENESIS_HASH, {k: rows[0][k] for k in VECTORS["events"][0]["event"]}
    )
    assert first_bad_seq(rows) == 2


def test_LED_05_missing_event_is_detected():
    assert first_bad_seq(_chain()[1:]) == 1
