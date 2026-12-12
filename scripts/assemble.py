#!/usr/bin/env python3
"""Turn an edit-plan JSON (see .claude/skills/video-editor/SKILL.md, step 5 —
"Assembly Code") into a runnable FFmpeg command and, optionally, execute it.

Edit-plan schema:
{
  "project_id": "listing-123",
  "resolution": "1080x1920",
  "fps": 30,

  "clips": [
    {"shot_id": "S1", "source": "raw/clip1.mp4", "in": 20.4, "out": 21.6,
     "crop": {"x": 112, "y": 158, "w": 830, "h": 1476}}
  ],

  "grade": {
    "eq":           "contrast=1.10:saturation=0.95:gamma=1.02",
    "colorbalance": "rh=0.04:bh=-0.05",
    "curves":       "all='0/0 0.5/0.52 1/1'",
    "unsharp":      "5:5:0.4",
    "vignette":     "PI/5"
  },

  "audio": {
    "source": "raw/clip1.mp4", "in": 20.4, "out": 41.1,
    "filters": "highpass=f=80,loudnorm=I=-16:TP=-1.5:LRA=11",
    "music": "assets/music/bed.mp3", "music_volume": 0.22,
    "fade_in": 0.3, "fade_out": 0.6
  },

  "text_layers": [
    {"text": "HOME", "start": 1.0, "end": 2.5,
     "x": "(w-text_w)/2", "y": "h*0.12",
     "font": "assets/fonts/Anton-Regular.ttf",
     "size": 140, "color": "white",
     "border_color": "black", "border_width": 6,
     "shadow": {"x": 0, "y": 6, "color": "black@0.45"},
     "alpha": "min(1,(t-1.0)/0.1)"}
  ]
}

Two things worth knowing about the timelines:

* Clip `in`/`out` are in the SOURCE file's timeline. Text layer `start`/`end`
  are in the OUTPUT timeline (after the clips are concatenated); the script
  prints each clip's output offset so you can convert.
* `audio.source` makes the soundtrack ONE continuous stretch taken straight
  from the source, independent of where the video cuts. That matters when the
  video is cut from a single take: the picture can jump-cut between punch-ins
  while the dialogue runs unbroken, with no seams or clicks at the cuts. Leave
  `audio.source` out to fall back to the clips' own audio, concatenated along
  with the picture.

`crop` is applied before scaling, so it is how punch-ins are done: crop a
smaller window out of the source and let it scale back up to full frame.
Crop coordinates are in the source's *displayed* pixel space (after ffmpeg
applies any rotation metadata).

Usage:
    python scripts/assemble.py --plan edited/<project-id>/edit-plan.json \
        --out edited/<project-id>/final.mp4 [--run]

Without --run it only prints the ffmpeg command for review — always read it
before running, especially the text layer timings, crops and font paths.
"""

import argparse
import json
import shlex
import subprocess
from pathlib import Path

# Commas and colons are filtergraph syntax, so any that appear inside an
# option VALUE (an expression, a text string) have to be escaped or ffmpeg
# reads them as the next option / next filter.
def esc_expr(expr):
    return str(expr).replace("\\", "\\\\").replace(",", "\\,")


def esc_text(text):
    return (str(text).replace("\\", "\\\\").replace(":", "\\:")
            .replace("'", "\\\\\\'").replace(",", "\\,").replace("%", "\\%"))


