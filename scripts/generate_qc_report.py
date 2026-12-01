#!/usr/bin/env python3
"""Merge every QC script's output (and the review agents' findings, if present)
into one final report: qc-reports/<project-id>.json.

Run this last, after whichever of input_check.py, subject_qc.py,
flicker_check.py, caption_sync.py, audio_qc.py and render_validation.py apply
to this project have already been run (their JSON lives under
qc-reports/<project-id>/). Missing/inapplicable checks are noted, not treated
as failures.

Usage:
    python scripts/generate_qc_report.py --project projects/<project-id> [--render renders/<project-id>.mp4]
"""

import argparse
import json
from datetime import datetime, timezone

from _common import default_render_path, load_manifest, project_paths, qc_report_dir, write_report

CHECK_FILES = {
    "subject_quality": "subject_qc.json",
    "flicker": "flicker_check.json",
    "caption_sync": "caption_sync.json",
    "audio": "audio_qc.json",
    "render_integrity": "render_validation.json",
}


def load_if_present(path):
    return json.loads(path.read_text()) if path.exists() else None


def is_blocking_finding(finding):
    issue = (finding.get("issue") or "").strip().lower()
    return bool(issue) and not issue.startswith("no issues")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--render", default=None)
    args = parser.parse_args()

    manifest = load_manifest(args.project)
    paths = project_paths(args.project)
    project_id = paths["project_id"]
    render_path = args.render or default_render_path(project_id)
    report_dir = qc_report_dir(project_id)

    checks = {}
    for check_name, filename in CHECK_FILES.items():
        data = load_if_present(report_dir / filename)
        if data is None:
            checks[check_name] = {"pass": True, "skipped": True, "details": "not applicable to this project"}
        else:
            checks[check_name] = data

    input_check = load_if_present(paths["analysis"] / "input_check.json")
    if input_check is not None:
        checks["input_integrity"] = {"pass": input_check.get("all_ok", False), "details": input_check}

    findings_path = report_dir / "agent-findings.json"
    agent_findings = load_if_present(findings_path) or []
    blocking_findings = [f for f in agent_findings if is_blocking_finding(f)]

    failing_checks = [name for name, c in checks.items() if not c.get("pass", False)]
    result = "approved" if not failing_checks and not blocking_findings else "rejected"

    notes_parts = []
    if failing_checks:
        notes_parts.append(f"failed checks: {', '.join(failing_checks)}")
    if blocking_findings:
        notes_parts.append(f"{len(blocking_findings)} blocking agent finding(s)")
    notes = "; ".join(notes_parts) if notes_parts else "all applicable checks passed"

    report = {
        "project_id": project_id,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "render": str(render_path),
        "checks": checks,
        "agent_findings": agent_findings,
        "result": result,
        "notes": notes,
    }

    out_path = report_dir.parent / f"{project_id}.json"
    write_report(out_path, report)
    print(f"generate_qc_report: result={result} -> {out_path}")
    if notes_parts:
        print(f"  {notes}")


if __name__ == "__main__":
    main()
