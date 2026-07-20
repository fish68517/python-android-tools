from __future__ import annotations

import html
import json
from pathlib import Path

from scenario_runner.models import RunResult


def write_reports(result: RunResult, run_dir: Path) -> None:
    run_dir.mkdir(parents=True, exist_ok=True)
    result.report_dir = str(run_dir.resolve())
    json_path = run_dir / "result.json"
    html_path = run_dir / "result.html"
    json_path.write_text(
        json.dumps(result.to_dict(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    html_path.write_text(_render_html(result), encoding="utf-8")


def _render_html(result: RunResult) -> str:
    status_class = result.status.lower()
    rows = []
    for step in result.steps:
        request = json.dumps(step.request, ensure_ascii=False, indent=2)
        evidence = "\n".join(step.evidence)
        rows.append(
            "<tr>"
            f"<td>{html.escape(step.step_id)}</td>"
            f"<td>{html.escape(step.name)}</td>"
            f"<td>{html.escape(step.action)}</td>"
            f"<td class='{html.escape(step.status.lower())}'>{html.escape(step.status)}</td>"
            f"<td>{step.duration_ms}</td>"
            f"<td><details><summary>details</summary><pre>{html.escape(request)}</pre>"
            f"<pre>{html.escape(step.output)}</pre><pre class='error'>{html.escape(step.error)}</pre>"
            f"<pre>{html.escape(evidence)}</pre></details></td>"
            "</tr>"
        )
    variables = html.escape(
        json.dumps(result.variables, ensure_ascii=False, indent=2)
    )
    artifacts = "".join(
        f"<li>{html.escape(item)}</li>" for item in result.artifacts
    ) or "<li>None</li>"
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Scenario report - {html.escape(result.scenario_name)}</title>
  <style>
    body {{ font-family: Segoe UI, Arial, sans-serif; margin: 24px; color: #202124; }}
    h1 {{ margin-bottom: 8px; }}
    .summary {{ display: grid; grid-template-columns: 180px 1fr; gap: 6px 12px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 20px; }}
    th, td {{ border: 1px solid #d9dde3; padding: 8px; vertical-align: top; text-align: left; }}
    th {{ background: #f4f6f8; }}
    pre {{ white-space: pre-wrap; overflow-wrap: anywhere; max-width: 900px; }}
    .pass {{ color: #16794b; font-weight: 700; }}
    .fail {{ color: #b42318; font-weight: 700; }}
    .skipped {{ color: #806000; font-weight: 700; }}
    .error {{ color: #b42318; }}
  </style>
</head>
<body>
  <h1>{html.escape(result.scenario_name)}</h1>
  <div class="summary">
    <strong>Run ID</strong><span>{html.escape(result.run_id)}</span>
    <strong>Status</strong><span class="{status_class}">{html.escape(result.status)}</span>
    <strong>Profile</strong><span>{html.escape(result.profile)}</span>
    <strong>Started</strong><span>{html.escape(result.started_at)}</span>
    <strong>Duration</strong><span>{result.duration_ms} ms</span>
    <strong>Scenario</strong><span>{html.escape(result.scenario_path)}</span>
    <strong>Error</strong><span>{html.escape(result.error)}</span>
  </div>
  <h2>Variables</h2><pre>{variables}</pre>
  <h2>Steps</h2>
  <table>
    <thead><tr><th>ID</th><th>Name</th><th>Action</th><th>Status</th><th>Duration ms</th><th>Evidence</th></tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
  <h2>Artifacts</h2><ul>{artifacts}</ul>
</body>
</html>
"""
