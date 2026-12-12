#!/usr/bin/env bash
# Sets up DeepFilterNet3 (voice isolation / noise cancellation) in its own
# venv, isolated from the main environment because it needs an older
# torch/torchaudio API and pulls numpy<2, which conflicts with OpenCV and
# other packages used elsewhere in this pipeline. See TOOLING.md.
#
# Idempotent — safe to re-run. Run from the repo root:
#   bash scripts/setup_denoise.sh
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -d .venv-dfn ]; then
    echo "[setup_denoise] creating .venv-dfn"
    python3 -m venv .venv-dfn
fi

echo "[setup_denoise] installing deepfilternet + torch + torchaudio + soundfile"
.venv-dfn/bin/pip install --quiet --upgrade pip
.venv-dfn/bin/pip install --quiet deepfilternet torch torchaudio soundfile

# DeepFilterNet's own installed copy expects an old torchaudio API
# (torchaudio.backend.common.AudioMetaData) that newer torchaudio removed.
# It's only used as a type hint in df/io.py, so patch the import to fall
# back gracefully instead of pinning an ancient torchaudio.
IO_PY=".venv-dfn/lib/python3.13/site-packages/df/io.py"
if [ -f "$IO_PY" ] && ! grep -q "except ImportError" "$IO_PY"; then
    echo "[setup_denoise] patching df/io.py for torchaudio>=2.1 compatibility"
    python3 - "$IO_PY" <<'PYEOF'
import sys
f = sys.argv[1]
s = open(f).read()
s = s.replace(
    "from torchaudio.backend.common import AudioMetaData",
    "try:\n    from torchaudio.backend.common import AudioMetaData\n"
    "except ImportError:\n    from typing import Any as AudioMetaData  "
    "# torchaudio>=2.1 removed this; only used as a type hint here",
)
open(f, "w").write(s)
PYEOF
fi

# Model weights: DeepFilterNet's own downloader fetches these from
# github.com/Rikorose/DeepFilterNet, which this session's GitHub access
# doesn't cover by default (it's scoped to this repo) — anonymous git clone
# of a public repo works instead. If this fails in your environment, clone
# https://github.com/Rikorose/DeepFilterNet manually and extract
# models/DeepFilterNet3.zip to ~/.cache/DeepFilterNet/DeepFilterNet3/.
MODEL_DIR="$HOME/.cache/DeepFilterNet/DeepFilterNet3"
if [ ! -f "$MODEL_DIR/config.ini" ]; then
    echo "[setup_denoise] fetching DeepFilterNet3 model weights"
    TMP_CLONE=$(mktemp -d)
    GIT_LFS_SKIP_SMUDGE=1 git clone --depth 1 \
        https://github.com/Rikorose/deepfilternet "$TMP_CLONE/deepfilternet"
    mkdir -p "$HOME/.cache/DeepFilterNet"
    unzip -q "$TMP_CLONE/deepfilternet/models/DeepFilterNet3.zip" \
        -d "$HOME/.cache/DeepFilterNet/"
    rm -rf "$TMP_CLONE"
fi

echo "[setup_denoise] verifying"
.venv-dfn/bin/python -c "
from df.enhance import init_df
model, df_state, _ = init_df()
print('DeepFilterNet3 ready, sample rate', df_state.sr())
"
echo "[setup_denoise] done. Use: .venv-dfn/bin/python scripts/denoise.py <in.wav> <out.wav>"
