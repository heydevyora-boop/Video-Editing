---
name: video-analysis
description: Analyses raw video/image/audio inputs for a project — resolution, frame rate, duration, codecs, scene cuts, camera/subject motion, and shot composition — and writes a structured report other pipeline stages read. Use this first for any job, right after input_check.py, before segmentation, matting, captioning or background work.
---

You inspect raw footage and write `projects/<project-id>/analysis/report.json`, the
report every later stage reads instead of re-probing the source files. This skill
is read-only with respect to the inputs — it never modifies or re-encodes them.

## 1. Technical probe (ffprobe)

For every video/audio file in `projects/<project-id>/inputs/`:

```bash
ffprobe -v error -print_format json -show_format -show_streams "<file>"
```

Pull out: container, video codec, resolution, frame rate, pixel format, duration,
rotation metadata, audio codec, sample rate, channel count, and audio loudness
(`ffmpeg -i <file> -af ebur128 -f null -`, read the `I:` integrated loudness line
from stderr). Flag anything `render-export` will need to normalize: mixed frame
rates or resolutions across clips, non-standard pixel formats, rotated video, audio
below -30 LUFS or clipping.

## 2. Scene detection

Use FFmpeg's scene-change filter to get cut timestamps without a heavy extra
dependency:

```bash
ffprobe -v error -show_entries frame=pts_time,pict_type \
  -of csv -f lavfi "movie='<file>',select='gt(scene,0.35)'"
```

(Lower the `0.35` threshold for footage with subtle cuts, raise it if it
over-triggers on fast pans.) Record each scene's start/end time, approximate
duration, and a one-line description of what's in frame (subject present or not,
indoor/outdoor, static or moving camera) — the description is for humans reading
the report and for `subject-segmentation`/`background-generation` deciding what
each scene needs; keep it short.

## 3. Motion and composition

For camera/subject motion, sample frames (e.g. every 0.5s via
`ffmpeg -i <file> -vf fps=2 frame_%04d.png` into a scratch dir) and compare
consecutive frames' optical flow magnitude (OpenCV `calcOpticalFlowFarneback` or a
simple frame-difference heuristic is enough — this doesn't need to be exact).
Classify each scene as `static`, `pan/tilt`, or `handheld/high-motion`. High-motion
scenes need a higher `downsample_ratio` ceiling in `video-matting` and tighter
`subject-segmentation` tracking; note that in the report.

Note framing (close-up / medium / wide) per scene by eye (read a sampled frame)
if the brief cares about shot composition; otherwise skip it to save time.

## 4. Write the report

```json
{
  "generated_at": "ISO-8601",
  "files": [
    { "path": "...", "type": "video", "resolution": "1920x1080", "fps": 29.97,
      "duration_s": 42.3, "codec": "h264", "pix_fmt": "yuv420p",
      "audio": { "codec": "aac", "sample_rate": 48000, "channels": 2, "integrated_lufs": -18.2 },
      "issues": ["rotated 90deg — needs correction before matting"] }
  ],
  "scenes": [
    { "file": "...", "start_s": 0.0, "end_s": 4.8, "motion": "static",
      "has_subject": true, "framing": "medium", "notes": "presenter facing camera, plain wall behind" }
  ],
  "recommendations": {
    "needs_rotation_fix": false,
    "needs_loudness_normalization": true,
    "mixed_frame_rates": false
  }
}
```

Update `projects/<project-id>/manifest.json`'s `stages.video-analysis` to
`{"status": "done", "output": "projects/<project-id>/analysis/report.json"}`. If
`ffprobe` reports a corrupt or unreadable file, set `status: "failed"`, list the bad
file, and stop — don't let the pipeline continue analysing a job with broken input.

## Handing off

`subject-segmentation` and `video-matting` need `scenes[].has_subject` and
`.motion`. `background-generation` needs `scenes[].notes`/framing to pick
backgrounds that match shot composition. `render-export` needs
`recommendations` to know what to normalize before final encode.
