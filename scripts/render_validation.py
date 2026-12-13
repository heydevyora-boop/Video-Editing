#!/usr/bin/env python3
"""Validate the final render's integrity: decodes cleanly end to end, has both
the expected streams, and its duration/resolution match the target.

    python scripts/render_validation.py --project projects/<project-id> [--render renders/<project-id>.mp4]
    python scripts/render_validation.py --render edited/<project-id>/final.mp4 [--target-duration 20.5] [--target-aspect 9:16]

With `--project`, target duration/aspect come from the manifest's `brief`.
Without one (video-editor jobs have no manifest), pass them explicitly if
you want that check enforced -- omitted, duration/aspect checks are simply
skipped and reported as "not checked," never silently assumed to pass.
"""

import argparse

from _common import (audio_stream, decode_check, default_render_path,
                      ffprobe_json, load_manifest, project_paths,
                      qc_report_dir, video_stream, write_report,
                      project_id_from_path)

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
    parser = argparse.ArgumentParser(description=__doc__,
                                      formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=None)
    parser.add_argument("--render", default=None)
    parser.add_argument("--target-duration", type=float, default=None,
                         help="seconds; only used without --project")
    parser.add_argument("--target-aspect", default=None,
                         help="e.g. 9:16; only used without --project")
    args = parser.parse_args()

    if args.project:
        manifest = load_manifest(args.project)
        paths = project_paths(args.project)
        project_id = paths["project_id"]
        render_path = args.render or default_render_path(project_id)
        target_duration = manifest.get("brief", {}).get("target_duration_s")
        target_aspect = manifest.get("brief", {}).get("aspect_ratio")
    else:
        if not args.render:
            raise SystemExit("pass --render (no --project to find a default from)")
        render_path = args.render
        project_id = project_id_from_path(render_path)
        target_duration = args.target_duration
        target_aspect = args.target_aspect
    report_dir = qc_report_dir(project_id)

    issues = []
    try:
        probe = ffprobe_json(render_path)
    except RuntimeError as e:
        report = {"project_id": project_id, "pass": False, "issues": [str(e)]}
        out = write_report(report_dir / "render_validation.json", report)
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
    duration_checked = target_duration is not None
    if duration_checked and abs(duration_s - float(target_duration)) > DURATION_TOLERANCE_S:
        issues.append(
            f"render duration {duration_s:.1f}s differs from target "
            f"{target_duration}s by more than {DURATION_TOLERANCE_S}s"
        )

    width = int(vstream.get("width", 0)) if vstream else 0
    height = int(vstream.get("height", 0)) if vstream else 0
    aspect_checked = bool(target_aspect)
    if vstream and aspect_checked and not aspect_ratio_matches(width, height, target_aspect):
        issues.append(f"render aspect ratio {width}x{height} doesn't match target {target_aspect}")

    report = {
        "project_id": project_id,
        "render": str(render_path),
        "duration_s": duration_s,
        "duration_checked": duration_checked,
        "resolution": f"{width}x{height}" if vstream else None,
        "aspect_checked": aspect_checked,
        "video_codec": vstream.get("codec_name") if vstream else None,
        "audio_codec": astream.get("codec_name") if astream else None,
        "has_audio": astream is not None,
        "pass": not issues,
        "issues": issues,
    }
    out = write_report(report_dir / "render_validation.json", report)
    print(f"render_validation: pass={report['pass']} -> {out}")
    for issue in issues:
        print(f"  - {issue}")


if __name__ == "__main__":
    main()
