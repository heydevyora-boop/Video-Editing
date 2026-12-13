# Quality control — one engine, two pipelines

This repo runs two different editing pipelines (`video-production-master`'s
manifest-driven `projects/<id>/` jobs, and `video-editor`'s file-path-driven
`edited/<id>/` jobs). They used to each have their own QC scripts with no
relationship to each other — some of that was real: the two pipelines
produce genuinely different things to check (one does SAM 2.1/RVM
segmentation and matting, the other doesn't; one does face-safe caption
compositing from the start, the other does too but with a different
technique). Some of it wasn't: `audio_qc.py`'s manifest requirement, for
example, loaded a manifest it never actually read — pure friction, not a
real difference in what needed checking.

This file is the actual state after sorting that out: which check lives
where, which checks are shared, and which gaps are real rather than just
undocumented.

## Shared checks — one script, either pipeline

These three scripts work two ways: `--project projects/<id>` for the
manifest pipeline, or standalone (`--render <file>`, plus whatever the check
needs — `--captions <file>` for caption_sync) for a video-editor job. Either
way they write to `qc-reports/<project-id>/<check>.json`, same schema, same
tested code path (`scripts/_common.py`'s `check_caption_timing`,
`detect_silence_intervals`, etc. — not two copies of the same ffmpeg filter
and regex in two files).

| Script | Checks | Manifest mode | Standalone mode |
|---|---|---|---|
| `audio_qc.py` | loudness near target, no clipping | `--project <dir>` | `--render <file> [--target-lufs N]` |
| `render_validation.py` | decodes cleanly, has expected streams, duration/aspect match target | `--project <dir>` (target from manifest's `brief`) | `--render <file> [--target-duration N] [--target-aspect W:H]` (target optional — omitted means that sub-check is skipped and reported as `*_checked: false`, never silently assumed to pass) |
| `caption_sync.py` | caption sequencing/bounds, drift into detected silence | `--project <dir>` (reads word-level `Caption[]` from the manifest's `speech-captions` stage) | `--captions <file> --render <file>` (reads video-editor's phrase/tier-level caption JSON) |
| `generate_qc_report.py` | aggregates whichever of the above (+ matting/face-safety checks, if present) into one `qc-reports/<id>.json` | `--project <dir> --render <file>` | `--id <any-string> --render <file>` |

**Verified on real data, not synthetic fixtures**: ran all four standalone
against the actual shipped `renders/listing-02-v5.mp4` + its real
`captions-v5-placed.json`. This caught a genuine, previously-unknown sync
problem: the "at our" caption (14.96–15.76s) starts inside a detected
silence gap at 14.96s — independently corroborating what forced alignment
(`caption_align.py`, see `styles/captions-modern.md`) separately found wrong
with this exact phrase. Two different methods, same answer, on a problem
that had shipped without either system in place to catch it.

## Pipeline-specific checks — no honest way to unify these

| Script | Pipeline | Why it doesn't generalize |
|---|---|---|
| `subject_qc.py` | manifest only | Needs SAM 2.1's `tracks.json` + RVM's `alpha.mp4` per scene — video-editor doesn't segment/matte through this pipeline's manifest structure at all (it calls `matte.py` directly on a whole clip, no per-scene tracking data in this shape). |
| `flicker_check.py` | manifest only | Same reason — measures alpha-matte flicker, and only the manifest pipeline produces a per-scene alpha matte in this structure. |
| `caption_facesafe.py` | video-editor only | Checks a caption layer's own alpha channel against a face-track box, for captions composited **in front of** the subject. The manifest pipeline's `motion-design` skill composites captions via Remotion directly; there's currently no equivalent frame-level proof step for it — a real gap, not a stylistic difference, worth closing if/when that pipeline ships a job with on-screen text over a subject. |
| `text_facesafe.py` | video-editor only | Same face-safety guarantee, for the **text-behind-subject** technique (diffs two lossless renders with/without the caption layer). Same gap on the manifest-pipeline side. |
| `facetrack.py` | video-editor only | Produces the per-frame face box `caption_facesafe.py`/`place_captions.py` need. The manifest pipeline gets subject location from SAM 2.1's tracking instead — different source for the same underlying need, not a gap. |
| `input_check.py` | manifest only | Validates `projects/<id>/inputs/`; video-editor works straight off whatever's in `raw/` without a staged inputs folder, so there's nothing analogous to check at this step (its own Step 1 analysis functions as the input check — see `.claude/skills/video-editor/SKILL.md`). |

## The real gap worth naming plainly

**Face-safety has no check at all in the manifest pipeline.** If a future
`video-production-master` job composites captions over a matted subject
(which `motion-design`'s SKILL.md already describes doing), nothing
currently proves text didn't land on a face the way `caption_facesafe.py`/
`text_facesafe.py` do for video-editor. This isn't something to paper over
with a fake shared abstraction — the right fix, when that job actually
exists to test against, is probably adapting `caption_facesafe.py`'s
alpha-channel-diff approach (it doesn't actually care which pipeline
produced the caption layer or the matte, just that both exist as files) to
read the manifest pipeline's output paths instead of video-editor's. Flagged
here rather than built speculatively, per this project's own rule about not
building untested pipeline stages ahead of a real job needing them.

## Convention for new checks

Write to `qc_report_dir(project_id) / "<check_name>.json"` (from
`scripts/_common.py`) with at minimum a `"pass": bool` key, and
`generate_qc_report.py` picks it up automatically — add its filename to
`CHECK_FILES` there. `caption_facesafe.py`/`text_facesafe.py` predate this
convention and take an explicit `--report <path>`; point that at
`qc-reports/<project-id>/caption_facesafe.json` (or `text_facesafe.json`) to
land in the same place the aggregator already looks.
