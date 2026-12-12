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
