---
name: quality-control
description: Runs the final automated and agent-reviewed QC pass on a rendered video — subject/matting quality, flicker, caption sync, audio levels, and render integrity — and writes an approve/reject report. Use after render-export produces renders/<project-id>.mp4, always, before telling the user the video is finished.
---

This is the pipeline's gate. It never fixes anything itself — it measures,
reports, and sets `approved` or `rejected` with specific, actionable reasons so
`video-production-master` knows which upstream stage to send work back to.

## 1. Run the automated scripts

All scripts live in `scripts/`, are runnable standalone, and write JSON to
`qc-reports/<project-id>/`:

```bash
python scripts/subject_qc.py      --project projects/<project-id>
python scripts/flicker_check.py   --project projects/<project-id>
python scripts/caption_sync.py    --project projects/<project-id>
python scripts/audio_qc.py        --project projects/<project-id>
python scripts/render_validation.py --project projects/<project-id>
```

Skip a script if its stage didn't run for this job (e.g. `subject_qc.py` and
`flicker_check.py` have nothing to check if `video-matting`'s manifest entry had
empty `scenes`; `caption_sync.py` has nothing to check if `speech-captions` was
skipped) — check the manifest, don't run checks against stages that produced no
output.

`caption_sync.py`, `audio_qc.py` and `render_validation.py` also run without a
manifest at all, for jobs (like `video-editor`'s) that don't use this pipeline's
`projects/<id>/` structure — see each script's own `--help` and `QC.md` at the
repo root for the full picture of which check applies to which pipeline, and
the real gaps between them (video-editor has no equivalent of
`subject_qc.py`/`flicker_check.py`; this pipeline has no equivalent of
video-editor's `caption_facesafe.py`/`text_facesafe.py` face-safety checks).

## 2. Delegate review to the subagents

The scripts catch measurable problems; the agents in `.claude/agents/` catch
things that need judgment (does this actually look/sound right, not just "is it
within numeric thresholds"):

- **`video-analyst`**: re-checks that `video-analysis`'s scene/motion read was
  accurate given what actually made it into the final render — catches cases
  where an earlier misread (wrong motion classification, missed scene) caused a
  downstream problem.
- **`visual-quality`**: reviews `subject_qc.py`/`flicker_check.py` output plus
  spot-checks actual frames for matting/compositing issues those scripts might
  miss (color mismatch between subject and background, lighting direction
  inconsistency, obvious AI-background artifacts).
- **`audio-caption-reviewer`**: reviews `caption_sync.py`/`audio_qc.py` output,
  plus whether captions are actually readable (timing, line length, no overlap
  with important visuals) and the mix sounds right, not just measures in-range.
- **`render-validator`**: reviews `render_validation.py`'s output and makes the
  final call, running `generate_qc_report.py` to assemble everything into one
  report.

Invoke each relevant agent (skip `video-analyst`/`visual-quality` if no subject
work happened; skip `audio-caption-reviewer` if there's no audio/captions),
giving each the path to `projects/<project-id>` and the specific script outputs
it should build on.

## 3. Assemble the final report

```bash
python scripts/generate_qc_report.py --project projects/<project-id> --render renders/<project-id>.mp4
```

This merges every script's JSON plus the agents' findings (pass them in, or have
`render-validator` write them to `qc-reports/<project-id>/agent-findings.json`
first) into `qc-reports/<project-id>.json`:

```json
{
  "project_id": "...",
  "generated_at": "ISO-8601",
  "render": "renders/<project-id>.mp4",
  "checks": {
    "input_integrity": { "pass": true, "details": "..." },
    "subject_quality": { "pass": true, "details": "..." },
    "flicker": { "pass": true, "max_score": 0.02, "threshold": 0.08 },
    "caption_sync": { "pass": true, "max_drift_ms": 40 },
    "audio": { "pass": true, "integrated_lufs": -16.1, "clipping_samples": 0 },
    "render_integrity": { "pass": true, "details": "..." }
  },
  "agent_findings": [ "..." ],
  "result": "approved",
  "notes": "short human-readable summary"
}
```

`result` is `"approved"` only if every applicable check passed and no agent
raised a blocking finding; otherwise `"rejected"`, with `notes` naming exactly
which checks failed.

## 4. Update the manifest

```json
"quality-control": { "status": "done", "output": "qc-reports/<project-id>.json", "result": "approved" }
```

Return control to `video-production-master`: on `"approved"`, it reports the
finished render to the user; on `"rejected"`, it reads which checks failed and
routes back to the responsible stage (see that skill's SKILL.md for the mapping
— e.g. flicker → `video-matting`, caption_sync → `speech-captions`/`motion-design`,
audio → `audio-design`, render_integrity → `render-export`). Don't re-run QC
speculatively; only after the responsible stage re-runs and produces a new render.
