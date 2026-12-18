"""Regression matrix for the opt-in policy gate."""

import json
import subprocess
import sys

import pytest

from engine.gate import Batch, evaluate


def read(source="database", status="PASS", age_ms=0, check="saved"):
    return {"source": source, "status": status, "age_ms": age_ms, "check": check}


CASES = [
    ("single", [read()], "VERIFIED", {}),
    ("quorum", [read(), read("api")], "VERIFIED", {"quorum": 2}),
    ("stale", [read(age_ms=5001)], "UNKNOWN", {}),
    ("boundary", [read(age_ms=5000)], "VERIFIED", {}),
    ("conflict", [read(), read("api", "FAIL")], "UNKNOWN", {}),
    ("dom", [read("dom")], "UNKNOWN", {}),
    ("false_claim", [read("dom"), read("api", "FAIL")], "FAILED", {}),
    (
        "partial",
        [read(), read(check="sent", status="FAIL")],
        "PARTIAL",
        {"checks": ["saved", "sent"]},
    ),
    ("incomplete", [read()], "UNKNOWN", {"checks": ["saved", "sent"]}),
    ("transient", [read("api", "INCONCLUSIVE"), read()], "UNKNOWN", {"quorum": 2}),
    ("no_reads", [], "UNKNOWN", {}),
]


@pytest.mark.parametrize("name,rows,outcome,policy", CASES)
def test_gate(name, rows, outcome, policy):
    batch = Batch(**{"checks": ["saved"], "observations": rows, **policy})
    assert evaluate(batch)["outcome"] == outcome, name


@pytest.mark.parametrize("rows", [[read(), read()], [read(age_ms=-1)], [read(check="other")]])
def test_bad_data(rows):
    with pytest.raises(ValueError):
        evaluate(Batch(checks=["saved"], observations=rows))


@pytest.mark.parametrize("rows,code", [([read()], 0), ([], 1), ([read(), read()], 2)])
def test_cli(rows, code):
    response = subprocess.run(
        [sys.executable, "-m", "engine.gate"],
        check=False,
        text=True,
        capture_output=True,
        input=json.dumps({"checks": ["saved"], "observations": rows}),
    )
    assert response.returncode == code
    assert json.loads(response.stdout or response.stderr)
