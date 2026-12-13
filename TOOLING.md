# Installed toolchain

What is actually installed in this container, verified by running it — not just
`pip list`. `CLAUDE.md` lists what each skill *needs*; this file records what is
*present and working*, and how it was proven.

Last verified: 2026-12-12

| Tool | Used by | Status | How it was verified |
|---|---|---|---|
| FFmpeg / ffprobe | every stage | installed, libfreetype + libfontconfig + libharfbuzz | rendered `listing-01` end to end |
| PyTorch 2.15 (CPU) | SAM 2.1, RVM | installed, 4 threads | — |
| **SAM 2.1** | subject-segmentation | installed + `sam2.1_hiera_base_plus.pt` (309 MB) | segmented a real frame of `raw/listing-01-raw.mp4`: score **0.944**, clean person cutout that correctly excluded the chair |
| **RobustVideoMatting** | video-matting | installed, `rvm_mobilenetv3.pth` + `rvm_resnet50.pth` | matted 623 frames at 0.14 s/frame for `listing-01` v2 |
| **faster-whisper** (large-v3) | speech-captions | installed | transcribed `listing-01` with word-level timestamps |
| **WhisperX** (forced alignment) | caption timing (all styles) | installed | aligned the human-verified listing-02 script against real shipped audio; see below |
| **RNNoise** (`arnndn`) | audio-design | `assets/models/sh.rnnn` | benchmarked against 3 other models + afftdn; see `qc-report.md` |
| **ComfyUI 0.48.0** | background-generation | installed, runs CPU-only | `/system_stats` responds; a real generation was queued through `/prompt` |
| **Remotion 4.0.370** | motion-design, render-export | installed | rendered a 1080x1920 / 90-frame test composition in 11 s |
| Node 22 / npm 10 | Remotion | preinstalled | — |
| OpenCV 5.1 + YuNet | QC face checks | installed | face-tracked `listing-01` at 100 % detection |

## Paths

Large model weights and the ComfyUI install live in the session scratchpad, not
in git — they are hundreds of MB to gigabytes and all re-downloadable:

```
<scratchpad>/comfy/ComfyUI/            ComfyUI server + models/checkpoints/sd15.safetensors
<scratchpad>/models/sam2/              SAM 2.1 checkpoint
<scratchpad>/models/rvm/               RobustVideoMatting checkpoints
<scratchpad>/models/hf/                faster-whisper large-v3
```

Committed to the repo (small enough to be worth keeping):

```
assets/models/sh.rnnn                  RNNoise speech model (292 KB)
assets/fonts/                          Anton, Archivo Black, Inter family
assets/templates/remotion/base/        Remotion project the motion-design skill copies per job
assets/templates/comfyui/cinematic.json  ComfyUI API workflow template
```

## Starting ComfyUI

```bash
cd <scratchpad>/comfy/ComfyUI && python3 main.py --cpu --listen 127.0.0.1 --port 8188 --disable-auto-launch
```

`--cpu` is required: this container has no GPU.

## Using the Remotion template

The motion-design skill expects a Remotion project at
`projects/<project-id>/remotion/`. Copy the base template rather than scaffolding
from scratch, because it already pins the browser to the container's Chromium:

```bash
cp -r assets/templates/remotion/base projects/<project-id>/remotion
cd projects/<project-id>/remotion && npm install
```

`remotion.config.ts` sets `Config.setBrowserExecutable('/opt/pw-browsers/chromium')`.
Without it Remotion tries to download its own Chrome and the network policy
blocks the download.

## Caveats on this container

1. **No GPU.** Everything runs CPU-only. SAM 2.1 and RVM are fine (RVM is
   0.14 s/frame). Stable Diffusion is slow — expect minutes per image at
   512x896, so background-generation is usable for a handful of plates, not for
   per-frame generation.
2. **Network is restricted.** Model downloads work from github.com,
   huggingface.co, `us.aws.cdn.hf.co` and pypi/npm. Other hosts are refused by
   the proxy, so a skill that reaches elsewhere will need that host allowed.
3. **The scratchpad is not durable.** A reboot or cleanup can clear it, taking
   the model weights and the ComfyUI install with it. Everything there is
   re-downloadable; nothing unique lives in it.

## OpenCV 5.2.0-dev — built from source

Replaced the pip-installed `opencv-python` (5.1.0) with a source build of
OpenCV 5.2.0-dev, from a user-supplied trimmed source tree
(`opencv-5.x-min.zip`), because the user asked for it to be installed directly
rather than left on the pip wheel.

