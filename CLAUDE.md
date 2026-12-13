# Video Editing Pipeline

This repository is an agentic, AI-assisted video production system. A master skill
(`video-production-master`) receives raw footage and a creative brief, then
orchestrates eight specialist skills — each wrapping one external tool — to turn
raw clips into a graded, captioned, scored, final render. A quality-control pass
gates the output before it is considered done.

Two companion documents govern how this system operates and are required
reading before significant pipeline work, not just this file:

- **`MASTER_SYSTEM_PROMPT.md`** — the operating charter: the role and quality
  bar for each wrapped tool (FFmpeg, ComfyUI, OpenCV, Whisper, RVM, SAM 2),
  and the 6-phase execution process (input analysis → tool selection →
  execution → compositing → QC → export) every editing task follows.
- **`SKILLS.md`** — the orchestration contract: how skills are discovered,
  registered, routed to, coordinated through the manifest, validated and
  recovered from failure. Includes the master skill registry (what each
  skill wraps, its inputs/outputs, and known gaps).

Two more documents matter whenever the work touches installed tools or QC,
specifically:

- **`TOOLING.md`** — what's actually installed and verified working in this
  container right now, vs. what `CLAUDE.md`/`SKILLS.md` merely say a skill
  *needs*. Read before assuming a dependency works; it also records real
  install mistakes made and fixed, so they aren't repeated.
- **`QC.md`** — which QC check lives where across this repo's two pipelines
  (`video-production-master`'s manifest-driven jobs and `video-editor`'s
  file-path-driven ones), which checks are genuinely shared vs.
  pipeline-specific for a real reason, and the one honest gap between them.

## Pipeline

```
raw video/images/audio
        │
        ▼
 video-analysis            (scenes, resolution, motion, duration)
        │
        ▼
 subject-segmentation       (SAM 2.1 — person/object masks + tracking)
        │
        ▼
 video-matting              (RobustVideoMatting — alpha matte, hair/edge refine)
        │
        ▼
 speech-captions            (Whisper — transcript, word timestamps, captions)
        │
        ▼
 background-generation      (ComfyUI — cinematic / anime / paper-cut / blueprint bg)
        │
        ▼
 motion-design              (Remotion — composition, animated typography, transitions)
        │
        ▼
 audio-design               (voice/music/SFX placement from assets/sound-library)
        │
        ▼
 render-export              (Remotion render → FFmpeg encode/mux)
        │
        ▼
 quality-control            (scripts/*.py → qc-reports/*.json → approve/reject)
```

`video-production-master` (`.claude/skills/video-production-master/SKILL.md`) is the
only skill a user should normally invoke directly; it reads the brief, decides which
stages a given job needs, and delegates to the others in order, stopping and asking
the user when a creative decision (style, pacing, music) isn't specified in the brief.

## Directory layout

```
video-production/
├── CLAUDE.md
├── .claude/
│   ├── skills/<skill-name>/SKILL.md   — one skill per pipeline stage
│   └── agents/<agent-name>.md         — review subagents used by quality-control
├── scripts/                           — QC scripts, callable standalone or by skills
├── assets/
│   ├── backgrounds/                   — ComfyUI-generated or stock backgrounds, cached by prompt hash
│   ├── sound-library/                 — music/SFX beds for audio-design
│   ├── fonts/                         — typography for motion-design captions/titles
│   └── templates/                     — reusable Remotion composition presets
├── projects/<project-id>/             — one folder per job: inputs, intermediates, manifest.json
├── renders/                           — final exported videos
└── qc-reports/                        — one JSON report per render, from quality-control
```

### Project manifest

Every job gets `projects/<project-id>/manifest.json`, the single source of truth
that every skill reads from and writes back to. Its shape is defined in
`video-production-master`'s SKILL.md. Skills never pass large state through chat —
they read/write the manifest and files under `projects/<project-id>/`.

## External tools this pipeline wraps

These are installed dependencies, not vendored into this repository (their upstream
source trees are large and versioned independently). See `TOOLING.md` for the
current verified-installed state of this container (what's actually present,
how it was tested, and where model weights live) — the table below is the
general install reference, not a status report:

| Tool | Used by | Install |
|---|---|---|
| FFmpeg / ffprobe | render-export, every QC script | `apt-get install ffmpeg` or https://ffmpeg.org |
| SAM 2.1 (segment-anything-2) | subject-segmentation | `pip install git+https://github.com/facebookresearch/sam2.git` + checkpoint |
| RobustVideoMatting | video-matting | `pip install -r requirements_inference.txt` from https://github.com/PeterL1n/RobustVideoMatting, `inference.py` CLI |
| openai-whisper / faster-whisper | speech-captions | `pip install -U openai-whisper` or `pip install faster-whisper` |
| WhisperX (forced alignment) | speech-captions, video-editor | `pip install whisperx` — `scripts/caption_align.py` wraps it; this, not raw ASR timestamps, is the source of truth for caption word timing (see `styles/captions-modern.md`) |
| DeepFilterNet3 | audio-design, video-editor | `bash scripts/setup_denoise.sh` — isolated in `.venv-dfn/` (see `TOOLING.md` for why); one stage inside `scripts/audio_master.py`'s consolidated presets, not something to hand-assemble per job — see `styles/audio-processing.md` |
| ComfyUI | background-generation | run as a local server (`python main.py --cpu` if no GPU), driven via its `/prompt` HTTP + websocket API |
| Remotion (`@remotion/*`) | motion-design, render-export, speech-captions' caption display | Node project under `projects/<project-id>/remotion/` — copy `assets/templates/remotion/base/` rather than scaffolding from scratch, see `remotion-*` skills this repo references |

If a tool isn't installed or reachable, the responsible skill says so explicitly
and stops rather than faking output.

## Conventions

- Every skill is idempotent per stage: re-running a stage overwrites only that
  stage's files under `projects/<project-id>/`, never a later stage's output.
- All intermediate and final media are referenced by path in the manifest, never
  embedded or re-described in chat.
- QC is not optional: `render-export` always hands off to `quality-control` before a
  render is reported as done. A render that fails QC is marked `rejected` in the
  manifest with the specific failing checks, not silently fixed.
- Scripts in `scripts/` are plain Python, runnable standalone (`python scripts/foo.py --help`)
  for debugging, and also invoked by the `quality-control` skill and its agents.
- **The `subject-segmentation` → `video-matting` → `background-generation` →
  `motion-design` composited-background chain has now been run end-to-end for
  one real deliverable** (`edited/devyora-grc/`, a full background replacement
  on real seated-interview footage). Read `edited/devyora-grc/pipeline.md`
  before running it again — it records what the chain's SKILL.md files do not:
  which RVM weights and downsample ratio were chosen and on what measurement,
  why SAM 2.1's video propagation was abandoned for a keyframe union on CPU,
  why RVM's `fgr` output is mandatory rather than optional, why the subject
  must be drawn last, and why every stream is read in lockstep instead of
  matched by timestamp. One real job is a start, not a proof — treat the next
  composited job the same way: run it, watch it closely, and expect to find
  problems the first job's footage never exercised (a moving camera, more than
  one person, a subject who leaves frame).
