---
name: speech-captions
description: Transcribes spoken audio with OpenAI Whisper to produce a transcript and word-level timestamps, then converts it to Remotion's Caption[] format for display. Use whenever captions/subtitles are requested, or any later stage (motion-design timing, audio-design) needs to know what was said and when.
---

This skill produces both a human-readable transcript and machine-usable
word-level timing, from the Python `whisper` CLI/package (not
`@remotion/whisper-webgpu` — that path requires a compatible GPU with WebGPU
support that isn't guaranteed to be present; `openai-whisper` runs on CPU or CUDA
and is this pipeline's standard transcription tool).

## 1. Setup check

```bash
python -c "import whisper" 2>&1
```

Install if missing: `pip install -U openai-whisper` (also needs `ffmpeg` on PATH,
which this pipeline already requires).

## 2. Pick a model and language

- Default model: `turbo` — fast, strong general quality. Use `small`/`medium` for
  non-English when accuracy at modest speed matters, `large` only if the brief
  demands maximum accuracy and you have the time/GPU budget for it.
- **Important**: `turbo` is not trained for translation and is weakest on
  non-English; if `manifest.json`'s `brief.voice_language` is set to anything but
  English/null, use a multilingual model (`small`, `medium`, or `large`) and pass
  `--language` explicitly rather than relying on auto-detect, which `turbo` doesn't
  support well.

## 3. Transcribe with word-level timestamps

For every audio/video input that has speech (per `video-analysis`'s report):

```bash
whisper "projects/<project-id>/inputs/<file>" \
  --model turbo \
  --word_timestamps True \
  --output_format json \
  --output_dir "projects/<project-id>/captions/raw/"
```

Add `--language <Language>` when not relying on English auto-detect. Keep
timestamps relative to each source file's own start (don't offset them for where
the clip lands in the edit — `motion-design` applies composition offsets later).

## 4. Convert to Remotion's `Caption[]` format

Whisper's JSON gives `segments[].words[]` with `word`, `start`, `end`,
`probability` (seconds, floats). Convert each word to the shape the vendored
`remotion-captions` skill's `Caption` type expects (load that skill's `SKILL.md`
for the authoritative type if it's changed since this was written):

```python
import json

def whisper_to_captions(whisper_json_path):
    data = json.load(open(whisper_json_path))
    captions = []
    for seg in data["segments"]:
        for w in seg.get("words", []):
            captions.append({
                "text": w["word"],
                "startMs": round(w["start"] * 1000),
                "endMs": round(w["end"] * 1000),
                "timestampMs": round(w["start"] * 1000),
                "confidence": w.get("probability"),
            })
    return captions
```

Write the result to `projects/<project-id>/captions/captions.json` (flat
`Caption[]` array, one entry per word). Also keep Whisper's raw segment-level
`data["text"]`/`segments` under `projects/<project-id>/captions/raw/` — `audio-design`
and `video-production-master` may want the plain transcript text, not just timed
words.

## 5. Low-confidence review

Flag any word with `probability < 0.5` (or Whisper's own filtered-out words —
check `transcribe.py`'s own threshold of discarding words below 0.15 probability,
which it already drops) in a `low_confidence` list alongside the captions file. If
a caption-critical scene (closeup of someone speaking to camera, or brief
explicitly wants burned-in subtitles) has many low-confidence words, say so — the
audio may be noisy and a human may want to proofread before `motion-design` burns
captions into the final video.

## 6. Hand off to motion-design

Don't render captions yourself here — write `captions.json` and update the
manifest; `motion-design` loads the vendored `remotion-captions` skill
(`display-captions.md`) to actually place/animate/style the caption text in the
composition.

```json
"speech-captions": {
  "status": "done",
  "output": "projects/<project-id>/captions/captions.json",
  "transcript": "projects/<project-id>/captions/raw/<file>.json",
  "low_confidence_word_count": 3
}
```

If the brief has no speech or explicitly doesn't want captions and nothing
downstream needs the transcript, set `status: "done"` with `output: null` rather
than running Whisper for nothing.
