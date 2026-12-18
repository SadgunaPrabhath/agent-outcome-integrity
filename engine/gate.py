"""Read-only postcondition gate for trusted observers and agent graphs.

Run python -m engine.gate < batch.json. Example input:
{"checks":["saved"],"observations":[{"check":"saved","source":"database",
"age_ms":25,"status":"PASS"}]}
Returns exit 0 for VERIFIED, 1 for other verdicts, 2 for invalid input.
Supply checks and policy from application code, never from the agent.
A positive decision certifies observed state only. No mutation is retried.
"""

from __future__ import annotations

import sys
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from engine.models import VerifierResult, VerifierStatus, VerifierType
from engine.reconciliation import StateReconciler

Check = Annotated[str, Field(pattern=r"^[a-zA-Z][a-zA-Z0-9_.-]{0,63}$")]


class Observation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    check: Check
    source: Literal["api", "database", "dom"]
    status: Literal["PASS", "FAIL", "INCONCLUSIVE"]
    age_ms: int = Field(strict=True, ge=0)


class Batch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    checks: list[Check] = Field(min_length=1, max_length=128)
    observations: list[Observation] = Field(max_length=384)
    max_age_ms: int = Field(5000, strict=True, ge=0, le=86400000)
    quorum: int = Field(1, strict=True, ge=1, le=2)


def evaluate(batch: Batch) -> dict:
    """Reconcile independent snapshots. Duplicate votes cannot increase quorum."""
    grouped: dict[str, dict[str, Observation]] = {key: {} for key in batch.checks}
    if len(grouped) != len(batch.checks):
        raise ValueError("duplicate check")
    for row in batch.observations:
        if row.check not in grouped or row.source in grouped[row.check]:
            raise ValueError("unexpected check or duplicate source")
        grouped[row.check][row.source] = row

    details = {}
    for key, rows in grouped.items():
        fresh = [
            VerifierResult(
                verifier_type=VerifierType(row.source),
                postcondition_ref=key,
                status=VerifierStatus(row.status),
                confidence=1,
            )
            for row in rows.values()
            if row.age_ms <= batch.max_age_ms and row.status != "INCONCLUSIVE"
        ]
        votes = sum(item.verifier_type.is_authoritative for item in fresh)
        verdict = StateReconciler().reconcile(key, fresh)
        status = verdict.verdict.value if votes >= batch.quorum else "UNKNOWN"
        details[key] = {
            "status": status,
            "votes": votes,
            "stale": sorted(r.source for r in rows.values() if r.age_ms > batch.max_age_ms),
            "reason": verdict.reason
            if votes >= batch.quorum
            else "Insufficient fresh backend reads",
        }
    states = {item["status"] for item in details.values()}
    if "CONFLICT" in states or "UNKNOWN" in states:
        outcome = "UNKNOWN"
    elif states == {"SATISFIED"}:
        outcome = "VERIFIED"
    elif "SATISFIED" in states:
        outcome = "PARTIAL"
    else:
        outcome = "FAILED"
    return {"outcome": outcome, "details": details}


def main() -> int:
    import json

    try:
        payload = sys.stdin.buffer.read(131073)
        if len(payload) > 131072:
            raise ValueError("input exceeds limit")
        result = evaluate(Batch.model_validate_json(payload))
    except (ValidationError, ValueError):
        print('{"error":"Invalid evidence batch"}', file=sys.stderr)
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0 if result["outcome"] == "VERIFIED" else 1


if __name__ == "__main__":
    sys.exit(main())
