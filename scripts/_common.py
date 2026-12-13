"""Shared helpers for the QC scripts: ffprobe/ffmpeg wrappers, manifest and
report I/O. Not a skill or a CLI itself — imported by the other scripts.

Two pipelines use these scripts: video-production-master's manifest-driven
`projects/<id>/` jobs, and video-editor's file-path-driven `edited/<id>/`
jobs (no manifest — it works straight off raw clips and edit-plan JSON).
Where a check's logic doesn't actually depend on the manifest (caption
sequencing/drift, loudness/clipping), it belongs here as a plain function
over paths/data so either pipeline's script can call the same tested code
instead of two scripts reimplementing the same ffmpeg filter and regex."""

import json
import re
import shutil
import subprocess
from pathlib import Path


def require_tool(name):
    if shutil.which(name) is None:
        raise SystemExit(f"'{name}' was not found on PATH. Install it and retry.")


def ffprobe_json(path):
    """Run ffprobe -show_format -show_streams on a media file, return parsed JSON."""
    require_tool("ffprobe")
    result = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_format", "-show_streams", str(path)],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed on {path}: {result.stderr.strip()}")
    return json.loads(result.stdout)


def ffmpeg_stderr(args, loglevel="error"):
    """Run ffmpeg with the given extra args, return captured stderr.

    Use loglevel="info" (not the default "error") when the filter you're
    reading from writes its results at info level — ebur128, astats and
    silencedetect all log their measurements that way, not as errors.
    """
    require_tool("ffmpeg")
    result = subprocess.run(["ffmpeg", "-v", loglevel, *args], capture_output=True, text=True)
    return result.returncode, result.stderr


def decode_check(path):
    """Fully decode a media file to null output; any stderr output means a decode problem."""
    code, err = ffmpeg_stderr(["-i", str(path), "-f", "null", "-"])
    return (code == 0 and not err.strip()), err.strip()


def video_stream(probe):
    for s in probe.get("streams", []):
        if s.get("codec_type") == "video":
            return s
    return None


def audio_stream(probe):
    for s in probe.get("streams", []):
        if s.get("codec_type") == "audio":
            return s
    return None


def project_paths(project_dir):
    project_dir = Path(project_dir)
    return {
        "root": project_dir,
        "project_id": project_dir.name,
        "manifest": project_dir / "manifest.json",
        "inputs": project_dir / "inputs",
        "analysis": project_dir / "analysis",
        "segmentation": project_dir / "segmentation",
        "matting": project_dir / "matting",
        "captions": project_dir / "captions",
    }


def load_manifest(project_dir):
    paths = project_paths(project_dir)
    if not paths["manifest"].exists():
        raise SystemExit(f"No manifest at {paths['manifest']}")
    return json.loads(paths["manifest"].read_text())


def qc_report_dir(project_id, repo_root=None):
    repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parent.parent
    d = repo_root / "qc-reports" / project_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_report(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2))
    return path


def default_render_path(project_id, repo_root=None):
    repo_root = Path(repo_root) if repo_root else Path(__file__).resolve().parent.parent
    return repo_root / "renders" / f"{project_id}.mp4"


def detect_silence_intervals(path, noise_db="-30dB", min_duration=0.3):
    """List of (start_s, end_s) silence intervals via ffmpeg's silencedetect.

    A fixed threshold is fine here (unlike scripts/audio_master.py's
    self-calibrating one) because this is checking a *finished, already
    loudness-normalized* render, not raw footage of unknown level."""
    _, err = ffmpeg_stderr([
        "-i", str(path), "-af",
        f"silencedetect=noise={noise_db}:d={min_duration}",
        "-f", "null", "-",
    ], loglevel="info")
    starts = [float(m) for m in re.findall(r"silence_start:\s*([\-0-9.]+)", err)]
    ends = [float(m) for m in re.findall(r"silence_end:\s*([\-0-9.]+)", err)]
    return list(zip(starts, ends[: len(starts)]))


def check_caption_timing(captions, render_duration_s, silences):
    """Schema-agnostic caption QC: sequencing, bounds, and drift into silence.

    `captions` is a list of {"start_s": float, "end_s": float, "text": str}
    -- normalize whatever schema a caller actually stores (word-level
    Caption[] in ms, or video-editor's phrase/tier-level captions in
    seconds) into this shape before calling. Returns (issues, drifted_count).
    """
    issues = []
    prev_end = -1.0
    for i, cap in enumerate(captions):
        if cap["end_s"] < cap["start_s"]:
            issues.append(f"caption {i} ('{cap['text']}') has end before start")
        if cap["start_s"] < prev_end - 0.005:  # tiny tolerance for rounding
            issues.append(f"caption {i} ('{cap['text']}') overlaps the previous caption")
        if cap["end_s"] > render_duration_s + 0.2:
            issues.append(f"caption {i} ('{cap['text']}') extends past the render's duration")
        prev_end = cap["end_s"]

    drifted = [c for c in captions
               if any(s <= c["start_s"] <= e for s, e in silences)]
    for c in drifted:
        if c["start_s"] < 0.5:
            issues.append(
                f"caption ('{c['text']}') starts inside a detected silence at "
                f"{c['start_s']:.2f}s, but it's in the first half-second of the "
                f"render -- likely just leading room tone before speech starts, "
                f"not real drift; check by ear rather than treating this one as a bug"
            )
        else:
            issues.append(
                f"caption ('{c['text']}') starts inside a detected silence at "
                f"{c['start_s']:.2f}s -- likely drifting out of sync, not a false positive"
            )
    return issues, len(drifted)


def project_id_from_path(path):
    """Fall back to a render/caption file's own stem as the project id, for
    a video-editor job with no projects/<id>/manifest.json to read one from."""
    return Path(path).stem
