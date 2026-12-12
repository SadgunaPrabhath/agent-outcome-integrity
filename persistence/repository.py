"""RunRepository — persist and query orchestrated runs."""

from __future__ import annotations

from datetime import UTC
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from engine.orchestrator.result import RunResult
from engine.tracing import redact
from persistence.models import (
    EvidenceRow,
    RecoveryAttemptRow,
    RunRow,
    VerificationResultRow,
)


class RunRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def save(self, result: RunResult, scenario: str | None = None) -> RunRow:
        row = RunRow(
            run_id=result.run_id,
            task_id=result.task_id,
            adapter_name=result.adapter_name,
            scenario=scenario,
            agent_claimed_success=result.agent_claim.claimed_success,
            final_outcome=result.final_outcome.outcome.value,
            failure_class=(
                result.final_outcome.failure_class.value
                if result.final_outcome.failure_class
                else None
            ),
            false_completion=result.false_completion,
            confidence=result.final_outcome.confidence,
            recovered=result.recovered,
            recovery_attempts=result.recovery_history.count,
            started_at=result.started_at,
            ended_at=result.ended_at,
            error=result.error,
            result_json=redact(result.model_dump(mode="json")),
        )

        # Normalized rows come from the final verification round.
        final_round = result.rounds[-1] if result.rounds else None
        if final_round is not None:
            for vr in final_round.report.results:
                row.verifications.append(
                    VerificationResultRow(
                        postcondition_ref=vr.postcondition_ref,
                        verifier_type=vr.verifier_type.value,
                        status=vr.status.value,
                        expected=_s(vr.expected),
                        observed=_s(vr.observed),
                        confidence=vr.confidence,
                        latency_ms=vr.latency_ms,
                        evidence_id=vr.evidence_id,
                    )
                )

        seen: set[str] = set()
        for ev in result.evidence:
            if ev.id in seen:
                continue
            seen.add(ev.id)
            row.evidences.append(
                EvidenceRow(
                    content_hash=ev.id,
                    verifier_type=ev.verifier_type.value,
                    source=ev.source,
                    expected_state=_s(ev.expected_state),
                    observed_state=_s(ev.observed_state),
                    confidence=ev.confidence,
                    payload_json=redact(ev.model_dump(mode="json")),
                )
            )

        for att in result.recovery_history.attempts:
            row.recoveries.append(
                RecoveryAttemptRow(
                    attempt_no=att.attempt_no,
                    strategy=att.strategy.value,
                    reason=att.reason,
                    idempotency_safe=att.idempotency_safe,
                    executed=att.executed,
                    outcome_after=att.outcome_after,
                )
            )

        self.session.merge(row)
        self.session.flush()
        return row

    # --- queries -------------------------------------------------------------
    def list_runs(self, limit=100, offset=0, **filters):
        return self.search(limit, offset, **filters)["runs"]

    def search(
        self, limit: int, offset: int, q: str = "", outcome: str = "", flagged: bool = False
    ) -> dict[str, Any]:
        stmt = select(RunRow)
        if q:
            stmt = stmt.where(
                RunRow.task_id.icontains(q, autoescape=True)
                | RunRow.scenario.icontains(q, autoescape=True)
                | RunRow.run_id.icontains(q, autoescape=True)
            )
        if outcome:
            stmt = stmt.where(RunRow.final_outcome == outcome)
        if flagged:
            stmt = stmt.where(RunRow.false_completion.is_(True))
        count = self.session.scalar(stmt.with_only_columns(func.count(RunRow.run_id)))
        page = (
            stmt.options(defer(RunRow.result_json))
            .order_by(RunRow.started_at.desc(), RunRow.run_id.desc())
            .limit(limit)
            .offset(offset)
        )
        return {"runs": [_summary(r) for r in self.session.scalars(page)], "total": count}

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        row = self.session.get(RunRow, run_id)
        return row.result_json if row else None

    def get_verifications(self, run_id: str) -> list[dict[str, Any]]:
        stmt = select(VerificationResultRow).where(VerificationResultRow.run_id == run_id)
        return [
            {
                "postcondition_ref": v.postcondition_ref,
                "verifier_type": v.verifier_type,
                "status": v.status,
                "expected": v.expected,
                "observed": v.observed,
                "confidence": v.confidence,
                "latency_ms": v.latency_ms,
                "evidence_id": v.evidence_id,
            }
            for v in self.session.scalars(stmt)
        ]

    def get_evidence(self, run_id: str) -> list[dict[str, Any]]:
        stmt = select(EvidenceRow).where(EvidenceRow.run_id == run_id)
        return [e.payload_json for e in self.session.scalars(stmt)]

    def aggregate_metrics(self) -> dict[str, Any]:
        def counts(column):
            return dict(self.session.execute(select(column, func.count()).group_by(column)).all())

        outcome_counts = counts(RunRow.final_outcome)
        n = sum(outcome_counts.values())
        if not n:
            return {"total_runs": 0}
        failure_counts = counts(RunRow.failure_class)
        failure_counts.pop(None, None)
        apparent = counts(RunRow.agent_claimed_success).get(True, 0)
        verified = outcome_counts.get("VERIFIED", 0)
        false_completions = counts(RunRow.false_completion).get(True, 0)
        return {
            "total_runs": n,
            "apparent_success_rate": round(apparent / n, 4),
            "verified_success_rate": round(verified / n, 4),
            "false_completion_rate": round(false_completions / apparent, 4) if apparent else None,
            "outcome_integrity": round(verified / n, 4),
            "recovered_runs": counts(RunRow.recovered).get(True, 0),
            "outcome_counts": outcome_counts,
            "failure_class_counts": failure_counts,
        }


def _s(value: Any) -> str | None:
    return None if value is None else str(value)


def _summary(r: RunRow) -> dict[str, Any]:
    return {
        "run_id": r.run_id,
        "task_id": r.task_id,
        "adapter_name": r.adapter_name,
        "scenario": r.scenario,
        "agent_claimed_success": r.agent_claimed_success,
        "final_outcome": r.final_outcome,
        "failure_class": r.failure_class,
        "false_completion": r.false_completion,
        "confidence": r.confidence,
        "recovered": r.recovered,
        "recovery_attempts": r.recovery_attempts,
        "started_at": r.started_at.replace(tzinfo=UTC).isoformat() if r.started_at else None,
        "ended_at": r.ended_at.replace(tzinfo=UTC).isoformat() if r.ended_at else None,
    }
