#!/usr/bin/env python3
"""Leave only the speaker's voice: silence everything between the words.

Why this exists
---------------
A denoiser decides, per time-frequency bin, how much of what it hears is
speech. Inside a word that is the only thing you can do. Between words there
is a stronger move available that no denoiser will make on its own, because
it has no way to know a gap is a gap: mute it outright.

DeepFilterNet3 already pulls this footage's background down by roughly 35-45
dB. What survives in the gaps is a quiet tonal whine around 1.6-1.8 kHz,
measured at 10-26 dB of spectral prominence -- faint, but tonal, and a tone
is exactly the kind of residue an ear picks out of a quiet passage. Gating
the gaps to true silence removes it completely rather than further.

The risk is cutting the voice, so this errs the other way:

* It gates from a word-timing file, not from an energy threshold. A threshold
  cannot tell a soft word-initial consonant from room tone; word boundaries
  can, because forced alignment already decided where speech is.
* Every window is padded (`--pre` / `--post`) and neighbouring windows closer
  than `--bridge` are merged, so it never gates inside a sentence or clips a
  breath between two words of one phrase.
* Fades are raised-cosine, not steps, so nothing clicks.
* A loudness guard (`--guard-db`) refuses to gate anything that is actually
  loud, whatever the word list says. This is not belt-and-braces: on this
  footage the aligner ended a phrase 0.4s early and left real, full-level
  speech outside every word window. Gating purely from the word list would
  have deleted it, and the gate would have reported success.
* `--floor` can leave a chosen number of dB of the original in the gaps
  instead of absolute silence. Total digital silence is correct when the ask
  is "only his voice", but on some material a little room tone sounds more
  natural than a vacuum, and that is a mix decision, not a safety one.

It reports what it did to the speech it kept. If the speech-band energy
inside the kept windows moved at all, that is a bug, not a trade-off, and the
report will show it.

Usage:
    python scripts/voice_isolate.py --audio voice.wav --words words.json \
        --out voice_isolated.wav [--pre 0.08] [--post 0.12] [--bridge 0.35] \
        [--fade 0.030] [--floor -inf] [--report qc-reports/<id>/voice_isolate.json]

`--words` accepts either a bare list or {"words": [...]} of
{word, start, end} in seconds, which is what scripts/caption_align.py and
scripts/refine_word_onsets.py write.
"""
import argparse
import array
import json
import math
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

SPEECH_BAND = (300, 3400)


def read_wav(path):
    with wave.open(str(path), "rb") as w:
        sr, ch = w.getframerate(), w.getnchannels()
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
    x = np.array(a, dtype=np.float64) / 32768.0
    if ch > 1:
        x = x.reshape(-1, ch)
    else:
        x = x.reshape(-1, 1)
    return x, sr


def write_wav(path, x, sr):
    y = np.clip(x, -1.0, 1.0)
    a = array.array("h", (y * 32767.0).round().astype(np.int16).reshape(-1).tolist())
    with wave.open(str(path), "wb") as w:
        w.setnchannels(x.shape[1])
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(a.tobytes())


def load_words(path):
    raw = json.loads(Path(path).read_text())
    words = raw if isinstance(raw, list) else raw.get("words", raw)
    out = []
    for w in words:
        s = w.get("start", w.get("s"))
        e = w.get("end", w.get("e"))
        if s is None or e is None:
            continue
        out.append((float(s), float(e)))
    return sorted(out)


def build_windows(words, pre, post, bridge, duration):
    """Padded, merged speech windows, in seconds."""
    spans = [(max(0.0, s - pre), min(duration, e + post)) for s, e in words]
    merged = []
    for s, e in spans:
        if merged and s - merged[-1][1] <= bridge:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def envelope(windows, n, sr, fade, floor_gain):
    """Gate envelope with raised-cosine edges; floor_gain outside the windows."""
    env = np.full(n, floor_gain, dtype=np.float64)
    f = max(1, int(round(fade * sr)))
    ramp = 0.5 - 0.5 * np.cos(np.linspace(0.0, math.pi, f))
    up = floor_gain + (1.0 - floor_gain) * ramp
    down = up[::-1]
    for s, e in windows:
        a, b = int(round(s * sr)), int(round(e * sr))
        a, b = max(0, a), min(n, b)
        if b <= a:
            continue
        env[a:b] = 1.0
        ia, ib = max(0, a - f), a
        if ib > ia:
            env[ia:ib] = np.maximum(env[ia:ib], up[-(ib - ia):])
        ja, jb = b, min(n, b + f)
        if jb > ja:
            env[ja:jb] = np.maximum(env[ja:jb], down[: jb - ja])
    return env


def loud_windows(mono, sr, windows, guard_db, pad, hop=0.010, win=0.030):
    """Spans outside `windows` that are too loud to be background.

    The reference level is the median of the frames the word list already
    claims are speech, so the guard adapts to the recording instead of to a
    fixed number. Anything within `guard_db` of that, and not already kept, is
    speech the word list missed -- the aligner's problem, not the audio's.
    """
    n = len(mono)
    h, w = max(1, int(hop * sr)), max(1, int(win * sr))
    starts = np.arange(0, max(1, n - w), h)
    lev = np.array([rms_db(mono[i:i + w]) for i in starts])
    t = starts / sr

    inside = np.zeros(len(starts), dtype=bool)
    for s0, e0 in windows:
        inside |= (t >= s0) & (t < e0)
    if not inside.any():
        return []
    ref = float(np.median(lev[inside][lev[inside] > -120]))
    loud = (lev > ref - guard_db) & (~inside)
    if not loud.any():
        return []

    out, run = [], None
    for i, v in enumerate(loud):
        if v and run is None:
            run = i
        elif not v and run is not None:
            out.append((max(0.0, t[run] - pad), min(n / sr, t[i] + pad)))
            run = None
    if run is not None:
        out.append((max(0.0, t[run] - pad), n / sr))
    return out


