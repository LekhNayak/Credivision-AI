"""Local hash chain (SDD 12.2). Pure functions only."""

import hashlib
from collections.abc import Iterable, Mapping
from typing import Any

import rfc8785

GENESIS_HASH = "0" * 64
HASHED_KEYS = ("application_id", "event_type", "nonce", "occurred_at", "payload", "seq")


def _reject_floats(value: Any) -> None:
    if isinstance(value, float):
        raise ValueError("Audit payloads must not contain float values")
    if isinstance(value, Mapping):
        for item in value.values():
            _reject_floats(item)
    elif isinstance(value, list | tuple):
        for item in value:
            _reject_floats(item)


def canonical_json(event: Mapping[str, Any]) -> bytes:
    return rfc8785.dumps(dict(event))


def compute_hash(prev_hash: str, event: Mapping[str, Any]) -> str:
    if set(event) != set(HASHED_KEYS):
        raise ValueError(f"The hashed event must contain exactly {HASHED_KEYS}")
    _reject_floats(event["payload"])
    return hashlib.sha256(bytes.fromhex(prev_hash) + canonical_json(event)).hexdigest()


def first_bad_seq(rows: Iterable[Mapping[str, Any]]) -> int | None:
    """Recompute the chain from the start. Return the first sequence that fails, or None."""
    prev = GENESIS_HASH
    for expected_seq, row in enumerate(rows, start=1):
        if (
            row["seq"] != expected_seq
            or row["prev_hash"] != prev
            or compute_hash(prev, {k: row[k] for k in HASHED_KEYS}) != row["event_hash"]
        ):
            return expected_seq
        prev = row["event_hash"]
    return None
