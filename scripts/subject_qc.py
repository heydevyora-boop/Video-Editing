#!/usr/bin/env python3
"""Check subject-segmentation + video-matting output quality for a project.

For every scene with an alpha matte (projects/<id>/matting/<scene>/alpha.mp4),
measures: how much of the frame the subject actually covers (a near-empty or
near-full matte usually means tracking failed), and how well the matte's
footprint agrees with SAM 2.1's tracked bounding box for the same scene
(projects/<id>/segmentation/<scene>/tracks.json), as a cross-check that both
stages locked onto the same subject.

Two ways to call this:

    python scripts/subject_qc.py --project projects/<project-id>
    python scripts/subject_qc.py --alpha <alpha.mkv|mp4> --id <project-id>

`--alpha` checks one matte directly, for a video-editor job with no manifest.
Without a tracks.json there is no SAM box to compare against, so that one
check reports as not checked rather than quietly passing.
"""

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from _common import load_manifest, project_paths, qc_report_dir, write_report

MIN_COVERAGE = 0.01    # matte covering < 1% of frame -> likely lost subject
MAX_COVERAGE = 0.97    # matte covering > 97% of frame -> likely matted the background
MIN_IOU = 0.3           # matte footprint vs SAM 2.1 box agreement threshold
SAMPLE_FRAMES = 8


def mask_bbox(alpha_frame, threshold=16):
    ys, xs = np.where(alpha_frame > threshold)
    if len(xs) == 0:
        return None
    return (int(xs.min()), int(ys.min()), int(xs.max()), int(ys.max()))


def iou(box_a, box_b):
    if box_a is None or box_b is None:
        return 0.0
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0, ix2 - ix1), max(0, iy2 - iy1)
    inter = iw * ih
    area_a = max(0, ax2 - ax1) * max(0, ay2 - ay1)
    area_b = max(0, bx2 - bx1) * max(0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union else 0.0


def sample_frame_indices(total_frames, n):
    if total_frames <= 0:
        return []
    n = min(n, total_frames)
    return sorted(set(int(i * (total_frames - 1) / max(1, n - 1)) for i in range(n)))


def analyze_alpha(alpha_path, track_boxes_by_frame=None):
    cap = cv2.VideoCapture(str(alpha_path))
    if not cap.isOpened():
        return {"ok": False, "issue": f"could not open {alpha_path}"}

    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    indices = sample_frame_indices(total, SAMPLE_FRAMES)
    wanted = set(indices)
    coverages = []
    iou_scores = []

    # Read straight through and pick the wanted frames off as they pass, rather
    # than seeking to each one. Seeking into a compressed stream lands on a
    # nearby frame instead of the requested one, which silently measures the
    # wrong frame -- that mistake has already shipped a defect on this pipeline.
    idx = 0
    while wanted:
        ok, frame = cap.read()
        if not ok:
            break
        if idx in wanted:
            wanted.discard(idx)
            gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
            coverage = float(np.count_nonzero(gray > 16)) / gray.size
            coverages.append(coverage)

            if track_boxes_by_frame is not None:
                track_box = (track_boxes_by_frame.get(str(idx))
                             or track_boxes_by_frame.get(idx))
                if track_box:
                    iou_scores.append(iou(mask_bbox(gray), tuple(track_box)))
        idx += 1

    cap.release()

    if not coverages:
        return {"ok": False, "issue": "no readable frames"}

    mean_coverage = sum(coverages) / len(coverages)
    issues = []
    if mean_coverage < MIN_COVERAGE:
        issues.append(f"mean subject coverage too low ({mean_coverage:.3%}) — tracking likely lost the subject")
    if mean_coverage > MAX_COVERAGE:
        issues.append(f"mean subject coverage too high ({mean_coverage:.3%}) — may have matted the background instead")

    mean_iou = sum(iou_scores) / len(iou_scores) if iou_scores else None
    if mean_iou is not None and mean_iou < MIN_IOU:
        issues.append(f"low agreement with SAM 2.1 tracked box (mean IoU {mean_iou:.2f}) — matting may have locked onto a different subject")

    return {
        "ok": not issues,
        "sampled_frames": indices,
        "mean_coverage": round(mean_coverage, 4),
        "mean_iou_vs_tracking": round(mean_iou, 3) if mean_iou is not None else None,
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
        result = analyze_alpha(args.alpha, None)
        result["mean_iou_vs_tracking"] = None
        result["iou_checked"] = False
        report = {"project_id": project_id, "scenes_checked": 1,
                  "pass": bool(result.get("ok")), "scenes": {"main": result}}
        out = write_report(qc_report_dir(project_id) / "subject_qc.json", report)
        print(f"subject_qc: pass={report['pass']} -> {out}")
        print("  note: no tracks.json given, so matte-vs-SAM-box agreement is "
              "not checked (not assumed to pass)")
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
        out = write_report(qc_report_dir(paths["project_id"]) / "subject_qc.json", report)
        print(f"subject_qc: nothing to check -> {out}")
        return

    results = {}
    for scene_id, scene_paths in matting_scenes.items():
        alpha_path = Path(scene_paths["alpha"])
        tracks_path = paths["segmentation"] / scene_id / "tracks.json"
        track_boxes = None
        if tracks_path.exists():
            track_boxes = json.loads(tracks_path.read_text())
        results[scene_id] = analyze_alpha(alpha_path, track_boxes)

    all_pass = all(r.get("ok") for r in results.values())
    report = {
        "project_id": paths["project_id"],
        "scenes_checked": len(results),
        "pass": all_pass,
        "scenes": results,
    }
    out = write_report(qc_report_dir(paths["project_id"]) / "subject_qc.json", report)
    print(f"subject_qc: {len(results)} scene(s), pass={all_pass} -> {out}")


if __name__ == "__main__":
    main()
