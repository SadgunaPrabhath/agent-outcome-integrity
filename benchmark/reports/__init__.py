"""Generate matched JSON and Markdown snapshots for the benchmark CLI."""

import json
from datetime import UTC, datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from benchmark.metrics import Metrics
from benchmark.runners import BenchmarkRecord


def _publish(target: Path, content: str) -> None:
    with NamedTemporaryFile("w", encoding="utf-8", dir=target.parent, delete=False) as f:
        f.write(content)
    Path(f.name).replace(target)


def write_reports(
    records: list[BenchmarkRecord],
    metrics: Metrics,
    out_dir: str | Path,
    *,
    basename: str = "benchmark",
    latest_name: str = "latest",
) -> tuple[Path, Path]:
    directory = Path(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    stamp = now.strftime("%Y%m%dT%H%M%S%fZ")
    values = metrics.to_dict()
    report = {
        "generated_at": now.isoformat(),
        "metrics": values,
        "records": [r.to_dict() for r in records],
    }
    lines = [
        "# AOIE benchmark report",
        "",
        f"Generated {now.isoformat()}",
        "",
        "Controlled scenarios with known ground truth. Rates are fractions from 0 to 1.",
        "",
        "| Metric | Value |",
        "| --- | ---: |",
    ]
    for key, value in values.items():
        label = key.replace("_", " ").capitalize()
        if isinstance(value, dict):
            lines.extend(f"| {label} / {k} | {v} |" for k, v in value.items())
        else:
            lines.append(f"| {label} | {value if value is not None else 'N/A'} |")
    lines.extend([
        "", "## Individual results", "",
        "| Adapter | Task | Scenario | Claimed | Truth | Verdict | Match |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ])
    for r in records:
        lines.append(
            f"| {r.adapter_name} | {r.task_id} | {r.scenario} | {r.agent_claimed_success} "
            f"| {r.ground_truth} | {r.aoie_outcome} | {r.correct} |"
        )
    snapshot = directory / f"{basename}_{stamp}"
    for suffix, content in [
        (".json", json.dumps(report, indent=2) + "\n"),
        (".md", "\n".join(lines) + "\n"),
    ]:
        _publish(snapshot.with_suffix(suffix), content)
        _publish(directory / (latest_name + suffix), content)
    return snapshot.with_suffix(".json"), snapshot.with_suffix(".md")
