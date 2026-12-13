"""AOIE control-plane API (FastAPI).

Exposes the engine as a service: trigger runs against the demo environment, then
read back independently-verified outcomes, verification results, and evidence.
Typed request/response via Pydantic; OpenAPI docs at ``/docs``.

This is the API the dashboard consumes. It persists every run to SQLite so
results survive restarts and power the overview metrics.
"""

from __future__ import annotations

import asyncio
import json
import os
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select

from benchmark.metrics import compute_metrics
from benchmark.runners import build_record
from benchmark.service import catalog_summary, find_task, run_task_scenario
from benchmark.tasks import default_catalog
from engine.tracing import redact
from environments.demo_app import Scenario
from persistence import RunRepository, init_db, session_scope
from persistence.models import SuiteReport

REPORTS_DIR = Path("benchmark/reports")


class RunRequest(BaseModel):
    task_id: str
    scenario: Scenario = Scenario.NONE


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


def create_api_app() -> FastAPI:
    app = FastAPI(
        title="Agent Outcome Integrity Engine (AOIE)",
        version="0.1.0",
        description="Independent outcome-verification and recovery layer for AI agents.",
        lifespan=_lifespan,
    )
    token = os.environ.get("AOIE_API_TOKEN")
    if token is not None and (len(token) < 32 or not token.isascii() or not token.isalnum()):
        raise ValueError("AOIE_API_TOKEN requires at least 32 ASCII letters or digits")

    @app.middleware("http")
    async def protect(request: Request, call_next):
        if request.url.path != "/healthz" and token is not None:
            supplied = request.headers.get("authorization", "").encode()
            if not secrets.compare_digest(supplied, f"Bearer {token}".encode()):
                return JSONResponse(
                    {"detail": "Operator token required"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer", "Cache-Control": "no-store"},
                )
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/access")
    def access() -> dict[str, bool]:
        return {"protected": token is not None}

    @app.get("/catalog")
    def catalog() -> dict[str, Any]:
        return {"tasks": catalog_summary(), "scenarios": [s.value for s in Scenario]}

    @app.post("/runs")
    async def create_run(req: RunRequest) -> dict[str, Any]:
        task = find_task(req.task_id)
        if task is None:
            raise HTTPException(status_code=404, detail=f"unknown task_id {req.task_id!r}")
        result = await run_task_scenario(task, req.scenario)
        with session_scope() as session:
            RunRepository(session).save(result, scenario=req.scenario.value)
        return redact(result.model_dump(mode="json"))

    @app.get("/runs")
    def list_runs(
        limit: int = Query(100, ge=1, le=200),
        offset: int = Query(0, ge=0),
        q: str = Query("", max_length=128),
        outcome: str = "",
        flagged: bool = False,
    ) -> dict[str, Any]:
        with session_scope() as session:
            return RunRepository(session).search(limit, offset, q.strip(), outcome, flagged)

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        with session_scope() as session:
            run = RunRepository(session).get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail="run not found")
        return run

    @app.get("/runs/{run_id}/verification")
    def get_verification(run_id: str) -> dict[str, Any]:
        with session_scope() as session:
            return {"results": RunRepository(session).get_verifications(run_id)}

    @app.get("/runs/{run_id}/evidence")
    def get_evidence(run_id: str) -> dict[str, Any]:
        with session_scope() as session:
            return {"evidence": RunRepository(session).get_evidence(run_id)}

    @app.get("/metrics")
    def metrics() -> dict[str, Any]:
        with session_scope() as session:
            return RunRepository(session).aggregate_metrics()

    suite_lock = asyncio.Lock()

    @app.post("/benchmark/run")
    async def run_benchmark() -> dict[str, Any]:
        if suite_lock.locked():
            raise HTTPException(409, "A benchmark is already running")
        async with suite_lock:
            results = [
                (await run_task_scenario(task, scenario), scenario)
                for task in default_catalog()
                for scenario in task.scenarios
            ]
            records = [build_record(result, scenario) for result, scenario in results]
            report = {
                "generated_at": datetime.now(UTC).isoformat(),
                "metrics": compute_metrics(records).to_dict(),
                "records": [r.to_dict() for r in records],
            }
            with session_scope() as session:
                repo = RunRepository(session)
                for result, scenario in results:
                    repo.save(result, scenario=scenario.value)
                session.add(SuiteReport(payload=report))
            return report["metrics"]

    @app.get("/benchmark/latest")
    def latest_benchmark() -> dict[str, Any]:
        with session_scope() as session:
            latest = session.scalar(select(SuiteReport).order_by(SuiteReport.id.desc()).limit(1))
            if latest:
                return {**latest.payload, "source": "local"}
        path = REPORTS_DIR / "latest.json"
        if not path.exists():
            raise HTTPException(status_code=404, detail="no benchmark report yet")
        return {**json.loads(path.read_text(encoding="utf-8")), "source": "reference"}

    return app


app = create_api_app()
