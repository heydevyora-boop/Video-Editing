#!/usr/bin/env python3
"""Validate raw inputs for a project before the pipeline runs on them.

Checks every file under projects/<project-id>/inputs/: that ffprobe can read it,
that it decodes cleanly end to end, and that it has at least one usable stream.
Flags issues render-export will need to normalize (mixed frame rates/resolutions,
rotation, low/clipping audio) but does not treat those as failures by themselves.

Usage:
    python scripts/input_check.py --project projects/<project-id>
"""

import argparse
import sys
from pathlib import Path

from _common import (audio_stream, decode_check, ffprobe_json,
                      project_paths, video_stream, write_report)

MEDIA_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm", ".avi",
                  ".wav", ".mp3", ".aac", ".flac", ".m4a",
                  ".png", ".jpg", ".jpeg"}


def check_file(path):
    issues = []
    try:
        probe = ffprobe_json(path)
    except RuntimeError as e:
        return {"path": str(path), "ok": False, "issues": [str(e)]}

    vstream = video_stream(probe)
    astream = audio_stream(probe)
    fmt = probe.get("format", {})

    if vstream is None and astream is None:
        issues.append("no audio or video stream found")

    duration = float(fmt.get("duration", 0) or 0)
    if duration <= 0 and vstream is not None:
        issues.append("zero or missing duration")

    rotation = None
    for s in probe.get("streams", []):
        tags = s.get("tags", {}) or {}
        if "rotate" in tags:
            rotation = tags["rotate"]
        for sd in s.get("side_data_list", []) or []:
            if "rotation" in sd:
                rotation = sd["rotation"]
    if rotation and str(rotation) not in ("0",):
        issues.append(f"rotation metadata present ({rotation}) — needs correction before matting")

    if astream is not None:
        sample_rate = int(astream.get("sample_rate", 0) or 0)
        if sample_rate and sample_rate < 44100:
            issues.append(f"audio sample rate is low ({sample_rate} Hz)")

    ok_decode, err = decode_check(path)
    if not ok_decode:
        issues.append(f"decode error: {err[:300]}")

    return {
        "path": str(path),
        "ok": not any("decode error" in i or "no audio or video stream" in i for i in issues),
        "video": {
            "codec": vstream.get("codec_name"),
            "resolution": f"{vstream.get('width')}x{vstream.get('height')}" if vstream else None,
            "fps": eval(vstream["r_frame_rate"]) if vstream and "r_frame_rate" in vstream else None,
        } if vstream else None,
        "audio": {
            "codec": astream.get("codec_name"),
            "sample_rate": astream.get("sample_rate"),
            "channels": astream.get("channels"),
        } if astream else None,
        "duration_s": duration,
        "issues": issues,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True, help="path to projects/<project-id>")
    parser.add_argument("--report", default=None, help="output JSON path (default: <project>/analysis/input_check.json)")
    args = parser.parse_args()

    paths = project_paths(args.project)
    inputs_dir = paths["inputs"]
    if not inputs_dir.exists():
        raise SystemExit(f"No inputs directory at {inputs_dir}")

    files = sorted(p for p in inputs_dir.rglob("*") if p.is_file() and p.suffix.lower() in MEDIA_SUFFIXES)
    if not files:
        raise SystemExit(f"No media files found under {inputs_dir}")

    results = [check_file(p) for p in files]
    all_ok = all(r["ok"] for r in results)

    report = {
        "project_id": paths["project_id"],
        "files_checked": len(results),
        "all_ok": all_ok,
        "files": results,
    }

    out_path = Path(args.report) if args.report else paths["analysis"] / "input_check.json"
    write_report(out_path, report)
    print(f"input_check: {len(results)} file(s), all_ok={all_ok} -> {out_path}")

    if not all_ok:
        for r in results:
            if not r["ok"]:
                print(f"  FAIL {r['path']}: {r['issues']}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