def band_db(x, sr, lo, hi):
    if len(x) < 64:
        return -120.0
    X = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    f = np.fft.rfftfreq(len(x), 1.0 / sr)
    m = (f >= lo) & (f < hi)
    if not m.any():
        return -120.0
    return 20.0 * math.log10(max(float(np.sqrt((X[m] ** 2).mean())), 1e-9))


def rms_db(x):
    if len(x) == 0:
        return -120.0
    return 20.0 * math.log10(max(float(np.sqrt((x ** 2).mean())), 1e-9))


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--audio", required=True)
    p.add_argument("--words", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--pre", type=float, default=0.08,
                   help="seconds of lead-in kept before each word")
    p.add_argument("--post", type=float, default=0.12,
                   help="seconds kept after each word, for the tail of the sound")
    p.add_argument("--bridge", type=float, default=0.35,
                   help="gaps shorter than this are not gated at all")
    p.add_argument("--fade", type=float, default=0.030)
    p.add_argument("--guard-db", type=float, default=25.0,
                   help="never gate audio within this many dB of the speech "
                        "level, however the word list reads; 0 disables")
    p.add_argument("--floor", type=float, default=None,
                   help="dB of the original left in the gaps; omit for silence")
    p.add_argument("--report")
    a = p.parse_args()

    src = Path(a.audio)
    tmp = None
    if src.suffix.lower() != ".wav":
        tmp = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-ac", "1",
                        "-ar", "48000", "-c:a", "pcm_s16le", tmp.name], check=True)
        src = Path(tmp.name)

    x, sr = read_wav(src)
    n = x.shape[0]
    duration = n / sr
    words = load_words(a.words)
    if not words:
        raise SystemExit("no usable word timings in " + a.words)

    windows = build_windows(words, a.pre, a.post, a.bridge, duration)

    mono_src = x.mean(axis=1)
    guarded = []
    if a.guard_db and a.guard_db > 0:
        guarded = loud_windows(mono_src, sr, windows, a.guard_db,
                               pad=max(a.pre, a.post))
        if guarded:
            windows = build_windows(
                [(s0, e0) for s0, e0 in sorted(windows + guarded)],
                0.0, 0.0, a.bridge, duration)

    floor_gain = 0.0 if a.floor is None else 10.0 ** (a.floor / 20.0)
    env = envelope(windows, n, sr, a.fade, floor_gain)
    y = x * env[:, None]

    mono_in = x.mean(axis=1)
    mono_out = y.mean(axis=1)

    kept = np.zeros(n, dtype=bool)
    for s, e in windows:
        kept[max(0, int(s * sr)):min(n, int(e * sr))] = True
    gated = ~kept

    speech_before = band_db(mono_in[kept], sr, *SPEECH_BAND)
    speech_after = band_db(mono_out[kept], sr, *SPEECH_BAND)
    gap_before = rms_db(mono_in[gated])
    gap_after = rms_db(mono_out[gated])

    write_wav(a.out, y, sr)
    if tmp:
        Path(tmp.name).unlink(missing_ok=True)

    report = {
        "audio": a.audio,
        "out": a.out,
        "duration_s": round(duration, 3),
        "words": len(words),
        "speech_windows": len(windows),
        "speech_fraction": round(float(kept.mean()), 4),
        "pre_s": a.pre, "post_s": a.post, "bridge_s": a.bridge, "fade_s": a.fade,
        "gap_floor_db": a.floor,
        "speech_band_db_before": round(speech_before, 2),
        "speech_band_db_after": round(speech_after, 2),
        "speech_band_change_db": round(speech_after - speech_before, 3),
        "guard_db": a.guard_db,
        "guard_rescued_spans": [[round(s0, 3), round(e0, 3)] for s0, e0 in guarded],
        "gap_rms_db_before": round(gap_before, 2),
        "gap_rms_db_after": round(gap_after, 2),
        "gap_reduction_db": round(gap_before - gap_after, 2),
    }
    print(f"words                : {len(words)}")
    if guarded:
        print(f"loudness guard       : kept {len(guarded)} span(s) the word list "
              f"missed: " + ", ".join(f"{s0:.2f}-{e0:.2f}s" for s0, e0 in guarded))
    print(f"speech windows       : {len(windows)} covering {kept.mean():.1%} of the clip")
    print(f"speech band kept     : {speech_before:.2f} -> {speech_after:.2f} dB "
          f"({speech_after - speech_before:+.3f} dB)")
    print(f"between the words    : {gap_before:.1f} -> {gap_after:.1f} dB "
          f"({gap_before - gap_after:.1f} dB removed)")
    if a.report:
        Path(a.report).parent.mkdir(parents=True, exist_ok=True)
        Path(a.report).write_text(json.dumps(report, indent=1))
        print(f"report -> {a.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
