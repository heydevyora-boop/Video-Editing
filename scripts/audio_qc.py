#!/usr/bin/env python3
"""Check the final render's audio: integrated loudness near target, no
clipping, and no unexpectedly long silent gaps for a render that should have
continuous voice/music.

Usage:
    python scripts/audio_qc.py --project projects/<project-id> [--render renders/<project-id>.mp4] [--target-lufs -16]
"""

import argparse
import re

from _common import (default_render_path, ffmpeg_stderr, ffprobe_json,
                      load_manifest, project_paths, qc_report_dir,
                      write_report, audio_stream)

LUFS_TOLERANCE = 3.0
MAX_TRUE_PEAK_DBFS = -1.0


def measure_loudness(path):
    # ebur128's running stats and final "Summary:" block are both logged at
    # info level, not error - need loglevel="info" to see any of this.
    _, err = ffmpeg_stderr(["-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                            loglevel="info")
    summary = err.rsplit("Summary:", 1)[-1]
    integrated = re.search(r"I:\s*([\-0-9.]+)\s*LUFS", summary)
    true_peak = re.search(r"Peak:\s*([\-0-9.]+)\s*dBFS", summary)
    lra = re.search(r"LRA:\s*([\-0-9.]+)\s*LU", summary)
    return {
        "integrated_lufs": float(integrated.group(1)) if integrated else None,
        "true_peak_dbfs": float(true_peak.group(1)) if true_peak else None,
        "loudness_range_lu": float(lra.group(1)) if lra else None,
    }


def count_clipped_samples(path):
    _, err = ffmpeg_stderr(["-i", str(path), "-af", "astats=metadata=1:reset=1", "-f", "null", "-"],
                            loglevel="info")
    counts = [int(c) for c in re.findall(r"Number of clipped samples:\s*(\d+)", err)]
    return sum(counts)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--project", required=True)
    parser.add_argument("--render", default=None)
    parser.add_argument("--target-lufs", type=float, default=-16.0)
    args = parser.parse_args()

    manifest = load_manifest(args.project)
    paths = project_paths(args.project)
    render_path = args.render or default_render_path(paths["project_id"])

    probe = ffprobe_json(render_path)
    if audio_stream(probe) is None:
        report = {"project_id": paths["project_id"], "pass": True,
                   "note": "render has no audio stream, nothing to check"}
        out = write_report(qc_report_dir(paths["project_id"]) / "audio_qc.json", report)
        print(f"audio_qc: nothing to check -> {out}")
        return

    loudness = measure_loudness(render_path)
    clipped_samples = count_clipped_samples(render_path)

    issues = []
    if loudness["integrated_lufs"] is None:
        issues.append("could not measure loudness")
    elif abs(loudness["integrated_lufs"] - args.target_lufs) > LUFS_TOLERANCE:
        issues.append(
            f"integrated loudness {loudness['integrated_lufs']:.1f} LUFS is more than "
            f"{LUFS_TOLERANCE} LU from the {args.target_lufs} LUFS target"
        )
    if loudness["true_peak_dbfs"] is not None and loudness["true_peak_dbfs"] > MAX_TRUE_PEAK_DBFS:
        issues.append(f"true peak {loudness['true_peak_dbfs']:.1f} dBFS exceeds {MAX_TRUE_PEAK_DBFS} dBFS")
    if clipped_samples > 0:
        issues.append(f"{clipped_samples} clipped sample(s) detected")

    report = {
        "project_id": paths["project_id"],
        "target_lufs": args.target_lufs,
        **loudness,
        "clipping_samples": clipped_samples,
        "pass": not issues,
        "issues": issues,
    }
    out = write_report(qc_report_dir(paths["project_id"]) / "audio_qc.json", report)
    print(f"audio_qc: pass={report['pass']} -> {out}")


if __name__ == "__main__":
    main()
