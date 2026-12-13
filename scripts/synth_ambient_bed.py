#!/usr/bin/env python3
"""Synthesize a warm, license-free ambient pad for use as a background bed.

Why this exists instead of a stock track: this environment has no network
path to a stock-music library, and this repo's sound-library started empty.
Rather than drop in a file of unclear licensing, this generates the bed from
scratch with plain additive synthesis -- clean, reproducible, and unambiguous
to use commercially (the user generated it). If/when a licensed track is
added to assets/sound-library/music/, prefer that over this.

Mood: slow-moving warm pad, cinematic/premium (matches Barsol Media's
"warm accent color... feeling premium rather than flat" brief) -- NOT a beat
or melody, just a sustained harmonic bed that sits under dialogue.

Method: each chord is a stack of sine partials (root + harmonics, amplitude
falling off per harmonic like a soft electric-piano/pad timbre), each voice
given its own slow attack/release so chord changes are never audible as a
click, and successive chords crossfaded. Reverb and gentle stereo width are
added afterward with ffmpeg (scripts calling this should pipe the output
through `aecho` + a short Haas-delay stereo trick, or just use the .wav as
mixed here, which already includes a light internal reverb tail).

Usage:
    python3 scripts/synth_ambient_bed.py --duration 20.566667 \\
        --out assets/sound-library/music/warm-pad-01.wav
"""
import argparse
import wave

import numpy as np

# A slow i-bVII-IV-ish progression in A, voiced with added 9ths for warmth --
# cinematic/ambient rather than a recognizable pop progression.
# Each chord: list of frequencies (Hz).
A3, CS4, E4, FS4, D4, B3, G3 = 220.00, 277.18, 329.63, 369.99, 293.66, 246.94, 196.00
CHORDS = [
    [A3, CS4, E4, FS4 / 2],      # A add9 (low)
    [D4 / 2 * 2, FS4, A3 * 2, E4],  # D-ish, warmer
    [G3, B3, D4, FS4],           # G add9
    [A3, CS4, E4, B3],           # back to A, add2
]


def synth_chord(freqs, n, sr, harmonics=4):
    t = np.arange(n) / sr
    out = np.zeros(n)
    for f in freqs:
        for h in range(1, harmonics + 1):
            amp = 1.0 / (h ** 1.6)
            # Tiny detune per harmonic so it doesn't sound like a pure organ.
            detune = 1.0 + (0.0015 * (h % 3 - 1))
            out += amp * np.sin(2 * np.pi * f * h * detune * t)
    return out


def envelope(n, sr, attack=1.4, release=1.8):
    t = np.arange(n) / sr
    dur = n / sr
    env = np.ones(n)
    a = min(attack, dur / 2)
    r = min(release, dur / 2)
    an = int(a * sr)
    rn = int(r * sr)
    if an > 0:
        env[:an] = 0.5 - 0.5 * np.cos(np.pi * np.arange(an) / an)  # raised cosine
    if rn > 0:
        env[-rn:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(rn) / rn)
    return env


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--duration", type=float, required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--sr", type=int, default=48000)
    p.add_argument("--level", type=float, default=0.12,
                   help="peak amplitude before mixing/limiting downstream")
    a = p.parse_args()

    sr = a.sr
    n_chords = len(CHORDS)
    seg_dur = a.duration / n_chords
    seg_n = int(round(seg_dur * sr))
    total_n = int(round(a.duration * sr))

    bed = np.zeros(total_n)
    # Overlap successive chords by one envelope's release+attack so the
    # crossfade is a real blend, not two gated blocks back to back.
    overlap = int(0.9 * sr)
    for i, chord in enumerate(CHORDS):
        length = seg_n + (overlap if i < n_chords - 1 else 0)
        voice = synth_chord(chord, length, sr) * envelope(length, sr)
        start = i * seg_n
        end = min(total_n, start + length)
        bed[start:end] += voice[: end - start]

    # Light internal "room" via a few short decaying echoes (cheap reverb).
    wet = np.zeros_like(bed)
    for delay_ms, gain in [(37, 0.35), (71, 0.22), (131, 0.13)]:
        d = int(delay_ms / 1000 * sr)
        wet[d:] += bed[: total_n - d] * gain
    bed = bed + wet

    peak = np.abs(bed).max()
    if peak > 0:
        bed = bed / peak * a.level

    # Simple stereo width: tiny delay + gentle differing filter per channel,
    # not just mono duplicated.
    left = bed
    right = np.concatenate([[0.0] * int(0.012 * sr), bed])[:total_n]
    stereo = np.stack([left, right], axis=1)
    pcm = np.clip(stereo * 32767, -32768, 32767).astype(np.int16)
    with wave.open(a.out, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print(f"wrote {a.out}: {total_n/sr:.3f}s @ {sr}Hz, peak {np.abs(stereo).max():.3f}")


if __name__ == "__main__":
    main()