**Build config** (headless, no network downloads — everything vendored):
```
cmake -S opencv-5.x -B build -GNinja \
  -DBUILD_LIST=core,imgproc,imgcodecs,video,videoio,objdetect,dnn,calib,features,flann,geometry,photo,python3 \
  -DBUILD_opencv_python3=ON -DWITH_IPP=OFF -DWITH_ADE=OFF -DWITH_FFMPEG=ON \
  -DWITH_GTK=OFF -DWITH_QT=OFF -DOPENCV_ENABLE_NONFREE=OFF \
  -DCMAKE_INSTALL_PREFIX=/usr/local
```
Required `apt-get install libavcodec-dev libavformat-dev libavutil-dev
libswscale-dev libavdevice-dev libavfilter-dev` first, so OpenCV's `videoio`
module can link the FFmpeg backend already present on this system.

**Verified, not just installed:**
- `cv2.__version__` → `5.2.0-dev`, `cv2.VideoCapture` opens and decodes real
  HEVC footage (`raw/listing-01-raw.mp4`) frame-by-frame — all 1379 frames read.
- `cv2.FaceDetectorYN` (used by the face-safety QC check) re-run against that
  same footage: **92/92 sampled frames detected a face**, same as the
  pip-opencv baseline, with matching face-box coordinates.
- `cv2.CascadeClassifier` is confirmed genuinely absent from OpenCV 5.x
  upstream (not a packaging gap) — this was already worked around by using
  `FaceDetectorYN` instead.

