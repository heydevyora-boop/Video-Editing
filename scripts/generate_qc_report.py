#!/usr/bin/env python3
"""Merge every QC script's output (and the review agents' findings, if present)
into one final report: qc-reports/<project-id>.json.

Run this last, after whichever checks apply to this project have already
been run (their JSON lives under qc-reports/<project-id>/). Missing/
inapplicable checks are noted, not treated as failures -- the manifest-driven
pipeline runs subject_qc.py/flicker_check.py (matting-specific, no
video-editor equivalent) alongside caption_sync.py/audio_qc.py/
render_validation.py; video-editor jobs run caption_facesafe.py or
text_facesafe.py (face-safety, no manifest-pipeline equivalent) alongside
the same caption_sync.py/audio_qc.py/render_validation.py in their
standalone (no --project) mode. Both write to the same qc-reports/<id>/
layout, so this aggregator works for either without caring which produced
what's on disk.

    python scripts/generate_qc_report.py --project projects/<project-id> [--render renders/<project-id>.mp4]
    python scripts/generate_qc_report.py --id listing-02-v5 --render renders/listing-02-v5.mp4
"""

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from _common import default_render_path, load_manifest, project_paths, qc_report_dir, write_report

CHECK_FILES = {
    "subject_quality": "subject_qc.json",
    "flicker": "flicker_check.json",
    "caption_sync": "caption_sync.json",
    "audio": "audio_qc.json",
    "render_integrity": "render_validation.json",
    "caption_facesafe": "caption_facesafe.json",
    "text_facesafe": "text_facesafe.json",
}


def load_if_present(path):
    return json.loads(path.read_text()) if path.exists() else None


def is_blocking_finding(finding):
    issue = (finding.get("issue") or "").strip().lower()
    return bool(issue) and not issue.startswith("no issues")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                      formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=None)
    parser.add_argument("--id", default=None,
                         help="project id for a video-editor job with no manifest "
                              "(reads whatever's under qc-reports/<id>/ already)")
    parser.add_argument("--render", default=None)
    args = parser.parse_args()

    if args.project:
        paths = project_paths(args.project)
        project_id = paths["project_id"]
        render_path = args.render or default_render_path(project_id)
        input_check_path = paths["analysis"] / "input_check.json"
    else:
        if not args.id:
            raise SystemExit("pass --project or --id")
        project_id = args.id
        render_path = args.render
        input_check_path = None
    report_dir = qc_report_dir(project_id)

    checks = {}
    for check_name, filename in CHECK_FILES.items():
        data = load_if_present(report_dir / filename)
        if data is None:
            checks[check_name] = {"pass": True, "skipped": True, "details": "not applicable to this project"}
        else:
            checks[check_name] = data

    if input_check_path is not None:
        input_check = load_if_present(input_check_path)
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
