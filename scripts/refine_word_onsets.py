#!/usr/bin/env python3
"""
Snap forced-aligned word timings to the audio's own measured onsets.

Why this exists
---------------
WhisperX forced alignment (scripts/caption_align.py) gets word identity and
rough position right, but its wav2vec2 frame grid is 20ms and its boundary
decisions are consistently a little conservative: measured on real footage,
aligned word starts landed 20-90ms AFTER the point where the waveform
actually rises out of the noise floor. Example from listing-01's master:

    "mansions"    aligned start 3.409   measured energy onset 3.330
    "Hi"          aligned start 0.508   measured energy onset 0.500

80ms is small on paper but it is visible on screen: a caption that appears
after the speaker has already started the word reads as "behind", which is
precisely the complaint this is meant to remove. Snapping the caption's
start to the real onset makes the word appear ON the attack instead of
after it.

What it does
------------
For each word, look in a window around the aligned start for the frame
where short-time energy crosses a threshold derived from that word's own
loudest part and the clip's noise floor (so it adapts to quiet consonants
instead of using one global gate). If a crossing is found, move the start
there. Ends are extended the same way (a word's tail decaying below the
gate is still the word). Words are then de-overlapped in order, so the
result is still a monotonic, non-overlapping sequence usable as caption
timing.

Deliberately conservative: it only ever moves a boundary within
--window seconds, so a badly-aligned word cannot be dragged somewhere
unrelated. A word whose score is near zero (alignment had no confidence)
is left exactly where alignment put it, because there is no reliable
attack to snap to.

Usage
-----
    python scripts/refine_word_onsets.py <audio.wav> <words.json> <out.json>
        [--window 0.15] [--min-score 0.05]

Input/output are both caption_align.py's shape:
[{"word","start","end","score"}, ...]
"""
import sys
import json
import wave
import array
import argparse

import numpy as np


def load_mono(path):
    w = wave.open(path, "rb")
    sr = w.getframerate()
    ch = w.getnchannels()
    a = array.array("h")
    a.frombytes(w.readframes(w.getnframes()))
    x = np.array(a, dtype=np.float32) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1)
    return x, sr


def envelope(x, sr, hop_s=0.005, win_s=0.020):
    hop = max(1, int(hop_s * sr))
    win = max(1, int(win_s * sr))
    n = 1 + max(0, (len(x) - win) // hop)
    env = np.empty(n, dtype=np.float32)
    for i in range(n):
        s = x[i * hop: i * hop + win]
        env[i] = np.sqrt(float((s * s).mean())) if len(s) else 0.0
    return 20.0 * np.log10(np.maximum(env, 1e-9)), hop_s


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("words")
    ap.add_argument("out")
    ap.add_argument("--window", type=float, default=0.15,
                    help="max seconds a boundary may move (default 0.15)")
    ap.add_argument("--min-score", type=float, default=0.05,
                    help="leave words below this alignment score untouched")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()

    x, sr = load_mono(a.audio)
    env, hop_s = envelope(x, sr)
    words = json.load(open(a.words))

    noise = float(np.percentile(env, 5))

    def idx(t):
        return int(round(t / hop_s))

    def at(i):
        return env[min(max(i, 0), len(env) - 1)]

    moved = 0
    out = []
    for w in words:
        s0, e0 = float(w["start"]), float(w["end"])
        s, e = s0, e0
        if float(w.get("score", 0.0)) >= a.min_score and e0 > s0:
            core = env[idx(s0):max(idx(e0), idx(s0) + 1)]
            peak = float(core.max()) if len(core) else noise
            # gate sits a third of the way up from the floor to this word's peak
            gate = noise + 0.34 * (peak - noise)
            # walk back from the aligned start while energy is still above gate
            i = idx(s0)
            lim = idx(max(0.0, s0 - a.window))
            j = i
            while j > lim and at(j - 1) >= gate:
                j -= 1
            if j < i:
                s = j * hop_s
            # walk forward from the aligned end while still above gate
            i = idx(e0)
            lim = idx(e0 + a.window)
            j = i
            while j < lim and at(j) >= gate:
                j += 1
            if j > i:
                e = j * hop_s
            if abs(s - s0) > 1e-9 or abs(e - e0) > 1e-9:
                moved += 1
        out.append({**w, "start": round(s, 3), "end": round(e, 3),
                    "start_aligned": round(s0, 3), "end_aligned": round(e0, 3)})

    # keep the sequence monotonic and non-overlapping
    for i in range(len(out)):
        if i and out[i]["start"] < out[i - 1]["end"]:
            mid = (out[i - 1]["end_aligned"] + out[i]["start_aligned"]) / 2.0
            cut = min(max(mid, out[i - 1]["start"] + 0.02), out[i]["end"] - 0.02)
            out[i - 1]["end"] = round(cut, 3)
            out[i]["start"] = round(cut, 3)
        if out[i]["end"] <= out[i]["start"]:
            out[i]["end"] = round(out[i]["start"] + 0.04, 3)

    json.dump(out, open(a.out, "w"), indent=1)
    if not a.quiet:
        print(f"noise floor {noise:.1f} dB; adjusted {moved}/{len(out)} words")
        for w in out:
            d = w["start"] - w["start_aligned"]
            flag = "  <-- %+.0f ms" % (d * 1000) if abs(d) > 0.015 else ""
            print("%7.3f-%7.3f  %-16s score=%.3f%s"
                  % (w["start"], w["end"], repr(w["word"]), w.get("score", 0), flag))


if __name__ == "__main__":
    main()
