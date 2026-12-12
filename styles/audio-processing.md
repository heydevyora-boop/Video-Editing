# Audio processing — voice isolation, noise cancellation, mastering

Every job's dialogue/voiceover audio goes through two separate stages before
it's referenced in `edit-plan.json`'s `audio.source.filters`. They're
separate because the first one isn't an ffmpeg filter — it's a neural model
that needs its own Python process.

## Stage 1 — Voice isolation (DeepFilterNet3)

**This is the primary noise-reduction step. Always run it before building the
polish tail below**, unless `.venv-dfn/` genuinely isn't available (see
`TOOLING.md`) — don't silently fall back to a worse chain without saying so.

```bash
# extract raw audio first, gain-matched (highpass removes rumble, volume
# brings a quiet recording up before denoising — DeepFilterNet works best
# on audio that isn't 30dB too quiet)
ffmpeg -v error -y -i <source> -vn -ar 48000 -ac 1 \
  -af "highpass=f=90,volume=<measured gain>dB" -c:a pcm_s16le /tmp/raw_gained.wav

# voice isolation / noise cancellation
.venv-dfn/bin/python scripts/denoise.py /tmp/raw_gained.wav /tmp/voice_isolated.wav
```

If `.venv-dfn/` doesn't exist yet, run `bash scripts/setup_denoise.sh` once
(downloads ~170MB: torch, torchaudio, the DeepFilterNet3 model). It's
isolated in its own venv deliberately — DeepFilterNet needs an older
torch/torchaudio API and pulls `numpy<2`, which conflicts with OpenCV and
other packages in the main environment. See `TOOLING.md` for the full story
and the mistakes made setting it up.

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

## Stage 2 — Mastering tail (ffmpeg, in `edit-plan.json`'s `audio.source.filters`)

Run on the OUTPUT of Stage 1, not before it. This is where tone-shaping,
de-essing, compression and final loudness targeting happen — DeepFilterNet's
job is noise removal, not mastering.

```
equalizer=f=240:t=q:w=1.4:g=-3,
equalizer=f=3400:t=q:w=1.3:g=3.5,
equalizer=f=8000:t=h:w=2000:g=2.5,
deesser=i=0.4:m=0.5:f=0.25,
acompressor=threshold=-20dB:ratio=3.5:attack=8:release=160:makeup=2,
loudnorm=I=-14:TP=-1.5:LRA=9:measured_I=<pass1>:measured_TP=<pass1>:measured_LRA=<pass1>:measured_thresh=<pass1>:offset=<pass1>:linear=true,
alimiter=limit=0.97:level=disabled
```

- **-14 LUFS / -1.5 dBFS true peak** is the target — it's what both Barsol
  and Walia reference clips measure at. Don't guess the `loudnorm` pass-2
  values; always run pass 1 first (`loudnorm=...:print_format=json` into
  `-f null -`) and feed its `measured_*` outputs into pass 2, or the result
  drifts off target.
- The EQ numbers (240Hz cut, 3.4kHz presence lift, 8kHz air shelf) are a
  starting point tuned for a male voiceover on a lav mic — re-measure and
  adjust per voice/mic rather than copying blindly onto a very different
  source.
- `scripts/assemble.py` takes this whole filter string verbatim in
  `edit-plan.json`'s `audio.source.filters` — write Stage 2's chain there,
  pointing `audio.source` at Stage 1's output file, not the original raw
  audio.

## If there's real background noise, not just mic hiss

DeepFilterNet3 is trained for speech enhancement — it's extremely effective
against steady-state noise (room hiss, hum, fan noise) and reasonably good
against transient noise (traffic, a door, light wind). It is not a substitute
for `video-matting`/`subject-segmentation`'s job of isolating a *visual*
subject, and it won't clean up heavily clipped/distorted audio (garbage in,
garbage out — if the source recording clips, fix the recording next time,
don't expect a denoiser to undo it).
