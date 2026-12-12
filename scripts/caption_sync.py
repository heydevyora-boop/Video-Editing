#!/usr/bin/env python3
"""Check that speech-captions' word timings make sense against the final render:
captions stay within the render's duration, are sequential and non-overlapping,
and line up with where speech actually is (via ffmpeg's silencedetect) rather
than drifting into silent gaps.

Usage:
    python scripts/caption_sync.py --project projects/<project-id> [--render renders/<project-id>.mp4]
"""

import argparse
import json
import re

from _common import (default_render_path, ffmpeg_stderr, ffprobe_json,
                      load_manifest, project_paths, qc_report_dir, write_report)

MIN_SILENCE_DB = "-30dB"
MIN_SILENCE_DURATION = 0.3  # seconds


def detect_silence(path):
    """Return a list of (start_s, end_s) silence intervals using ffmpeg's silencedetect."""
    _, err = ffmpeg_stderr([
        "-i", str(path), "-af",
        f"silencedetect=noise={MIN_SILENCE_DB}:d={MIN_SILENCE_DURATION}",
        "-f", "null", "-",
    ], loglevel="info")
    starts = [float(m) for m in re.findall(r"silence_start:\s*([\-0-9.]+)", err)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*([\-0-9.]+)", err)]
    return list(zip(starts, ends[: len(starts)]))


def is_in_silence(t_s, silences):
    return any(start <= t_s <= end for start, end in silences)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--render", default=None)
    args = parser.parse_args()

    manifest = load_manifest(args.project)
    paths = project_paths(args.project)
    captions_stage = manifest.get("stages", {}).get("speech-captions", {})
    captions_path = captions_stage.get("output")

    if not captions_path:
        report = {"project_id": paths["project_id"], "pass": True,
                   "note": "no speech-captions output for this project"}
        out = write_report(qc_report_dir(paths["project_id"]) / "caption_sync.json", report)
        print(f"caption_sync: nothing to check -> {out}")
        return

    captions = json.loads(open(captions_path).read())
    render_path = args.render or default_render_path(paths["project_id"])
    render_probe = ffprobe_json(render_path)
    render_duration_s = float(render_probe["format"]["duration"])

    issues = []

    # 1. sequencing and bounds
    prev_end = -1
    for i, cap in enumerate(captions):
        if cap["endMs"] < cap["startMs"]:
            issues.append(f"caption {i} ('{cap['text']}') has endMs before startMs")
        if cap["startMs"] < prev_end - 5:  # tiny tolerance for rounding
            issues.append(f"caption {i} ('{cap['text']}') overlaps the previous caption")
        if cap["endMs"] > render_duration_s * 1000 + 200:
            issues.append(f"caption {i} ('{cap['text']}') extends past the render's duration")
        prev_end = cap["endMs"]

    # 2. drift against detected speech
    silences = detect_silence(render_path)
    drifted = []
    for cap in captions:
        start_s = cap["startMs"] / 1000.0
        if is_in_silence(start_s, silences):
            drifted.append(cap)

    if drifted:
        # report how many words start inside a silent gap; exact per-word drift
        # distance needs forced alignment, out of scope here — flag the count.
        issues.append(f"{len(drifted)} caption word(s) start inside a detected silence — captions may be drifting out of sync")

    result = {
        "project_id": paths["project_id"],
        "render_duration_s": render_duration_s,
        "caption_count": len(captions),
        "silence_intervals": len(silences),
        "words_starting_in_silence": len(drifted),
        "pass": not issues,
        "issues": issues,
    }
    out = write_report(qc_report_dir(paths["project_id"]) / "caption_sync.json", result)
    print(f"caption_sync: {len(captions)} caption(s), pass={result['pass']} -> {out}")


if __name__ == "__main__":
    main()
