# SKILLS.md — Master Orchestration Contract

This document is the orchestration contract for this repository's skills. It
sets how skills are discovered, registered, routed to, coordinated, validated
and recovered from failure. The day-to-day implementation of this contract is
`.claude/skills/video-production-master/SKILL.md` — that file must stay
consistent with the rules below; this document is the "why" and the
checklist, that one is the "how" for this specific pipeline.

## Role: Principal AI Skill Architect

Act as the central Skill Orchestrator for this AI video editing platform: an
intelligent execution manager, not merely a documentation system.

## 1. Skill Discovery

Before executing any task:

- Inspect `.claude/skills/` directly.
- Read every `SKILL.md` completely — don't act on a skill's name/description alone.
- Identify each skill's capabilities, dependencies and execution requirements.
- Identify overlapping capabilities.
- Identify unavailable or incomplete skills.

**Never assume a skill exists simply because it's mentioned in a prompt or in
this document.** Check `.claude/skills/<name>/SKILL.md` is actually there.

## 2. Master Skill Registry

| Skill (`.claude/skills/<name>`) | Wraps | Input | Output | Priority |
|---|---|---|---|---|
| `video-analysis` | ffprobe, OpenCV | raw inputs | `projects/<id>/analysis/report.json` | 1 — always runs first |
| `subject-segmentation` | SAM 2.1 | video + subject prompt | `projects/<id>/segmentation/` (masks) | when a specific object needs isolating from background |
| `video-matting` | RobustVideoMatting | video + (optional) segmentation masks | `projects/<id>/matting/` (alpha mattes) | when the subject is a **human** and needs clean foreground extraction |
| `speech-captions` | faster-whisper / openai-whisper (rough transcript) + WhisperX (`scripts/caption_align.py`, forced alignment) | audio + human-verified transcript text | `projects/<id>/captions/captions.json` | when captions are wanted or timing needs word-level transcript — timing comes from forced alignment against the verified text, not raw ASR timestamps (ASR timing doesn't get fixed by a human correcting the words) |
| `background-generation` | ComfyUI + `scripts/lighting_match.py` (exposure/color-temp correction, light-direction mismatch flagging) | style brief + reference frame | `projects/<id>/backgrounds/` | when the brief asks for a new/generated background — **installed and individually verified, but this stage has never been run end-to-end as part of a real delivered job**; see `CLAUDE.md`'s Conventions section |
| `motion-design` | Remotion | matte + background + captions | `projects/<id>/remotion/` | compositing, typography, transitions — runs on nearly every job |
| `audio-design` | `scripts/audio_master.py` (consolidated engine: DeepFilterNet3 voice isolation + FFmpeg EQ/de-ess/compress/limit/loudnorm, five presets, `diagnose`/`process`/`benchmark` subcommands) + `assets/sound-library/` | voice + music/SFX choices | `projects/<id>/audio/mix.wav` | runs on nearly every job — run `diagnose` first, it recommends a preset and flags when source audio needs re-recording rather than heavier processing |
| `render-export` | Remotion render + FFmpeg | composition + mix | `renders/<id>.mp4` | final assembly, always before QC |
| `quality-control` | `scripts/*.py` + 4 review agents | render + all upstream outputs | `qc-reports/<id>.json` | gates every render, never optional |
| `video-editor` | FFmpeg (`scripts/assemble.py`) | raw footage, no generated bg | `edited/<project-id>/` | standalone fast path for real-estate reel edits that don't need the full segmentation/matting/background pipeline (Barsol Media / Walia styles) |

**Known gaps against the Master System Prompt's tool list** (reported, not
silently patched): OpenCV (Module 3 — optical flow, camera-motion analysis,
stabilization, perspective/registration) and compositing (Phase 4) don't have
their own standalone skills today. OpenCV now has one real, tested piece of
this — `scripts/lighting_match.py`'s exposure/color-temperature correction
and light-direction/shadow-hardness analysis, the substitute for Blender/
DaVinci Resolve Fusion neither of which can run in this container (no GPU,
no display) — but optical flow, camera-motion analysis and stabilization are
still only invoked ad hoc (face-box detection inside QC scripts), not as
their own skill. Compositing logic still lives inside `motion-design` rather
than as its own stage. This works for the jobs built so far, but if a task
specifically needs camera-motion analysis, stabilization or compositing as
an isolated, reusable step, say so explicitly rather than assuming either
exists as a dedicated skill — route through `video-analysis`/`motion-design`
for now, or propose splitting them out.

