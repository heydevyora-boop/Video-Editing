#!/usr/bin/env python3
"""Voice isolation / noise cancellation via DeepFilterNet3.

This is the primary noise-reduction stage for audio-design and video-editor
jobs, replacing the older RNNoise (arnndn) + afftdn chain. Measured on real
footage (see TOOLING.md): DeepFilterNet3 achieves ~50dB of speech/noise
separation during real pauses vs ~33dB for the RNNoise chain, while changing
the speech level itself less (2.2dB vs 3.3dB) — i.e. it removes more noise
while preserving more of the original voice.

Must be run with the dedicated venv at .venv-dfn/ (DeepFilterNet needs an
older torch/torchaudio API surface than the rest of this repo's tooling, and
pulls numpy<2 which conflicts with OpenCV/other packages in the main
environment — see TOOLING.md for why it's isolated). If .venv-dfn/ doesn't
exist, run scripts/setup_denoise.sh first.

`post_filter=True` is the default as of listing-02 v4 ("chain H") — measured
on real footage to tighten the noise floor further than the plain model
output, at no measurable extra cost to the voice (see TOOLING.md and
edited/listing-02/qc-report-v4.md). Pass --no-post-filter to get the older
(plain) behavior if a given recording ever sounds over-processed with it on.

Usage:
    .venv-dfn/bin/python scripts/denoise.py <input.wav> <output.wav> \
        [--no-post-filter] [--atten-db N]

Input can be any format ffmpeg/soundfile can read; output is written as the
enhanced mono WAV at DeepFilterNet's native 48kHz. Run the usual EQ/deesser/
compressor/loudnorm polish tail (ffmpeg) on the OUTPUT of this script, not
before it — DeepFilterNet expects relatively raw (if gain-corrected) input.

This is normally called by scripts/audio_master.py as one stage of a full
preset chain, not run standalone, but works standalone for debugging.
"""
import argparse
import torch
import torchaudio
import soundfile as sf
from df.enhance import enhance, init_df


def denoise(src, dst, post_filter=True, atten_db=None):
    model, df_state, _ = init_df(post_filter=post_filter, log_level="ERROR")
    sr = df_state.sr()

    data, orig_sr = sf.read(src, dtype="float32", always_2d=True)  # [T, C]
    wav = torch.from_numpy(data.T)  # [C, T]
    if wav.shape[0] > 1:
        wav = wav.mean(dim=0, keepdim=True)
    if orig_sr != sr:
        wav = torchaudio.functional.resample(wav, orig_sr, sr)

    enhanced = enhance(model, df_state, wav, atten_lim_db=atten_db)
    sf.write(dst, enhanced.squeeze(0).numpy(), sr)
    return sr, tuple(enhanced.shape)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("src")
    p.add_argument("dst")
    p.add_argument("--no-post-filter", action="store_true",
                    help="use DeepFilterNet's plain output (pre-v4 default)")
    p.add_argument("--atten-db", type=float, default=None,
                    help="limit attenuation to N dB (leaves more residual "
                         "noise but can sound less processed)")
    a = p.parse_args()

    sr, shape = denoise(a.src, a.dst, post_filter=not a.no_post_filter,
                         atten_db=a.atten_db)
    print(f"[denoise.py] {a.src} -> {a.dst}: {shape} @ {sr}Hz "
          f"(post_filter={not a.no_post_filter}, atten_db={a.atten_db})")


if __name__ == "__main__":
    main()
