"""Read-only verification of a claimed update in a trusted SQLite database."""

import argparse
import asyncio
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

from adapters.base.adapter import AdapterResult, AgentAdapter
from engine.execution.context import RunContext, StateSource
from engine.models import (
    AgentClaim,
    Observation,
    Outcome,
    Postcondition,
    PostconditionType,
    RecoveryPolicyConfig,
    TargetRef,
    TaskSpec,
    VerifierType,
)
from engine.orchestrator import Orchestrator
from engine.orchestrator.result import RunResult


class ReportedSuccess(AgentAdapter):
    name = "external-claim"

    async def initialize(self, ctx):
        pass

    async def execute(self, task):
        return AdapterResult(claim=AgentClaim(claimed_success=True))

    def get_trace(self):
        return []


class ColumnSource(StateSource):
    verifier_type = VerifierType.DATABASE

    def __init__(self, path: Path, table: str, key: str, column: str):
        for name in (table, key, column):
            if not re.fullmatch(r"[a-zA-Z_][a-zA-Z_0-9]*", name):
                raise ValueError("Expected a simple SQLite identifier")
        self.path = path
        self.query = f"SELECT [{column}] FROM [{table}] WHERE [{key}] = ? LIMIT 2"

    def lookup(self, value):
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return db.execute(self.query, (value,)).fetchall()

    async def read(self, pc, target):
        source = f"sqlite:{target.entity}.{pc.field}"
        try:
            rows = await asyncio.to_thread(self.lookup, target.entity_id)
        except sqlite3.Error:
            return Observation(
                observer_type=self.verifier_type, source=source, error="Read unavailable"
            )
        if len(rows) != 1 or not isinstance(rows[0][0], str):
            return Observation(
                observer_type=self.verifier_type,
                source=source,
                error="Expected exactly one text value",
            )
        return Observation(
            observer_type=self.verifier_type, source=source, state={pc.field: rows[0][0]}
        )


async def verify_update(
    path: Path, table: str, key: str, record: str, column: str, expected: str
) -> RunResult:
    """Verify a completed external action without performing it again."""
    source = ColumnSource(path, table, key, column)
    task = TaskSpec(
        task_id=f"check_{table}_{column}"[:128],
        description="Verify a reported update",
        target=TargetRef(entity=table, entity_id=record),
        expected_postconditions=[
            Postcondition(
                ref="stored_value",
                type=PostconditionType.FIELD_EQUALS,
                entity=table,
                field=column,
                expected=expected,
                verification_methods=[VerifierType.DATABASE],
            )
        ],
        recovery_policy=RecoveryPolicyConfig(max_retries=0),
    )
    ctx = RunContext(task=task)
    ctx.register_source(source)
    return await Orchestrator(ReportedSuccess()).run(ctx)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    for name in ("table", "key", "record", "column", "expected"):
        parser.add_argument(name)
    parser.add_argument("--save", action="store_true", help="Store values in AOIE history")
    args = vars(parser.parse_args())
    save = args.pop("save")
    try:
        result = asyncio.run(verify_update(**args))
    except ValueError as exc:
        parser.error(str(exc))
    if save:
        from persistence import RunRepository, init_db, session_scope

        init_db()
        with session_scope() as session:
            RunRepository(session).save(result, scenario="external")
    outcome = result.final_outcome.outcome
    print(json.dumps({"run_id": result.run_id, "outcome": outcome.value, "saved": save}))
    return 0 if outcome is Outcome.VERIFIED else 1 if outcome is Outcome.FAILED else 2


if __name__ == "__main__":
    raise SystemExit(main())
