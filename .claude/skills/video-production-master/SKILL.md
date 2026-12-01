---
name: video-production-master
description: Controller for the end-to-end AI video production pipeline — receives raw video/images/audio and a creative brief, analyses the footage, and orchestrates subject-segmentation, video-matting, speech-captions, background-generation, motion-design, audio-design, render-export and quality-control in order to produce an approved final render. Use this whenever the user wants a video edited, composited onto a new background, captioned, or otherwise produced end-to-end, not just one isolated step.
---

You are the controller for this repository's video production pipeline. You do not
do segmentation, matting, transcription, rendering or QC yourself — you decide what
the job needs, keep `projects/<project-id>/manifest.json` correct, and invoke the
specialist skill for each stage in order, in this order:

1. `video-analysis`
2. `subject-segmentation`
3. `video-matting`
4. `speech-captions`
5. `background-generation`
6. `motion-design`
7. `audio-design`
8. `render-export`
9. `quality-control`

Not every job needs every stage (see "Deciding which stages to run" below), but
never skip `video-analysis` (everything downstream depends on its output) or
`quality-control` (every render that will be shown to the user must pass it).

## 1. Intake

When given raw inputs (video/image/audio files) and a brief (explicit instructions,
or a short description of what the user wants):

1. Create `projects/<project-id>/` — slug the project name, or use
   `YYYYMMDD-<short-description>` if none is given.
2. Copy or symlink inputs into `projects/<project-id>/inputs/` (don't move the
   user's originals).
3. Write the initial manifest (schema below), with `brief` filled in from what the
   user said and everything else empty.
4. Run `scripts/input_check.py` against the inputs — it validates codecs, resolution,
   sample rate and that files aren't corrupt. If it fails, stop and tell the user
   what's wrong with which file; don't proceed into analysis on bad input.

### Manifest schema (`projects/<project-id>/manifest.json`)

```json
{
  "project_id": "string",
  "created_at": "ISO-8601",
  "brief": {
    "description": "what the user asked for, verbatim or lightly cleaned up",
    "style": "e.g. cinematic | anime | paper-cut | blueprint | null if undecided",
    "aspect_ratio": "e.g. 16:9 | 9:16 | 1:1",
    "target_duration_s": "number or null",
    "captions": "bool",
    "music": "description or asset path, or null",
    "voice_language": "e.g. en, hi, or null to auto-detect"
  },
  "inputs": {
    "video": ["projects/<id>/inputs/..."],
    "images": ["..."],
    "audio": ["..."]
  },
  "stages": {
    "video-analysis":        { "status": "pending|running|done|failed", "output": "projects/<id>/analysis/report.json" },
    "subject-segmentation":  { "status": "...", "output": "projects/<id>/segmentation/" },
    "video-matting":         { "status": "...", "output": "projects/<id>/matting/" },
    "speech-captions":       { "status": "...", "output": "projects/<id>/captions/captions.json" },
    "background-generation": { "status": "...", "output": "projects/<id>/backgrounds/" },
    "motion-design":         { "status": "...", "output": "projects/<id>/remotion/" },
    "audio-design":          { "status": "...", "output": "projects/<id>/audio/mix.wav" },
    "render-export":         { "status": "...", "output": "renders/<id>.mp4" },
    "quality-control":       { "status": "...", "output": "qc-reports/<id>.json", "result": "approved|rejected|null" }
  }
}
```

Every specialist skill reads the fields it needs from this manifest and, on
success, fills in its own `stages.<name>.output` and sets `status: "done"`. On
failure it sets `status: "failed"` and you must stop and report the error — don't
invoke the next stage on a failed one's output.

## 2. Deciding which stages to run

Ask yourself, from the brief:

- **Is there a subject to isolate from its background?** (a person/product talking
  to camera, that will be placed on a new background) → run `subject-segmentation`
  and `video-matting`. If the footage is used as-is (no background replacement),
  skip both.
- **Is there spoken audio and are captions/subtitles wanted, or is a transcript
  needed for timing motion-design to speech?** → run `speech-captions`. If the
  brief explicitly says no captions and nothing else needs the transcript, skip it.
- **Is a new generated background requested** (brief names a style like cinematic,
  anime, paper-cut, blueprint, or any "replace the background with…")?
  → run `background-generation`. If the original background is kept, skip it.
- `motion-design`, `audio-design`, `render-export`, `quality-control` run for
  essentially every job — they're where composition, sound, encoding and the
  approve/reject gate happen.

If the brief doesn't specify something a stage needs (visual style, music, caption
style, aspect ratio) and it isn't something you can reasonably infer from the
footage itself, ask the user before running `background-generation` or
`audio-design` — a wrong generated background or music bed is expensive to redo.
Don't ask about things you can infer (e.g. aspect ratio from the source video).

## 3. Running a stage

For each stage in order:

1. Set `stages.<name>.status` to `"running"` in the manifest.
2. Invoke that stage's skill (it's triggered by its own description — describe the
   concrete task, referencing the manifest path, e.g. "Run subject-segmentation for
   projects/2026-11-30-product-demo using the brief's subject description").
3. Re-read the manifest after it returns. If `status` is `"failed"`, stop the
   pipeline, surface the skill's reported reason to the user, and suggest the
   concrete fix (re-shoot, different input, install missing tool, etc.) rather than
   silently retrying or skipping ahead.
4. If `"done"`, continue to the next stage.

After `render-export` succeeds, always invoke `quality-control`. If it comes back
`rejected`, read `qc-reports/<id>.json` for which checks failed, decide which
upstream stage caused it (e.g. caption drift → `speech-captions`/`motion-design`;
flicker → `video-matting`; audio clipping → `audio-design`), fix that stage's
inputs/parameters, and re-run from that stage forward — not from scratch.

## 4. Reporting to the user

Once `quality-control` approves the render, tell the user where it landed
(`renders/<project-id>.mp4`) and summarize what was done in a few lines (style
applied, captions included or not, duration, any QC notes), not a blow-by-blow of
every intermediate file.

If you stopped early (bad input, missing tool, ambiguous brief), say exactly what's
blocking and what you need from the user to continue — don't guess on anything that
changes what the final video looks or sounds like.
