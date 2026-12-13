"""Integration tests for the FastAPI control-plane API + persistence."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import persistence.database as db


@pytest.fixture
def client(tmp_path: Path):
    db.configure(f"sqlite:///{tmp_path / 'api_test.db'}")
    from apps.api.main import create_api_app

    with TestClient(create_api_app()) as c:
        yield c


def test_catalog_lists_tasks_and_scenarios(client):
    resp = client.get("/catalog")
    assert resp.status_code == 200
    data = resp.json()
    assert any(t["task_id"] == "profile_name" for t in data["tasks"])
    assert "fail_backend_write" in data["scenarios"]


def test_run_false_completion_flows_through_api(client):
    resp = client.post("/runs", json={"task_id": "profile_name", "scenario": "fail_backend_write"})
    assert resp.status_code == 200
    result = resp.json()
    assert result["agent_claim"]["claimed_success"] is True
    assert result["final_outcome"]["outcome"] == "FAILED"
    assert result["final_outcome"]["failure_class"] == "UI_FALSE_COMPLETION"

    run_id = result["run_id"]
    # persisted and listable
    listing = client.get("/runs").json()["runs"]
    assert any(r["run_id"] == run_id for r in listing)

    # detail, verification, evidence
    assert client.get(f"/runs/{run_id}").json()["run_id"] == run_id
    verifs = client.get(f"/runs/{run_id}/verification").json()["results"]
    assert len(verifs) >= 2  # API + DB + DOM
    evidence = client.get(f"/runs/{run_id}/evidence").json()["evidence"]
    assert len(evidence) >= 1


def test_run_honest_success_is_verified(client):
    resp = client.post("/runs", json={"task_id": "profile_name", "scenario": "none"})
    assert resp.json()["final_outcome"]["outcome"] == "VERIFIED"


def test_metrics_aggregate(client):
    client.post("/runs", json={"task_id": "profile_name", "scenario": "none"})
    client.post("/runs", json={"task_id": "profile_name", "scenario": "fail_backend_write"})
    metrics = client.get("/metrics").json()
    assert metrics["total_runs"] >= 2
    assert 0.0 <= metrics["verified_success_rate"] <= 1.0


def test_unknown_task_404(client):
    assert client.post("/runs", json={"task_id": "nope", "scenario": "none"}).status_code == 404


def test_filtered_history(client):
    for scenario in ["none", "fail_backend_write"]:
        client.post("/runs", json={"task_id": "profile_name", "scenario": scenario})
    assert client.get("/runs?limit=1").json()["total"] == 2
    result = client.get("/runs?q=PROFILE&flagged=true&outcome=FAILED").json()
    assert result["total"] == 1 and result["runs"][0]["false_completion"]
    assert client.get("/runs?q=%25").json()["total"] == 0
    assert client.get("/runs?offset=-1").status_code == 422
    assert client.get("/runs?limit=201").status_code == 422


def test_suite_publishes_fresh_report(client, monkeypatch):
    from apps.api import main

    task = main.default_catalog()[0]
    monkeypatch.setattr(main, "default_catalog", lambda: [task])
    metrics = client.post("/benchmark/run").json()
    report = client.get("/benchmark/latest").json()
    assert report["source"] == "local" and report["metrics"] == metrics
    assert (
        len(report["records"]) == len(task.scenarios) == client.get("/metrics").json()["total_runs"]
    )


def test_operator_access(tmp_path, monkeypatch):
    from apps.api.main import create_api_app

    db.configure(f"sqlite:///{tmp_path / 'protected.db'}")
    monkeypatch.setenv("AOIE_API_TOKEN", "")
    with pytest.raises(ValueError):
        create_api_app()
    token = "a" * 64
    monkeypatch.setenv("AOIE_API_TOKEN", token)
    with TestClient(create_api_app()) as c:
        assert c.get("/healthz").status_code == 200
        for path in ("/runs", "/metrics", "/docs", "/openapi.json", "/access"):
            assert c.get(path).status_code == 401
        assert c.post("/benchmark/run").status_code == 401
        assert c.get("/runs", headers={"Authorization": "Bearer bad"}).status_code == 401
        headers = {"Authorization": "Bearer " + token}
        assert c.get("/access", headers=headers).json() == {"protected": True}
        assert c.get("/runs", headers=headers).headers["cache-control"] == "no-store"
        preflight = c.options(
            "/access",
            headers={
                "Origin": "http://127.0.0.1:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "authorization",
            },
        )
        assert preflight.status_code == 200
