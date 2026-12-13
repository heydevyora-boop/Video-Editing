#!/usr/bin/env python3
"""Measure temporal flicker in video-matting's alpha mattes.

A good matte changes smoothly frame to frame; a flickering one (common with
motion blur, low light, or a model struggling on a scene) shows large
frame-to-frame alpha differences that will be visible as strobing/pulsing edges
once composited over a new background.

Two ways to call this, for the two pipelines that produce mattes:

    python scripts/flicker_check.py --project projects/<project-id>
    python scripts/flicker_check.py --alpha <alpha.mkv|mp4> --id <project-id>

`--project` reads every matted scene out of the manifest. `--alpha` checks one
matte file directly, for a video-editor job that has no manifest -- same
`analyze_flicker`, so there is one tested implementation of "is this matte
stable," not two.
"""

import argparse
from pathlib import Path

import cv2
import numpy as np

from _common import load_manifest, project_paths, qc_report_dir, write_report

FLICKER_THRESHOLD = 0.08   # mean normalized frame-to-frame alpha diff above this -> fail
SPIKE_THRESHOLD = 0.25      # any single-frame diff above this counts as a spike


def analyze_flicker(alpha_path):
    cap = cv2.VideoCapture(str(alpha_path))
    if not cap.isOpened():
        return {"ok": False, "issue": f"could not open {alpha_path}"}

    prev_gray = None
    diffs = []
    spikes = 0
    frame_idx = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
        if prev_gray is not None and prev_gray.shape == gray.shape:
            diff = float(np.mean(np.abs(gray - prev_gray)))
            diffs.append(diff)
            if diff > SPIKE_THRESHOLD:
                spikes += 1
        prev_gray = gray
        frame_idx += 1

    cap.release()

    if not diffs:
        return {"ok": False, "issue": "fewer than 2 readable frames"}

    mean_diff = sum(diffs) / len(diffs)
    max_diff = max(diffs)
    issues = []
    if mean_diff > FLICKER_THRESHOLD:
        issues.append(f"mean frame-to-frame alpha change too high ({mean_diff:.3f} > {FLICKER_THRESHOLD})")
    if spikes:
        issues.append(f"{spikes} frame(s) with a sudden large alpha change (possible tracking jump)")

    return {
        "ok": not issues,
        "frames_analyzed": frame_idx,
        "mean_score": round(mean_diff, 4),
        "max_score": round(max_diff, 4),
        "threshold": FLICKER_THRESHOLD,
        "spike_frames": spikes,
        "issues": issues,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project")
    parser.add_argument("--alpha", help="a single alpha matte, with no manifest")
    parser.add_argument("--id", help="project id to file the report under, with --alpha")
    args = parser.parse_args()

    if args.alpha:
        project_id = args.id or Path(args.alpha).stem
        result = analyze_flicker(args.alpha)
        report = {"project_id": project_id, "scenes_checked": 1,
                  "pass": bool(result.get("ok")), "scenes": {"main": result}}
        out = write_report(qc_report_dir(project_id) / "flicker_check.json", report)
        print(f"flicker_check: pass={report['pass']} -> {out}")
        for issue in result.get("issues", []):
            print(f"  - {issue}")
        return
    if not args.project:
        raise SystemExit("pass either --project or --alpha")

    manifest = load_manifest(args.project)
    paths = project_paths(args.project)
    matting_scenes = manifest.get("stages", {}).get("video-matting", {}).get("scenes", {})

    if not matting_scenes:
        report = {"project_id": paths["project_id"], "scenes_checked": 0,
                   "pass": True, "note": "no video-matting output for this project"}
        out = write_report(qc_report_dir(paths["project_id"]) / "flicker_check.json", report)
        print(f"flicker_check: nothing to check -> {out}")
        return

    results = {}
    for scene_id, scene_paths in matting_scenes.items():
        results[scene_id] = analyze_flicker(scene_paths["alpha"])

    all_pass = all(r.get("ok") for r in results.values())
    report = {
        "project_id": paths["project_id"],
        "scenes_checked": len(results),
        "pass": all_pass,
        "scenes": results,
    }
    out = write_report(qc_report_dir(paths["project_id"]) / "flicker_check.json", report)
    print(f"flicker_check: {len(results)} scene(s), pass={all_pass} -> {out}")


if __name__ == "__main__":
    main()
