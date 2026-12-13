# Audio processing — voice isolation, noise cancellation, mastering

**Use `scripts/audio_master.py` for this** — it consolidates what used to be
rebuilt by hand, differently, on every job (see `TOOLING.md`'s history of
listing-02 v3/v4). It does three things the manual recipe below didn't:

1. **Diagnoses the source before choosing a preset.** `diagnose` measures
   the raw recording's noise floor, speech level and SNR and tells you
   whether it's clean, recoverable, or so quiet that re-recording is the
   real fix — rather than always reaching for the heaviest chain.
2. **Presets instead of hand-tuned filter strings per job** (`clean`,
   `dialogue`, `dialogue-heavy`, `outdoor`, `music-bed` — see the script for
   the exact chain each one runs).
3. **Benchmarks candidates against each other on the same measurement
   methodology**, so "is this actually better" has a number behind it, not
   just a listen.

```bash
# 1. find out what you're dealing with
python scripts/audio_master.py diagnose raw/<file>.mp4

# 2. run the preset it recommends
python scripts/audio_master.py process raw/<file>.mp4 out.wav --preset dialogue-heavy

# or compare presets on the same file first
python scripts/audio_master.py benchmark raw/<file>.mp4 --out-dir /tmp/bench --presets clean,dialogue,dialogue-heavy
```

Every preset that needs DeepFilterNet3 calls `scripts/denoise.py` internally
(via `.venv-dfn/`, see `TOOLING.md` for why it's a separate venv — DeepFilterNet
needs an older torch/torchaudio API and pulls `numpy<2`, which conflicts with
OpenCV elsewhere in the main environment). If `.venv-dfn/` doesn't exist yet,
run `bash scripts/setup_denoise.sh` once (downloads ~170MB: torch, torchaudio,
the DeepFilterNet3 model).

## Why DeepFilterNet3, not RNNoise, as the default heavy-noise stage

**Why this over the older RNNoise (`arnndn`) + `afftdn` ffmpeg chain**
(measured on real footage, not assumed — see `TOOLING.md` for the full
benchmark): DeepFilterNet3 gets **~50dB** of speech/noise separation during
real pauses vs **~33dB** for RNNoise+afftdn, while moving the speech level
itself *less* (2.2dB vs 3.3dB) — it removes more background noise and
preserves more of the original voice doing it. No clipping or flattening
artifacts observed (`astats` flat factor 0.0 in both).

The old ffmpeg-only chain (`highpass=f=90,arnndn=m=assets/models/sh.rnnn,
afftdn=nr=10:nf=-50`) is still a reasonable fallback if DeepFilterNet isn't
set up and there's no time to fix that — it's just measurably worse, and the
user should be told that's what's running.

## The mastering tail — EQ, de-ess, compress, limit, loudnorm

This is `audio_master.py`'s `VOICE_TAIL` constant plus a per-preset highpass
and two-pass `loudnorm`, not something to hand-assemble per job anymore:
tone-shaping (240Hz cut, 3.4kHz presence lift, 8kHz air shelf), de-essing,
compression, and a 0.97 limiter ceiling before loudness targeting.

- **-14 LUFS / -1.5 dBFS true peak** is the target — it's what both Barsol
  and Walia reference clips measure at. `audio_master.py`'s `two_pass_loudnorm`
  always measures pass 1 first and feeds its `measured_*` values into pass 2 —
  never guess those values, the result drifts off target if you do.
- The EQ numbers are a starting point tuned for a male voiceover on a lav
  mic — re-measure and adjust `VOICE_TAIL` per voice/mic rather than
  assuming it transfers to a very different source untouched.
- If a job still needs to hand-build an `edit-plan.json` for `assemble.py`
  directly (rather than going through `audio_master.py` first), copy the
  filter string `audio_master.py process --preset <name>` printed and paste
  it into `audio.source.filters`, pointed at the raw source — don't
  re-derive it by hand.

## If there's real background noise, not just mic hiss

DeepFilterNet3 is trained for speech enhancement — it's extremely effective
against steady-state noise (room hiss, hum, fan noise) and reasonably good
against transient noise (traffic, a door, light wind). It is not a substitute
for `video-matting`/`subject-segmentation`'s job of isolating a *visual*
subject, and it won't clean up heavily clipped/distorted audio (garbage in,
garbage out — if the source recording clips, fix the recording next time,
don't expect a denoiser to undo it).
