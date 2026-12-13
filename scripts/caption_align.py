#!/usr/bin/env python3
"""
Forced-alignment word timing for captions, via WhisperX.

Problem this solves
--------------------
Whisper's own ASR timestamps are only as good as its transcription. When a
human corrects a misheard word (e.g. ASR heard "corners", a human corrected
it to "cornices" by ear), the ORIGINAL ASR timing for that span is still
whatever Whisper guessed while hearing the wrong word — there's no reason to
trust it still lines up.

And even where the words were already right, plain ASR timestamps drift on
real dialogue by several hundred ms to over a second. Measured on the
shipped listing-02 captions against this script's forced alignment of the
same audio:
  - "devyora" was captioned 7.32-8.12s; forced alignment places the word at
    7.74-8.06s -- the caption was appearing 0.42s before he says it.
  - "we manufacture" was captioned off (switching to the next caption) at
    8.72s; forced alignment places "manufacture" as still being spoken until
    9.05s -- the caption changed while the word was still mid-utterance.
  - Separately (not a timing bug, a transcription bug): "in-house" was
    silently dropped from the caption text entirely during an earlier edit
    of the lead-in phrase ("in-house at our" -> "at our"). Forced alignment
    against the human-verified script would have caught this immediately,
    because the word is in the script but has nowhere to go in the captions.

Forced alignment fixes the timing problem at its root: give it the
HUMAN-VERIFIED transcript text (which is definitely correct -- that's the
point of correcting it) plus only rough segment-level timing, and a
dedicated wav2vec2 alignment model finds exactly where in the audio each
word is actually spoken. This is categorically different from re-running
ASR and hoping it transcribes correctly this time.

Usage
-----
    python scripts/caption_align.py <audio> <segments.json> <out.json>

<segments.json> is a list of {"start": float, "end": float, "text": str}
(seconds; rough is fine -- text must be correct, this is the human-verified
script, not raw ASR output). <out.json> gets one entry per word:
{"word": str, "start": float, "end": float, "score": float}.

This is a standalone tool other steps call into, not a skill on its own.
Step 1 (Analysis) or Step 3 (Kinetic Text) of the video-editor skill, or
speech-captions in the full pipeline, should run this once real dialogue
timing is needed, then group the resulting words into whatever tiers the
style calls for -- grouping/styling is a creative decision, this script's
only job is giving that decision trustworthy ground-truth timing to work
from.

A word WhisperX couldn't confidently place comes back with score close to 0
(e.g. a swallowed "FRP" scored 0.001 on real footage) -- still comes with a
best-guess start/end (interpolated from its neighbors), just don't treat a
near-zero score as precise.
"""
import sys
import json

import whisperx


def align(audio_path, segments, device="cpu", language_code="en"):
    audio = whisperx.load_audio(audio_path)
    model_a, metadata = whisperx.load_align_model(language_code=language_code, device=device)
    result = whisperx.align(segments, model_a, metadata, audio, device, return_char_alignments=False)
    words = []
    for seg in result["segments"]:
        for w in seg.get("words", []):
            if "start" not in w or "end" not in w:
                continue
            words.append({
                "word": w["word"],
                "start": round(w["start"], 3),
                "end": round(w["end"], 3),
                "score": w.get("score"),
            })
    return words


def main():
    if len(sys.argv) != 4:
        print(__doc__)
        sys.exit(1)
    audio_path, segments_path, out_path = sys.argv[1:4]
    segments = json.load(open(segments_path))
    words = align(audio_path, segments)
    json.dump(words, open(out_path, "w"), indent=1)
    print(f"wrote {len(words)} words to {out_path}")
    for w in words:
        print(f"  {w['start']:>7.3f}-{w['end']:>7.3f}  {w['word']!r:20s} score={w['score']}")


if __name__ == "__main__":
    main()
