#!/usr/bin/env python3
"""Turn a still plate into a graded, slowly-moving b-roll clip.

Generated or stock stills almost never cut cleanly into graded footage. A
ComfyUI architectural plate came out at luminance 136 and R/B 1.22 against
footage sitting at luminance 76 and R/B 1.68 -- dropped in as-is it reads as a
brighter, cooler image pasted into a warm, moody edit, which is exactly the
"obviously AI" tell we are trying to avoid.

So this does two things:

1. **Grade-match to a reference video.** It measures the mean of each channel
   across sampled frames of the reference and of the plate, then solves per
   channel for the gain that lands the plate on the reference's balance. Note
   it matches channel *means*, which fixes colour cast and exposure; it does not
   match contrast curves, so a plate with wildly different contrast still needs
   a human eye on it.

2. **Give it motion.** A still cut into moving footage reads as a freeze-frame.
   A slow push (default 6% over the clip) is enough to keep it alive without
   drawing attention. The crop is computed per frame and the output is rendered
   at the project's own resolution.

`--lift` lets b-roll sit slightly brighter than the talking head, which is how
the reference edits treat cutaways -- they feel like a breath, not a dip.
"""
import argparse
import subprocess
import sys

import cv2
import numpy as np


def channel_means(path, samples=12):
    """Mean B,G,R over sampled frames of a video, or of a single image."""
    img = cv2.imread(path)
    if img is not None:
        flat = img.reshape(-1, 3)
        return flat.mean(axis=0)
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    if total <= 0:
        cap.release()
        raise SystemExit(f"could not read frames from {path}")
    acc = []
    for i in np.linspace(5, max(5, total - 5), samples).astype(int):
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(i))
        ok, f = cap.read()
        if ok:
            acc.append(f.reshape(-1, 3).mean(axis=0))
    cap.release()
    return np.mean(acc, axis=0)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--plate", required=True, help="still image to animate")
    p.add_argument("--reference", required=True,
                   help="video whose grade the plate should match")
    p.add_argument("--out", required=True)
    p.add_argument("--duration", type=float, required=True, help="seconds")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--height", type=int, default=1920)
    p.add_argument("--push", type=float, default=0.06,
                   help="fraction to zoom in over the clip (0 for a locked-off still)")
    p.add_argument("--lift", type=float, default=1.15,
                   help="brightness relative to the reference (1.0 = exact match)")
    p.add_argument("--run", action="store_true")
    a = p.parse_args()

    ref = channel_means(a.reference)
    plate = channel_means(a.plate)
    target = ref * a.lift
    gains = target / plate
    b, g, r = gains

    ref_lum = float(0.114 * ref[0] + 0.587 * ref[1] + 0.299 * ref[2])
    pl_lum = float(0.114 * plate[0] + 0.587 * plate[1] + 0.299 * plate[2])
    print(f"[make_broll] reference lum {ref_lum:.1f}  R/B {ref[2]/ref[0]:.3f}",
          file=sys.stderr)
    print(f"[make_broll] plate     lum {pl_lum:.1f}  R/B {plate[2]/plate[0]:.3f}",
          file=sys.stderr)
    print(f"[make_broll] gains  R {r:.3f}  G {g:.3f}  B {b:.3f}  (lift {a.lift})",
          file=sys.stderr)
    if max(gains) > 2.5 or min(gains) < 0.25:
        print("[make_broll] WARNING: extreme gain -- the plate is a poor match for "
              "this footage; consider regenerating it rather than grading this hard.",
              file=sys.stderr)

    frames = max(1, int(round(a.duration * a.fps)))
    # Fill the frame first, then push in. zoompan works on the scaled image, so
    # oversample to keep the push from softening detail.
    over = 2
    sw, sh = a.width * over, a.height * over
    zoom = f"1+{a.push}*on/{frames}"
    vf = (
        f"scale={sw}:{sh}:force_original_aspect_ratio=increase,"
        f"crop={sw}:{sh},"
        f"zoompan=z='{zoom}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
        f":d={frames}:s={a.width}x{a.height}:fps={a.fps},"
        f"colorchannelmixer=rr={r:.4f}:gg={g:.4f}:bb={b:.4f},"
        f"format=yuv420p"
    )
    cmd = ["ffmpeg", "-y", "-loop", "1", "-i", a.plate, "-vf", vf,
           "-frames:v", str(frames), "-r", str(a.fps),
           "-c:v", "libx264", "-preset", "slow", "-crf", "16",
           "-pix_fmt", "yuv420p", "-colorspace", "bt709",
           "-color_primaries", "bt709", "-color_trc", "bt709", a.out]
    print(" ".join(f"'{c}'" if " " in c else c for c in cmd))
    if a.run:
        rc = subprocess.run(cmd).returncode
        if rc == 0:
            got = channel_means(a.out)
            got_lum = float(0.114 * got[0] + 0.587 * got[1] + 0.299 * got[2])
            print(f"[make_broll] result    lum {got_lum:.1f}  R/B {got[2]/got[0]:.3f}  "
                  f"(target lum {ref_lum * a.lift:.1f})", file=sys.stderr)
        return rc
    return 0


if __name__ == "__main__":
    sys.exit(main())
