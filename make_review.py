"""Build the portable submission report from the two CLI JSON reports."""

import json
import sys
from html import escape
from pathlib import Path


def render(report, label):
    records = report["records"]
    n = len(records)
    claimed = sum(r["agent_claimed_success"] for r in records)
    verified = sum(r["aoie_outcome"] == "VERIFIED" for r in records)
    match = sum(r["correct"] for r in records)
    rejected = sum(r["false_completion"] for r in records)
    if not n or n != report["metrics"]["total_tasks"]:
        raise ValueError("Empty or incomplete benchmark")
    cards = "".join(
        f"<div><strong>{number}</strong><br>{title}</div>"
        for number, title in [
            (f"{claimed}/{n}", "Claimed success"),
            (f"{verified}/{n}", "Verified success"),
            (f"{rejected}/{claimed}" if claimed else "N/A", "Claims unverified"),
            (f"{match / n:.1%}", "Ground-truth match"),
        ]
    )
    rows = []
    for r in records:
        cells = [
            r["task_id"],
            r["scenario"],
            "Yes" if r["agent_claimed_success"] else "No",
            r["ground_truth"],
            r["aoie_outcome"],
            r["failure_class"] or "—",
        ]
        row = "".join(f"<td>{escape(x)}</td>" for x in cells)
        rows.append(f'<tr class="{"match" if r["correct"] else "miss"}">{row}</tr>')
    return f"""<section><h2>{label}</h2><small>{escape(report["generated_at"])}</small>
    <article>{cards}</article><details><summary>Inspect {n} cases</summary>
    <div class="scroll"><table><thead><tr><th>Task</th><th>Scenario</th><th>Claim</th>
    <th>Truth</th><th>Verdict</th><th>Failure class</th></tr></thead>
    <tbody>{"".join(rows)}</tbody></table></div></details></section>"""


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>AOIE | Verification results</title>
<style>
*{box-sizing:border-box}body{background:#f4f5f2;color:#172c35;font:16px/1.55 system-ui;margin:0}
main{max-width:1060px;margin:auto;padding:5vw 4vw}
header{border-top:6px solid #00765f;padding-top:20px}
small,footer{font:12px monospace;color:#44605e}
h1{font-size:clamp(32px,5vw,60px);line-height:1.06;letter-spacing:-.05em;margin:24px 0}
h2{margin:0;letter-spacing:-.03em}p{max-width:76ch}
section{background:white;border:1px solid #cdd8d5;padding:24px;margin:20px 0;border-radius:12px}
article{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:20px 0}
article div{border-left:2px solid #70c5ac;padding-left:12px;font-size:13px}
strong{font-size:30px;letter-spacing:-.04em}summary,a{color:#006859;font-weight:600;cursor:pointer}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;font-size:12px;text-align:left}
td,th{padding:9px;border-bottom:1px solid #ddd}.miss{background:#ffe8cb}
label{display:block;margin:20px 0}body:has(input:checked) .match{display:none}
@media(max-width:650px){article{grid-template-columns:1fr 1fr}section{padding:14px}}
@media print{details,label{display:none}section{break-inside:avoid}main{padding:0}h1{font-size:36px}}
</style><main><header><small>AOIE &nbsp; / &nbsp; ENGINEERING REVIEW &nbsp; / &nbsp; SADGUNA PRABHATH</small>
<h1>When a successful save<br>leaves the database unchanged</h1>
<p>AOIE checks an agent’s claim against persistent state. The scripted agent trusts the HTTP response. The form agent trusts the banner. Both can miss a failed write.</p></header>
<label><input type="checkbox"> Show only disagreements with ground truth in expanded tables</label>
REPORTS
<h2>Why the verdicts diverge</h2>
<p>In the stale-read scenario, SQLite showed the update while the API still returned
the old value. AOIE returned UNKNOWN and withheld confirmation. The amber rows show these disagreements.</p>
<p>Both suites use controlled fault injection. The form adapter simulates browser interaction over HTTP.
The suites overlap and should be interpreted separately. These figures do not estimate live LLM performance.</p>
<footer><a href="https://github.com/SadgunaPrabhath/agent-outcome-integrity">Source and reproduction steps</a>
 · Agent Outcome Integrity Engine</footer></main></html>"""


if __name__ == "__main__":
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "benchmark/reports")
    reports = [
        (json.loads((root / file).read_text(encoding="utf-8")), title)
        for file, title in [
            ("latest.json", "Scripted HTTP agent"),
            ("browser_latest.json", "Simulated form agent"),
        ]
    ]
    output = PAGE.replace("REPORTS", "".join(render(*item) for item in reports))
    Path("Review.html").write_text(output, encoding="utf-8", newline="\n")