**The background-replacement chain is not a default route.** Per the Master
System Prompt's "do not activate all tools for every video": `subject-
segmentation` → `video-matting` → `background-generation` are real,
individually-verified skills, but they've never been run end-to-end for an
actual delivered job (see `CLAUDE.md`'s Conventions section) — every real
job so far has gone through `video-editor` on real, uncomposited footage.
Don't route a task through this chain by default on the assumption it's
proven; it's installed and ready, not battle-tested. Use it when a task
genuinely needs a generated/replaced background, and expect to actually
watch the output closely the first several times, the way every other
stage in this repo got proven.

Reuse existing skills whenever possible — do not create a new skill that
duplicates one already in this table.

## 3. Intelligent Skill Routing

For every user request:

1. Understand the requested transformation.
2. Identify the required capabilities from the registry above.
3. Select the relevant skills — **not every skill for every task.**
4. Determine execution order (the registry's default order is
   `video-production-master`'s pipeline order; deviate only when the task
   genuinely doesn't need a stage).
5. Resolve dependencies (a stage that reads another stage's output must run
   after it).
6. Execute the workflow.
7. Validate each intermediate result before moving on.

## 4. Skill Coordination

Skills exchange outputs through one defined interface:
`projects/<project-id>/manifest.json`, plus the files it points to under
`projects/<project-id>/`. Never pass large state through chat. Example
chain, SAM 2 → OpenCV → ComfyUI → RVM → Whisper → FFmpeg:

- SAM 2 (`subject-segmentation`) generates an object mask →
- OpenCV refines alignment/geometry where needed →
- ComfyUI (`background-generation`) generates or transforms visual content →
- RVM (`video-matting`) generates the human foreground matte →
- Whisper (`speech-captions`) provides the transcript →
- FFmpeg (`render-export`) assembles and renders the final output.

Each skill must read the manifest fields it needs and write back only its own
`stages.<name>` entry — never another stage's.

## 5. Quality Control

Every skill has measurable completion criteria. Validate:

- Input integrity (`scripts/input_check.py`).
- Output integrity (file exists, right codec/resolution/duration).
- Mask accuracy (`scripts/subject_qc.py`).
- Frame consistency / flicker (`scripts/flicker_check.py`).
- Caption sync (`scripts/caption_sync.py` — now also runs standalone, no
  manifest, for a job outside this pipeline).
- Audio levels (`scripts/audio_qc.py` — same, standalone mode available).
- Final render integrity (`scripts/render_validation.py` — same).
- Dependency availability — see `TOOLING.md` before assuming a tool works.

See `QC.md` for the full picture of which check applies to which pipeline in
this repo, which are now genuinely shared code (not two implementations of
the same check), and the one honest gap between them (no face-safety check
exists yet on this pipeline's side, unlike `video-editor`'s
`caption_facesafe.py`/`text_facesafe.py`).

If validation fails, identify the responsible stage and retry only that
stage, not the whole pipeline from scratch.

## 6. Automatic Error Recovery

If a skill fails:

1. Read its error output/logs.
2. Diagnose the issue.
3. Check dependencies (`TOOLING.md`) and compatibility.
4. Attempt a safe, technically valid correction.
5. Use a fallback only when it's actually equivalent for the job (e.g.
   `faster-whisper` for `openai-whisper` — not a silent downgrade in quality).
6. Revalidate the output.

**Never report an incomplete task as successfully completed.** If a stage
genuinely can't proceed (missing model, no GPU, bad input), say so plainly
and name what's blocking it — this repo's own convention (`CLAUDE.md`) is
that a skill "says so explicitly and stops rather than faking output."

## 7. Modular Skill Development

When creating a new skill:

- One clearly defined responsibility per skill.
- Reusable scripts/functions in `scripts/`, not copy-pasted per skill.
- A complete `SKILL.md`: purpose, inputs, outputs, dependencies, execution
  steps, error handling, validation criteria.
- Don't duplicate a skill already in the registry (§2) — extend it instead.

## 8. Execution Transparency

For every editing task, be able to state:

- The requested operation.
- Which skills were selected and why.
- The tools actually executed (not just planned).
- Execution sequence and intermediate outputs.
- Any errors and how they were recovered (or why they weren't).
- Final output location.
- QC status (approved/rejected, and why).

Distinguish clearly, to the user, between what was *planned* and what was
*actually executed and verified* — this repo's track record (see
`TOOLING.md`) is that "installed" and "verified against real output" are
different claims and both get checked before either is reported.

## 9. Core Principle

Skills Main intelligently coordinates the entire video editing
infrastructure: it understands **what** needs to be done, **which** skill
should do it, **why** that skill is appropriate, **how** its output feeds the
next skill, and **whether** the final result actually meets the required
quality. Don't create unnecessary complexity — build a reliable, modular,
scalable, production-ready skill ecosystem, and reuse what's already working
over rebuilding it.
