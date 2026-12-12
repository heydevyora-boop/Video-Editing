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

Usage:
    .venv-dfn/bin/python scripts/denoise.py <input.wav> <output.wav>

Input can be any format ffmpeg/soundfile can read; output is written as the
enhanced mono WAV at DeepFilterNet's native 48kHz. Run the usual EQ/deesser/
compressor/loudnorm polish tail (ffmpeg) on the OUTPUT of this script, not
before it — DeepFilterNet expects relatively raw (if gain-corrected) input.
"""
import sys
import torch
import torchaudio
import soundfile as sf
from df.enhance import enhance, init_df


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    src, dst = sys.argv[1], sys.argv[2]

    model, df_state, _ = init_df()
    sr = df_state.sr()

    data, orig_sr = sf.read(src, dtype="float32", always_2d=True)  # [T, C]
    wav = torch.from_numpy(data.T)  # [C, T]
    if wav.shape[0] > 1:
        wav = wav.mean(dim=0, keepdim=True)
    if orig_sr != sr:
        wav = torchaudio.functional.resample(wav, orig_sr, sr)

    enhanced = enhance(model, df_state, wav)
    sf.write(dst, enhanced.squeeze(0).numpy(), sr)
    print(f"[denoise.py] {src} -> {dst}: {tuple(enhanced.shape)} @ {sr}Hz")


if __name__ == "__main__":
    main()