def build_video_chain(plan):
    """One trim/crop/scale chain per clip, concatenated, then graded, then
    text layers drawn on top. Returns (filters, final_label, clip_offsets)."""
    clips = plan["clips"]
    fps = plan.get("fps", 30)
    width, height = plan.get("resolution", "1080x1920").split("x")

    filters, concat_inputs, clip_offsets = [], [], []
    offset = 0.0

    for i, clip in enumerate(clips):
        chain = ["setpts=PTS-STARTPTS"]
        crop = clip.get("crop")
        if crop:
            chain.append(f"crop={crop['w']}:{crop['h']}:{crop['x']}:{crop['y']}")
        # force_original_aspect_ratio=decrease + pad keeps anything that is not
        # already 9:16 from being stretched; a correctly-cropped clip is
        # untouched by the pad.
        chain += [f"scale={width}:{height}:force_original_aspect_ratio=decrease",
                  f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2",
                  f"setsar=1", f"fps={fps}"]
        filters.append(f"[{i}:v]{','.join(chain)}[v{i}]")
        concat_inputs.append(f"[v{i}]")
        clip_offsets.append(offset)
        offset += clip["out"] - clip["in"]

    if len(clips) > 1:
        filters.append(f"{''.join(concat_inputs)}concat=n={len(clips)}:v=1:a=0[vcat]")
        label = "vcat"
    else:
        label = "v0"

    grade = plan.get("grade") or {}
    grade_chain = [f"{name}={opts}" if opts is not True else name
                   for name, opts in grade.items() if opts]
    if grade_chain:
        filters.append(f"[{label}]{','.join(grade_chain)}[vgrade]")
        label = "vgrade"

    matte = plan.get("matte")
    if matte:
        # Text goes BEHIND the subject: the graded picture is used twice — once
        # as the backdrop the text is drawn on, once as the foreground cut out
        # by the alpha matte and laid back over the text.
        filters.append(f"[{label}]split=2[vbg][vfg]")
        label = "vbg"

    for i, layer in enumerate(plan.get("text_layers", [])):
        parts = [
            f"fontfile={layer['font']}",
            f"text='{esc_text(layer['text'])}'",
            f"fontsize={layer.get('size', 80)}",
            f"fontcolor={layer.get('color', 'white')}",
            f"x={esc_expr(layer.get('x', '(w-text_w)/2'))}",
            f"y={esc_expr(layer.get('y', '(h-text_h)/2'))}",
            f"enable='between(t\\,{layer['start']}\\,{layer['end']})'",
        ]
        if layer.get("border_width"):
            parts += [f"borderw={layer['border_width']}",
                      f"bordercolor={layer.get('border_color', 'black')}"]
        shadow = layer.get("shadow")
        if shadow:
            parts += [f"shadowx={shadow.get('x', 0)}", f"shadowy={shadow.get('y', 4)}",
                      f"shadowcolor={shadow.get('color', 'black@0.5')}"]
        if layer.get("alpha"):
            parts.append(f"alpha='{esc_expr(layer['alpha'])}'")
        if layer.get("line_spacing"):
            parts.append(f"line_spacing={layer['line_spacing']}")
        filters.append(f"[{label}]drawtext={':'.join(parts)}[vtxt{i}]")
        label = f"vtxt{i}"

    if matte:
        m_idx = matte["input_index"]
        feather = matte.get("feather", 0)
        # Clamp the matte's extremes to hard 0/255 before use. Without this a
        # near-opaque interior (254 rather than 255) lets a trace of the text
        # bleed through the subject — invisible, but it breaks the guarantee
        # that nothing is ever drawn over the face.
        chain = [f"scale={width}:{height}", "format=gray",
                 "lutyuv=y='if(gt(val,246),255,if(lt(val,9),0,val))'"]
        if feather:
            chain.append(f"gblur=sigma={feather}")
            chain.append("lutyuv=y='if(gt(val,246),255,val)'")
        filters.append(f"[{m_idx}:v]{','.join(chain)}[vmask]")
        filters.append(f"[vfg][vmask]alphamerge[vcut]")
        filters.append(f"[{label}][vcut]overlay=0:0:format=auto[vcomp]")
        label = "vcomp"

    return filters, label, clip_offsets


