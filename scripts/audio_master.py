#!/usr/bin/env python3
"""Consolidated audio mastering engine.

Replaces the one-off bash+python scripts built per-job in earlier sessions
(scratchpad build.sh/build2.sh/dfn_var.py from listing-02 v3/v4) with one
reusable, documented tool. Three things on purpose:

1. It measures before it chooses. `diagnose` looks at the RAW source (noise
   floor, speech level, SNR, how much makeup gain would be needed) and gives
   a verdict -- clean / recoverable / marginal -- rather than always running
   the heaviest chain. "Do not blindly cascade noise reduction models."
2. Every preset ends at the same documented quality bar (benchmark() below),
   so two presets are comparable on the same footage, not just vibes.
3. DeepFilterNet3 (not RNNoise) is the default heavy-noise stage -- measured
   on real footage at ~50dB speech/noise separation vs RNNoise's ~33dB, at
   less cost to the voice itself (TOOLING.md). RNNoise is kept as a `light`
   preset option for already-clean recordings where DFN's heavier processing
   isn't needed.

Usage:
    python scripts/audio_master.py diagnose <source.mp4-or-wav>
    python scripts/audio_master.py process <source> <out.wav> --preset <name>
    python scripts/audio_master.py benchmark <source> --out-dir <dir> [--presets a,b,c]

Presets: clean, dialogue, dialogue-heavy, outdoor, music-bed
(see PRESETS below for exact chains).
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile

import numpy as np

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DFN_PY = os.path.join(REPO, ".venv-dfn", "bin", "python")
DENOISE = os.path.join(REPO, "scripts", "denoise.py")

SPEECH_BAND = (300, 3400)  # the band intelligibility actually lives in


# ---------------------------------------------------------------- utilities

def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"command failed: {' '.join(cmd)}\n{r.stderr[-2000:]}")
    return r.stdout, r.stderr


def to_wav(src, dst, sr=48000, mono=True):
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", src]
    if mono:
        cmd += ["-ac", "1"]
    cmd += ["-ar", str(sr), "-c:a", "pcm_s16le", dst]
    run(cmd)
    return dst


def read_samples(wav):
    import wave
    with wave.open(wav, "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        raw = w.readframes(n)
        data = np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768.0
        ch = w.getnchannels()
        if ch > 1:
            data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def mean_volume_db(wav):
    _, err = run(["ffmpeg", "-hide_banner", "-i", wav, "-af", "volumedetect",
                  "-f", "null", "-"])
    m = re.search(r"mean_volume:\s*(-?[\d.]+)\s*dB", err)
    return float(m.group(1)) if m else -90.0


def detect_silence(wav, noise_db=None, min_dur=0.3):
    """Pause windows via ffmpeg silencedetect.

    A fixed absolute threshold (e.g. -35dB) silently misdetects a very quiet
    source: if the whole recording sits at -46dB like listing-02's raw audio
    did, NOTHING crosses -35dB except noise spikes, so "speech" ends up being
    noise and "silence" ends up being almost the entire file. Self-calibrate
    against the file's own mean_volume instead, unless the caller overrides.
    """
    if noise_db is None:
        noise_db = mean_volume_db(wav) + 4.0
    _, err = run(["ffmpeg", "-hide_banner", "-i", wav,
                  "-af", f"silencedetect=noise={noise_db}dB:d={min_dur}",
                  "-f", "null", "-"])
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end: ([\d.]+)", err)]
    return list(zip(starts, ends[: len(starts)]))


def rms_db(data, sr, start, end, band=None):
    i0, i1 = int(start * sr), int(end * sr)
    seg = data[i0:i1]
    if len(seg) == 0:
        return -120.0
    if band:
        seg = bandpass(seg, sr, *band)
    rms = np.sqrt(np.mean(seg.astype(np.float64) ** 2)) + 1e-12
    return 20 * np.log10(rms)


def bandpass(seg, sr, lo, hi):
    n = len(seg)
    if n < 4:
        return seg
    spec = np.fft.rfft(seg)
    freqs = np.fft.rfftfreq(n, d=1.0 / sr)
    mask = (freqs >= lo) & (freqs <= hi)
    spec = spec * mask
    return np.fft.irfft(spec, n)


def measure_loudness(wav):
    _, err = run(["ffmpeg", "-hide_banner", "-i", wav,
                  "-af", "loudnorm=I=-14:TP=-1.5:LRA=9:print_format=json",
                  "-f", "null", "-"])
    m = re.search(r"\{[^{}]*input_i[^{}]*\}", err, re.S)
    d = json.loads(m.group(0))
    return {k: float(v) for k, v in d.items() if k.startswith("input_")}


def count_clipped(data, thresh=0.999):
    return int(np.sum(np.abs(data) >= thresh))


# -------------------------------------------------------------- diagnostics

def diagnose(src):
    """Look at the RAW source before deciding how hard to process it."""
    with tempfile.TemporaryDirectory() as td:
        wav = to_wav(src, os.path.join(td, "raw.wav"))
        data, sr = read_samples(wav)
        pauses = detect_silence(wav)
        loud = measure_loudness(wav)

        pause_db = np.mean([rms_db(data, sr, s, e) for s, e in pauses]) if pauses else None
        dur = len(data) / sr
        # "speech" = everything not flagged as a pause, sampled in 1s windows
        speech_windows = []
        t = 0.0
        pause_set = pauses
        while t < dur - 1.0:
            if not any(s <= t <= e for s, e in pause_set):
                speech_windows.append((t, t + 1.0))
            t += 1.0
        speech_db = np.mean([rms_db(data, sr, s, e) for s, e in speech_windows]) if speech_windows else None

        snr = (speech_db - pause_db) if (pause_db is not None and speech_db is not None) else None
        clipped = count_clipped(data)

        # how much gain would be needed to bring speech to a healthy -20dBFS
        makeup_db = (-20.0 - speech_db) if speech_db is not None else None

        if snr is None:
            verdict = "COULD NOT MEASURE (no clear pauses detected -- check manually)"
        elif snr >= 15:
            verdict = "CLEAN -- light processing (preset: clean or dialogue) is enough"
        elif snr >= 6:
            verdict = "RECOVERABLE -- needs the heavy chain (preset: dialogue-heavy); expect some residual noise"
        else:
            verdict = ("MARGINAL -- heavy processing will remove most noise but the mic "
                       "was barely capturing signal; re-recording is the real fix if this "
                       "is for anything beyond quick social content")

        return {
            "duration_s": round(dur, 2),
            "integrated_lufs": loud.get("input_i"),
            "true_peak_dbfs": loud.get("input_tp"),
            "pause_db": round(pause_db, 1) if pause_db is not None else None,
            "speech_db": round(speech_db, 1) if speech_db is not None else None,
            "snr_db": round(snr, 1) if snr is not None else None,
            "clipped_samples": clipped,
            "suggested_makeup_gain_db": round(makeup_db, 1) if makeup_db is not None else None,
            "verdict": verdict,
        }


# ------------------------------------------------------------------ presets

# Each stage is (kind, params). "pre_gain_db" and "pre_highpass" run before
# DFN (on the raw signal); everything after "dfn" runs on DFN's output.
# The EQ/compressor/limiter shape (240Hz cut, 3.4kHz presence lift, 8kHz air
# shelf, -20dB:3.5 compression, 0.97 limiter ceiling) is the one proven in
# styles/audio-processing.md on real Barsol/Walia reference clips -- not
# reinvented here, just made reusable instead of copy-pasted per job.
VOICE_TAIL = (
    "deesser=i=0.4:m=0.5:f=0.25,"
    "equalizer=f=240:t=q:w=1.4:g=-3,"
    "equalizer=f=3400:t=q:w=1.3:g=3.5,"
    "equalizer=f=8000:t=h:w=2000:g=2.5,"
    "acompressor=threshold={thresh}dB:ratio={ratio}:attack={attack}:release={release}:makeup=2,"
    "alimiter=limit=0.97:level=disabled"
)

PRESETS = {
    "clean": {
        "description": "Already-good studio/lav audio. No DFN -- just tidy up.",
        "pre_gain_db": 0,
        "pre_highpass": None,
        "dfn": None,
        "post": "highpass=f=70," + VOICE_TAIL.format(thresh=-18, ratio=2, attack=10, release=200),
    },
    "dialogue": {
        "description": "Normal dialogue with light-to-moderate background noise.",
        "pre_gain_db": 0,
        "pre_highpass": "highpass=f=80",
        "dfn": {"post_filter": False, "atten_db": None},
        "post": "highpass=f=80," + VOICE_TAIL.format(thresh=-20, ratio=3, attack=8, release=250),
    },
    "dialogue-heavy": {
        "description": ("Noisy/hissy recordings needing real gain recovery -- "
                         "DFN with post_filter, the configuration proven on "
                         "listing-02's recovered-from-near-silence audio."),
        "pre_gain_db": 28,
        "pre_highpass": "highpass=f=90:p=2,highpass=f=90:p=2,highpass=f=90:p=2",
        "dfn": {"post_filter": True, "atten_db": None},
        "post": "highpass=f=90," + VOICE_TAIL.format(thresh=-22, ratio=4, attack=6, release=300),
    },
    "outdoor": {
        "description": "Outdoor dialogue: wind rumble + ambient noise.",
        "pre_gain_db": 6,
        "pre_highpass": "highpass=f=120:p=2",
        "dfn": {"post_filter": True, "atten_db": None},
        "post": "highpass=f=120," + VOICE_TAIL.format(thresh=-20, ratio=3, attack=8, release=250),
    },
    "music-bed": {
        "description": "Music/SFX beds -- no voice denoising, EQ + loudness only.",
        "pre_gain_db": 0,
        "pre_highpass": None,
        "dfn": None,
        "post": "highpass=f=40,lowpass=f=16000",
    },
}

TARGET_I, TARGET_TP, TARGET_LRA = -14.0, -1.5, 9.0


def two_pass_loudnorm(src, dst, post_filters):
    chain1 = f"{post_filters}," if post_filters else ""
    _, err = run(["ffmpeg", "-hide_banner", "-i", src, "-af",
                  f"{chain1}loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:print_format=json",
                  "-f", "null", "-"])
    m = re.search(r"\{[^{}]*input_i[^{}]*\}", err, re.S)
    d = json.loads(m.group(0))
    chain2 = (f"{chain1}loudnorm=I={TARGET_I}:TP={TARGET_TP}:LRA={TARGET_LRA}:"
              f"measured_I={d['input_i']}:measured_TP={d['input_tp']}:"
              f"measured_LRA={d['input_lra']}:measured_thresh={d['input_thresh']}:"
              f"offset={d['target_offset']}:linear=true,aresample=48000:resampler=soxr")
    run(["ffmpeg", "-v", "error", "-y", "-i", src, "-af", chain2,
         "-c:a", "pcm_s16le", dst])


def process(src, dst, preset_name, save_stages_to=None):
    """save_stages_to: optional dir to also copy pre-DFN and post-DFN audio
    into, as pre.wav / dfn.wav -- lets benchmark() measure what DFN alone did
    to the voice, at a point before the deliberate gain-up and final
    loudnorm, instead of comparing the finished (intentionally +many dB
    louder) output against the raw source directly."""
    if preset_name not in PRESETS:
        raise ValueError(f"unknown preset {preset_name!r}; choices: {list(PRESETS)}")
    p = PRESETS[preset_name]
    if p["dfn"] is not None and not os.path.exists(DFN_PY):
        raise RuntimeError(
            f"preset {preset_name!r} needs DeepFilterNet but {DFN_PY} doesn't "
            f"exist -- run scripts/setup_denoise.sh first")

    with tempfile.TemporaryDirectory() as td:
        pre = os.path.join(td, "pre.wav")
        af = []
        if p["pre_gain_db"]:
            af.append(f"volume={p['pre_gain_db']}dB")
        if p["pre_highpass"]:
            af.append(p["pre_highpass"])
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", src, "-vn", "-ac", "1", "-ar", "48000"]
        if af:
            cmd += ["-af", ",".join(af)]
        cmd += ["-c:a", "pcm_s16le", pre]
        run(cmd)

        stage = pre
        if p["dfn"] is not None:
            dfn_out = os.path.join(td, "dfn.wav")
            cmd = [DFN_PY, DENOISE, stage, dfn_out]
            if not p["dfn"]["post_filter"]:
                cmd.append("--no-post-filter")
            if p["dfn"]["atten_db"] is not None:
                cmd += ["--atten-db", str(p["dfn"]["atten_db"])]
            run(cmd)
            stage = dfn_out

        if save_stages_to:
            os.makedirs(save_stages_to, exist_ok=True)
            import shutil
            shutil.copy(pre, os.path.join(save_stages_to, f"{preset_name}.pre.wav"))
            shutil.copy(stage, os.path.join(save_stages_to, f"{preset_name}.dfn.wav"))

        two_pass_loudnorm(stage, dst, p["post"])
    return dst


# ---------------------------------------------------------------- benchmark

def benchmark_one(speech_windows, out_wav, pre_wav, dfn_wav):
    """voice_change_db compares DFN's own input vs output (both still at the
    pre-gain-recovered level, before the final loudnorm gain-matches
    everything to -14 LUFS) -- NOT the finished output against the raw
    source, which would mostly just measure the deliberate makeup gain."""
    data, sr = read_samples(out_wav)
    pauses_out = detect_silence(out_wav)

    pause_db = np.mean([rms_db(data, sr, s, e) for s, e in pauses_out]) if pauses_out else None
    speech_db = np.mean([rms_db(data, sr, s, e) for s, e in speech_windows]) if speech_windows else None

    voice_change_db = None
    if pre_wav and dfn_wav and os.path.exists(pre_wav) and os.path.exists(dfn_wav):
        pre_data, pre_sr = read_samples(pre_wav)
        dfn_data, dfn_sr = read_samples(dfn_wav)
        pre_band = np.mean([rms_db(pre_data, pre_sr, s, e, band=SPEECH_BAND) for s, e in speech_windows])
        dfn_band = np.mean([rms_db(dfn_data, dfn_sr, s, e, band=SPEECH_BAND) for s, e in speech_windows])
        voice_change_db = round(abs(dfn_band - pre_band), 1)

    loud = measure_loudness(out_wav)
    clipped = count_clipped(data)

    return {
        "pause_db": round(pause_db, 1) if pause_db is not None else None,
        "speech_db": round(speech_db, 1) if speech_db is not None else None,
        "separation_db": round(speech_db - pause_db, 1) if (pause_db is not None and speech_db is not None) else None,
        "voice_change_db": voice_change_db,
        "integrated_lufs": round(loud["input_i"], 1),
        "true_peak_dbfs": round(loud["input_tp"], 1),
        "clipped_samples": clipped,
    }


def benchmark(src, out_dir, presets):
    os.makedirs(out_dir, exist_ok=True)
    raw_wav = to_wav(src, os.path.join(out_dir, "_raw.wav"))
    raw_data, raw_sr = read_samples(raw_wav)
    pauses = detect_silence(raw_wav)
    dur = len(raw_data) / raw_sr
    speech_windows, t = [], 0.0
    while t < dur - 1.0:
        if not any(s <= t <= e for s, e in pauses):
            speech_windows.append((t, t + 1.0))
        t += 1.0

    stages_dir = os.path.join(out_dir, "_stages")
    results = {}
    for name in presets:
        dst = os.path.join(out_dir, f"{name}.wav")
        print(f"  processing {name} ...", file=sys.stderr)
        process(src, dst, name, save_stages_to=stages_dir)
        pre_wav = os.path.join(stages_dir, f"{name}.pre.wav")
        dfn_wav = os.path.join(stages_dir, f"{name}.dfn.wav")
        results[name] = benchmark_one(speech_windows, dst, pre_wav, dfn_wav)

    return results, pauses, speech_windows


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    d = sub.add_parser("diagnose")
    d.add_argument("src")

    pr = sub.add_parser("process")
    pr.add_argument("src")
    pr.add_argument("dst")
    pr.add_argument("--preset", required=True, choices=list(PRESETS))

    b = sub.add_parser("benchmark")
    b.add_argument("src")
    b.add_argument("--out-dir", required=True)
    b.add_argument("--presets", default="clean,dialogue,dialogue-heavy")

    a = ap.parse_args()

    if a.cmd == "diagnose":
        print(json.dumps(diagnose(a.src), indent=2))
    elif a.cmd == "process":
        p = PRESETS[a.preset]
        pre_af = ",".join(x for x in [
            f"volume={p['pre_gain_db']}dB" if p["pre_gain_db"] else None,
            p["pre_highpass"]] if x)
        print(f"preset {a.preset!r}: {p['description']}")
        print(f"  pre  : {pre_af or '(none)'}")
        print(f"  dfn  : {p['dfn']}")
        print(f"  post : {p['post']}")
        process(a.src, a.dst, a.preset)
        print(f"-> {a.dst}")
    elif a.cmd == "benchmark":
        results, pauses, speech_windows = benchmark(a.src, a.out_dir, a.presets.split(","))
        print(f"\n{len(pauses)} pause windows, {len(speech_windows)} speech windows sampled\n")
        print(f"{'preset':16s} {'pause dB':>9s} {'speech dB':>10s} {'sep dB':>8s} "
              f"{'Dvoice dB':>10s} {'LUFS':>7s} {'peak':>7s} {'clip':>6s}")
        for name, r in results.items():
            print(f"{name:16s} {r['pause_db']!s:>9s} {r['speech_db']!s:>10s} "
                  f"{r['separation_db']!s:>8s} {r['voice_change_db']!s:>10s} "
                  f"{r['integrated_lufs']!s:>7s} {r['true_peak_dbfs']!s:>7s} "
                  f"{r['clipped_samples']!s:>6s}")
        with open(os.path.join(a.out_dir, "benchmark.json"), "w") as f:
            json.dump(results, f, indent=2)


if __name__ == "__main__":
    main()
