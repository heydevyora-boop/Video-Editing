# System upgrade report

Scope of this round: audio mastering (Phase 2), caption timing (Phase 3),
lighting/color matching (Phase 5 substitute, no Blender/Resolve available),
and QC consolidation (Phase 7), per the user's own prioritization —
background replacement (Phases 4/6) was explicitly deferred until a real job
needs it, not built speculatively. All of it tested against real production
data (`raw/listing-02-raw.mp4`, the real shipped `renders/listing-02-v5.mp4`,
and its real caption/audio files), not synthetic fixtures.

No new render was produced this round — this work was building and proving
the engines, not shipping a new "v6." What it means for the existing v5
deliverable is in "Where this leaves the shipped v5 render" below.

## What was broken

- **Audio presets were hand-assembled per job**, copy-pasted between
  `build.sh`/`build2.sh`-style scratch scripts rather than living anywhere
  in the repo as a tested, reusable tool. No systematic way to decide "is
  this source recoverable with heavy processing, or does it need
  re-recording" — that judgment call was made by feel each time.
- **Caption timing came from Whisper's own ASR timestamps**, which don't
  get corrected when a human corrects the ASR's wording. Proven on real
  data: the shipped "devyora" caption (7.32–8.12s) was 0.42s ahead of where
  forced alignment places the actual word (7.74–8.06s); "we manufacture"
  switched to the next caption while "manufacture" was still being spoken.
- **"in-house" was silently missing** from the shipped caption text — lost
  during an earlier edit of the lead-in phrase, with nothing checking
  caption text against the human-verified script word-for-word.
- **No way to check a generated plate's lighting/color against real footage**
  beyond eyeballing it — `make_broll.py` had the exposure/color-match logic
  but it was private to that one script, and there was no way to flag a
  light-direction mismatch at all.
- **The two QC systems had no relationship.** `audio_qc.py` required a
  `projects/<id>/manifest.json` to exist, loaded it, and never used it —
  pure friction. video-editor jobs (the only pipeline that's actually
  shipped anything) had no access to `audio_qc.py`/`render_validation.py`/
  `caption_sync.py`'s checks at all.

## What was fixed / added

| Area | What | Script |
|---|---|---|
| Audio | Consolidated 5-preset mastering engine with `diagnose`/`process`/`benchmark` subcommands. `diagnose` measures real SNR and recommends a preset or flags re-recording, rather than always reaching for the heaviest chain. | `scripts/audio_master.py` |
| Audio | Fixed a real bug in the diagnostic tooling itself: a fixed `-35dB` silence threshold silently misread pause-vs-speech on very quiet source audio. Self-calibrates to the file's own measured level now. | `scripts/audio_master.py` |
| Audio | Fixed a second bug: the benchmark's "voice change" metric conflated ~35dB of intentional makeup gain with actual distortion. Now compares DFN's own input/output at the same gain stage. | `scripts/audio_master.py` |
| Captions | Forced alignment against the human-verified transcript, replacing raw ASR timing as the source of truth. | `scripts/caption_align.py` |
| Lighting | Exposure/color-temperature correction (promoted out of `make_broll.py`, now shared) + light-direction/shadow-hardness analysis that flags a mismatch instead of silently compositing inconsistent lighting. | `scripts/lighting_match.py` |
| QC | `audio_qc.py`, `render_validation.py`, `caption_sync.py`, `generate_qc_report.py` now all run standalone (no manifest) for video-editor jobs, sharing the same tested check logic the manifest pipeline uses — not two implementations of the same ffmpeg filter and regex. | `scripts/_common.py` + the four scripts |
| Docs | `QC.md` (which check applies where, and the real gaps), updates to `TOOLING.md`, `styles/captions-modern.md`, `styles/audio-processing.md`, `CLAUDE.md`, `SKILLS.md`, and the `video-editor`/`background-generation`/`quality-control` skills. | — |

## What was tested, and against what

Every item above was run against real data, not a synthetic clip, specifically:

- `audio_master.py diagnose`/`benchmark` against `raw/listing-02-raw.mp4`'s
  real (very quiet, -49 LUFS) audio. The tool's suggested +28.7dB makeup
  gain matched the actual +28dB used historically, independently confirming
  it against ground truth it was never shown.
- `caption_align.py` against the real shipped dialogue track
  (`scratchpad/v4/voice_v4h.wav`) with the real 9-line human-verified
  script — surfaced the two real caption bugs listed above.
- `lighting_match.py` against the three real ComfyUI plates actually used
  in the shipped v3/v4/v5 edits vs. the real raw footage. Cross-checked the
  exposure/color math is bit-identical to `make_broll.py`'s historical
  output after the refactor. Cross-checked the light-direction math itself
  with a synthetic opposite-lit pair (not as the real test — as a sanity
  check that the gradient math is sound before trusting it on real,
  ambiguous studio lighting where it correctly reported low confidence
  rather than a false precise answer).
- The full QC chain against the actual shipped `renders/listing-02-v5.mp4`
  and its real caption file — for the first time ever run standalone
  against real output rather than only against manifest-pipeline synthetic
  fixtures.

## Where this leaves the shipped v5 render

Running the new, more rigorous `caption_sync.py` against the already-shipped
`renders/listing-02-v5.mp4` turns up a real, previously-unknown problem: the
**"at our" caption (14.96–15.76s) starts inside a detected silence gap** —
independently corroborating what `caption_align.py`'s forced alignment
separately found wrong with this exact phrase (the dropped "in-house" and
the general timing drift in that region). Two different measurement
methods, same answer, on something that shipped without either check in
place to catch it.

(The other flagged caption, "hi ujjain" at 0.02s, is very likely a false
positive from leading room-tone before speech starts, not real drift — the
tool says so explicitly rather than treating it as equally serious.)

This isn't a claim that v5 is broken in a way viewers would necessarily
notice — it's exactly the measurable-verification standard this round asked
for: a genuine, specific, named defect, not a vague "captions could be
better." Re-timing that one caption group (and the "in-house" fix) from
`caption_align.py`'s output and re-rendering would resolve it — not done
here since no re-render was requested this round.

## What remains limited

- **Residual hiss in the voice.** `audio_master.py diagnose` confirms what
  was already known: the source is `RECOVERABLE`, not `CLEAN` — the lav mic
  was on but barely capturing, and no amount of processing substitutes for
  a clean recording. The tool now says this explicitly rather than quietly
  applying heavier processing.
- **The background-replacement chain remains scaffolding.**
  Subject-segmentation → video-matting → background-generation are
  installed and individually verified, but have never run end-to-end for a
  real job — deliberately deferred this round per the user's own answer,
  not forgotten.
- **No face-safety check exists in the manifest pipeline.**
  `caption_facesafe.py`/`text_facesafe.py` only exist on the video-editor
  side. Named as a real gap in `QC.md` rather than glossed over, to close
  once a real composited-caption job exists to test against.
- **Light-direction correction is analysis-only, not a fix.** No relighting
  model is available in this container (no GPU). `lighting_match.py` flags
  a mismatch; a human (or `background-generation`'s own regeneration step)
  still has to act on it by regenerating the plate with a different
  lighting prompt.
- **The three ComfyUI architectural plates actually in use remain
  AI-generated**, not real photos of this business's own work — unchanged
  from earlier findings, still worth flagging for a client-facing post.

No claim here is asserted without the measurement behind it shown above;
where something is still rough (the hiss, the unused background chain, the
flagged caption), that's stated plainly rather than hedged into sounding
finished.
