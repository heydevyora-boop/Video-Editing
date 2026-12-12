#!/usr/bin/env python3
"""Turn an edit-plan JSON (see .claude/skills/video-editor/SKILL.md, step 5 —
"Assembly Code") into a runnable FFmpeg command and, optionally, execute it.

Edit-plan schema (minimum):
{
  "project_id": "listing-123",
  "resolution": "720x1280",
  "fps": 30,
  "clips": [
    {"source": "raw/clip1.mp4", "in": 0.0, "out": 4.2}
  ],
  "text_layers": [
    {"text": "HOME", "start": 1.0, "end": 2.5,
     "x": "(w-text_w)/2", "y": "h*0.12",
     "font": "assets/fonts/Anton-Regular.ttf",
     "size": 140, "color": "white",
     "border_color": "black", "border_width": 6}
  ],
  "audio": {"music": "assets/music/track.mp3", "music_volume": 0.25}
}

Clip timestamps are in the SOURCE file's own timeline (trim in/out); text layer
timestamps are in the OUTPUT timeline (after clips are concatenated) — the
script computes each clip's offset in the output automatically. The clips'
own audio (dialogue/voice) always carries through; "audio.music" optionally
mixes a background bed under it — there's no separate "voice" override since
the voice track is whatever's already in the clips.

Usage:
    python scripts/assemble.py --plan edited/<project-id>/edit-plan.json \
        --out edited/<project-id>/final.mp4 [--run]

Without --run, it only prints the ffmpeg command for review — always look at
it before running, especially the text layer timings and font paths.
"""

import argparse
import json
import shlex
import subprocess
from pathlib import Path


def build_filter_complex(plan):
    clips = plan["clips"]
    fps = plan.get("fps", 30)
    resolution = plan.get("resolution", "720x1280").split("x")
    width, height = resolution[0], resolution[1]

    filters = []
    concat_inputs = []
    offset = 0.0
    clip_offsets = []

    for i, clip in enumerate(clips):
        duration = clip["out"] - clip["in"]
        clip_offsets.append(offset)
        filters.append(
            f"[{i}:v]trim=start={clip['in']}:end={clip['out']},"
            f"setpts=PTS-STARTPTS,scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,fps={fps}[v{i}]"
        )
        filters.append(
            f"[{i}:a]atrim=start={clip['in']}:end={clip['out']},asetpts=PTS-STARTPTS[a{i}]"
        )
        concat_inputs.append(f"[v{i}][a{i}]")
        offset += duration

    filters.append(f"{''.join(concat_inputs)}concat=n={len(clips)}:v=1:a=1[vbase][abase]")

    video_label = "vbase"
    for i, layer in enumerate(plan.get("text_layers", [])):
        next_label = f"vtxt{i}"
        border = f":bordercolor={layer.get('border_color', 'black')}:borderw={layer.get('border_width', 4)}" \
            if layer.get("border_width", 4) else ""
        drawtext = (
            f"drawtext=fontfile={shlex.quote(layer['font'])}:text={shlex.quote(layer['text'])}:"
            f"fontsize={layer.get('size', 80)}:fontcolor={layer.get('color', 'white')}{border}:"
            f"x={layer.get('x', '(w-text_w)/2')}:y={layer.get('y', '(h-text_h)/2')}:"
            f"enable='between(t,{layer['start']},{layer['end']})'"
        )
        filters.append(f"[{video_label}]{drawtext}[{next_label}]")
        video_label = next_label

    return filters, video_label, "abase", clip_offsets


def build_audio_filter(plan, music_input_idx):
    """Mix the concatenated clips' own audio ([abase], already in the graph)
    with a music bed. [abase] is consumed here so it's never left as an
    unconnected filter output, which ffmpeg rejects."""
    music_volume = plan.get("audio", {}).get("music_volume", 0.25)
    return (
        f"[abase]volume=1.0[voice];"
        f"[{music_input_idx}:a]volume={music_volume}[music];"
        f"[voice][music]amix=inputs=2:duration=first:dropout_transition=2[amixed]"
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--run", action="store_true", help="actually execute ffmpeg, not just print it")
    args = parser.parse_args()

    plan = json.loads(Path(args.plan).read_text())
    clips = plan["clips"]

    filters, video_out, audio_out, clip_offsets = build_filter_complex(plan)

    cmd = ["ffmpeg", "-y"]
    for clip in clips:
        cmd += ["-i", clip["source"]]

    final_audio_label = audio_out
    audio = plan.get("audio", {})
    if audio.get("music"):
        music_idx = len(clips)
        cmd += ["-i", audio["music"]]
        filters.append(build_audio_filter(plan, music_idx))
        final_audio_label = "amixed"

    filter_complex = ";".join(filters)

    cmd += [
        "-filter_complex", filter_complex,
        "-map", f"[{video_out}]",
        "-map", f"[{final_audio_label}]",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        str(args.out),
    ]

    print("Clip offsets in output timeline (seconds):", [round(o, 2) for o in clip_offsets])
    print()
    print(" ".join(shlex.quote(c) for c in cmd))

    if args.run:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