def build_audio_chain(plan, clips, inputs):
    """Returns (filters, label). `inputs` is the ffmpeg input list being built;
    this appends to it and returns the label carrying the finished mix."""
    audio = plan.get("audio") or {}
    filters = []
    total = sum(c["out"] - c["in"] for c in clips)

    if audio.get("source"):
        # One unbroken stretch of source audio, independent of the picture cuts.
        idx = len(inputs)
        inputs.append(["-ss", str(audio["in"]), "-t", str(round(audio["out"] - audio["in"], 3)),
                       "-i", audio["source"]])
        chain = ["asetpts=PTS-STARTPTS"]
        if audio.get("filters"):
            chain.append(audio["filters"])
        filters.append(f"[{idx}:a]{','.join(chain)}[voice]")
    else:
        # Fall back to the clips' own audio, cut in step with the picture.
        for i, clip in enumerate(clips):
            filters.append(f"[{i}:a]asetpts=PTS-STARTPTS[a{i}]")
        if len(clips) > 1:
            filters.append(f"{''.join(f'[a{i}]' for i in range(len(clips)))}"
                           f"concat=n={len(clips)}:v=0:a=1[voice]")
        else:
            filters.append("[a0]anull[voice]")

    label = "voice"
    if audio.get("music"):
        idx = len(inputs)
        inputs.append(["-i", audio["music"]])
        filters.append(f"[{idx}:a]volume={audio.get('music_volume', 0.25)},"
                       f"afade=t=out:st={max(0, total - 1.0)}:d=1.0[music]")
        filters.append(f"[{label}][music]amix=inputs=2:duration=first:"
                       f"dropout_transition=2,dynaudnorm=f=200:g=11[amix]")
        label = "amix"

    fades = []
    if audio.get("fade_in"):
        fades.append(f"afade=t=in:st=0:d={audio['fade_in']}")
    if audio.get("fade_out"):
        d = audio["fade_out"]
        fades.append(f"afade=t=out:st={round(max(0, total - d), 3)}:d={d}")
    if fades:
        filters.append(f"[{label}]{','.join(fades)}[aout]")
        label = "aout"

    return filters, label


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--run", action="store_true",
                        help="actually execute ffmpeg, not just print it")
    args = parser.parse_args()

    plan = json.loads(Path(args.plan).read_text())
    clips = plan["clips"]

    # Per-clip input seeking (-ss/-t before -i) rather than trim filters: it
    # decodes only the range each clip needs instead of the whole file.
    inputs = [["-ss", str(c["in"]), "-t", str(round(c["out"] - c["in"], 3)), "-i", c["source"]]
              for c in clips]
    if plan.get("matte"):
        plan["matte"]["input_index"] = len(inputs)
        inputs.append(["-i", plan["matte"]["source"]])

    afilters, audio_label = build_audio_chain(plan, clips, inputs)
    vfilters, video_label, clip_offsets = build_video_chain(plan)

    cmd = ["ffmpeg", "-y"]
    for spec in inputs:
        cmd += spec
    cmd += [
        "-filter_complex", ";".join(vfilters + afilters),
        "-map", f"[{video_label}]", "-map", f"[{audio_label}]",
        "-c:v", "libx264", "-preset", "slow", "-crf", "18",
        "-pix_fmt", "yuv420p", "-profile:v", "high", "-movflags", "+faststart",
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        str(args.out),
    ]

    print("Output timeline — clip offsets (seconds):")
    for clip, off in zip(clips, clip_offsets):
        print(f"  {clip.get('shot_id', '?'):<4} out {off:6.2f} -> {off + clip['out'] - clip['in']:6.2f}"
              f"   src {clip['in']:6.2f} -> {clip['out']:6.2f}"
              f"   {'punch ' + str(round(1080 / clip['crop']['w'], 2)) + 'x' if clip.get('crop') else 'wide 1.0x'}")
    print(f"  total {sum(c['out'] - c['in'] for c in clips):.2f}s")
    print()
    print(" ".join(shlex.quote(c) for c in cmd))

    if args.run:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(cmd, check=True)


if __name__ == "__main__":
    main()