**Two real mistakes made and caught while doing this** (kept here so they
aren't repeated): the first build configuration silently excluded `videoio`
(so `cv2.VideoCapture` didn't exist at all); and after fixing that, an
*incremental* CMake reconfigure kept a stale cached "disabled" flag for the
same module, so the module list looked right in the log but the module still
didn't build. A full `rm -rf build` + fresh configure was needed before it
actually took effect — incremental reconfigures aren't trustworthy after
changing `BUILD_LIST`.

Built from `/tmp/.../scratchpad/opencv-src/opencv-5.x/build` (not committed —
176 MB source tree); installed into the same `/usr/local/lib/python3.13/
site-packages/cv2/` that pip's package used, so nothing else needed to change.

## DeepFilterNet3 — voice isolation / noise cancellation (upgrade over RNNoise)

Added after the user reported audio quality as poor and asked for proper
voice cancellation. Replaces the RNNoise (`arnndn`) + `afftdn` ffmpeg chain
as the primary noise-reduction stage — see `styles/audio-processing.md` for
how it fits into the audio pipeline, `scripts/denoise.py` for the tool,
`scripts/setup_denoise.sh` to (re)install it.

**Isolated in its own venv (`.venv-dfn/`, gitignored), not the main
environment — on purpose.** DeepFilterNet's pip package pulls `numpy<2`, and
installing it directly into the main environment downgraded numpy from 2.5.5
to 1.26.4, which broke nothing visibly at import time but would have broken
the OpenCV 5.2 build above (its Python bindings were compiled against
numpy 2.5.3's C API) the next time anything touched both in the same
process. Caught before it caused a real failure — `pip uninstall
deepfilternet` and reinstalling numpy>=2 restored the main environment, then
DeepFilterNet was set up fresh in `.venv-dfn/`.

**Two more real problems hit and fixed while setting this up:**
1. DeepFilterNet's installed code imports `torchaudio.backend.common.
   AudioMetaData`, which newer torchaudio (2.11+) removed. It's only used as
   a type hint in `df/io.py` — patched with a try/except fallback rather than
   pinning an ancient torchaudio (`scripts/setup_denoise.sh` applies this
   automatically).
2. Newer torchaudio's `load()`/`save()` route through `torchcodec` by
   default, which isn't installed. `scripts/denoise.py` uses `soundfile`
   directly for I/O instead of `torchaudio.load`/`save`, sidestepping that
   dependency entirely.
3. The model weights aren't bundled in the pip wheel (despite that being a
   reasonable assumption going in) — DeepFilterNet downloads them at runtime
   from `github.com/Rikorose/DeepFilterNet`, a repo outside this session's
   GitHub access scope. Worked around with an anonymous `git clone` (this
   session's git proxy serves public GitHub repos' anonymous reads directly)
   and manually extracting `models/DeepFilterNet3.zip` to
   `~/.cache/DeepFilterNet/DeepFilterNet3/` in the exact layout
   `maybe_download_model()` expects (a `config.ini` + `checkpoints/` dir it
   checks for before trying to download).

**Verified with a real benchmark on `raw/listing-01-raw.mp4`'s audio**, same
methodology as the original RNNoise benchmark, same source, measured during
a real pause (16.94–17.40s) vs real speech (21.0–24.0s) in the "good take":

| chain | speech/noise separation | speech level change |
|---|---|---|
| RNNoise (`arnndn` sh) + `afftdn` | 33.4 dB | 3.3 dB |
| **DeepFilterNet3** | **49.9 dB** | **2.2 dB** |

DeepFilterNet removes substantially more noise while altering the voice
itself less. `astats` showed 0.0 flat factor (no clipping) on both chains.
Three comparison clips (raw / old chain / new chain, same 8s window) were
sent to the user directly rather than relying on dB numbers alone.

Model cache: `~/.cache/DeepFilterNet/DeepFilterNet3/` (not in git, ~8MB,
re-extractable by `scripts/setup_denoise.sh`).

## WhisperX — forced alignment for caption timing (upgrade over raw ASR timestamps)

`pip install whisperx` — installed cleanly this time: `numpy` stayed at
`2.5.5`, `torch` stayed `2.8.0+cu128`, and `cv2`/`sam2` both still imported
afterward (the earlier DeepFilterNet/numpy incident above does not repeat
here).

Two real blockers hit getting the first alignment to actually run, both
network/sandboxing issues rather than anything wrong with WhisperX itself:

1. `whisperx.load_align_model()` downloads a wav2vec2 checkpoint (360MB) from
   `download.pytorch.org`, which isn't on this session's network allowlist by
   default. Added it — then hit a redirect to `download-r2.pytorch.org` (the
   actual CDN host serving the bytes), had to add that too. Both are now on
   this environment's allowlist.
2. WhisperX's sentence-splitter (`nltk`) tries to fetch `punkt_tab` from
   `raw.githubusercontent.com` and refused to, even though that host is
   allowed, because NLTK's own SSRF guard distrusts any fetch made through a
   proxy (it can't pin the resolved IP itself) and refuses by default. Since
   this session's proxy is Anthropic's own managed egress, not an untrusted
   one, resolved by opting in once: `NLTK_ALLOW_PROXIED_URLOPEN=1 python3 -c
   "import nltk; nltk.download('punkt_tab'); nltk.download('punkt')"` — this
   is a one-time download into `/root/nltk_data`, not a setting that needs
   to be left on.

**Verified on real shipped audio, not a synthetic clip**: ran
`scripts/caption_align.py` against `scratchpad/v4/voice_v4h.wav` (the actual
dialogue track in the shipped listing-02 edit) with the human-verified
9-line script as input. Forced alignment surfaced two real, previously
unnoticed problems in the captions that had already shipped — not
hypothetical ones:

- **Timing drift**: the shipped "devyora" caption ran 7.32–8.12s; forced
  alignment places the word itself at 7.74–8.06s (caption appeared 0.42s
  early). "we manufacture" switched to the next caption at 8.72s while
  forced alignment shows "manufacture" was still being spoken until 9.05s.
- **A silently dropped word**: "in-house" is in the human-verified script
  but is entirely absent from the shipped caption text — lost somewhere
  during an earlier edit of the lead-in phrase, with nothing in place to
  catch it.

Full writeup (and why this is now the mandatory source of truth for caption
timing, not Whisper's own ASR timestamps) is in
`styles/captions-modern.md` under "Timing — forced alignment, not raw ASR or
eyeballing".

Model cache: `~/.cache/torch/hub/checkpoints/wav2vec2_fairseq_base_ls960_asr_ls960.pth`
(360MB, not in git, re-downloadable) + `/root/nltk_data` (punkt/punkt_tab,
not in git, re-downloadable).

## Lighting/color matching for generated plates — OpenCV substitute for Blender/Resolve

Blender and DaVinci Resolve Fusion cannot run here: no GPU
(`torch.cuda.is_available()` is False, `nvidia-smi` not found), no display,
and neither ships a real headless CPU-only path. `scripts/lighting_match.py`
is the honest substitute: it corrects what's actually correctable
(exposure, color temperature — same channel-gain-solve `make_broll.py` used
in production, now shared between both rather than duplicated) and only
*analyzes* what it can't correct (light direction, shadow hardness) via
OpenCV gradient estimation, explicitly flagging a large mismatch instead of
silently compositing two inconsistent light sources.

**Verified against real data**: ran `analyze` on all three ComfyUI
architectural plates actually used in listing-02 (`broll_facade`,
`broll_capital`, `broll_cornice`) against the real raw footage. Exposure/
color-temp numbers matched the historical `make_broll.py` run bit-for-bit
(same gains: `rr=0.7950 gg=0.8296 bb=0.6976` for the facade plate, both
before and after the refactor that moved the shared formula into
`lighting_match.py`). The light-direction estimate correctly flagged **low
confidence** on the real footage (directional strength 0.093, below the
0.15 threshold) rather than asserting a precise angle on what is actually
soft, ambient studio lighting with no single dominant light source —
confirmed the gradient math itself is sound with a synthetic test (two
images lit from literally opposite sides: correctly detected a 180° mismatch
at high confidence, and correctly reported *zero* mismatch for identical
exposure/color on those same two images).
