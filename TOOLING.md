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
