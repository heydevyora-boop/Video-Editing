"""Shared helpers for the QC scripts: ffprobe/ffmpeg wrappers, manifest and
report I/O. Not a skill or a CLI itself — imported by the other scripts."""

import json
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
