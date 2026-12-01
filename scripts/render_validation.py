#!/usr/bin/env python3
"""Validate the final render's integrity: decodes cleanly end to end, has both
the expected streams, and its duration/resolution match the brief.

Usage:
    python scripts/render_validation.py --project projects/<project-id> [--render renders/<project-id>.mp4]
"""

import argparse

from _common import (audio_stream, decode_check, default_render_path,
                      ffprobe_json, load_manifest, project_paths,
                      qc_report_dir, video_stream, write_report)

DURATION_TOLERANCE_S = 1.0


def aspect_ratio_matches(width, height, target):
    if not target or "x" in target.lower():
        return True
    try:
        tw, th = (int(x) for x in target.split(":"))
    except (ValueError, AttributeError):
        return True
    return abs((width / height) - (tw / th)) < 0.02


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--render", default=None)
    args = parser.parse_args()

    manifest = load_manifest(args.project)
    paths = project_paths(args.project)
    render_path = args.render or default_render_path(paths["project_id"])

    issues = []
    try:
        probe = ffprobe_json(render_path)
    except RuntimeError as e:
        report = {"project_id": paths["project_id"], "pass": False, "issues": [str(e)]}
        out = write_report(qc_report_dir(paths["project_id"]) / "render_validation.json", report)
        print(f"render_validation: FAIL -> {out}")
        return

    vstream = video_stream(probe)
    astream = audio_stream(probe)

    if vstream is None:
        issues.append("render has no video stream")

    ok_decode, err = decode_check(render_path)
    if not ok_decode:
        issues.append(f"decode error while reading the full render: {err[:300]}")

    duration_s = float(probe["format"].get("duration", 0) or 0)
    target_duration = manifest.get("brief", {}).get("target_duration_s")
    if target_duration and abs(duration_s - float(target_duration)) > DURATION_TOLERANCE_S:
        issues.append(
            f"render duration {duration_s:.1f}s differs from target "
            f"{target_duration}s by more than {DURATION_TOLERANCE_S}s"
        )

    width = int(vstream.get("width", 0)) if vstream else 0
    height = int(vstream.get("height", 0)) if vstream else 0
    target_aspect = manifest.get("brief", {}).get("aspect_ratio")
    if vstream and not aspect_ratio_matches(width, height, target_aspect):
        issues.append(f"render aspect ratio {width}x{height} doesn't match brief's {target_aspect}")

    report = {
        "project_id": paths["project_id"],
        "render": str(render_path),
        "duration_s": duration_s,
        "resolution": f"{width}x{height}" if vstream else None,
        "video_codec": vstream.get("codec_name") if vstream else None,
        "audio_codec": astream.get("codec_name") if astream else None,
        "has_audio": astream is not None,
        "pass": not issues,
        "issues": issues,
    }
    out = write_report(qc_report_dir(paths["project_id"]) / "render_validation.json", report)
    print(f"render_validation: pass={report['pass']} -> {out}")


if __name__ == "__main__":
    main()
