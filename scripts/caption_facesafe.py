#!/usr/bin/env python3
"""Prove that no caption pixel lands on the subject's head, on every frame.

For captions composited IN FRONT of the subject. (For captions composited
BEHIND, use scripts/text_facesafe.py, which diffs two lossless renders --
there the subject covers the text, so overlap is the intended effect and the
question is whether any text leaks through.)

This reads the caption layer's own alpha channel, which is exactly what gets
drawn, rather than inferring text position from the edit plan. The plan is
what we asked for; the alpha is what happened. Those have already differed
once on this pipeline -- a placement solver that seeked through the matte
cleared positions that were not clear, and seven frames shipped with text
across the subject's face while every plan-level check said PASS.

The head region is the union of:
  * the topmost `--head-frac` of the subject's vertical extent in the matte,
    across the subject's width on those rows; and
  * the detected face box from scripts/facetrack.py, when there is one.

Both, because the matte alone cannot tell head from shoulder and the detector
both misses frames and fires on architectural detail during cutaways.

Everything is read sequentially. Seeking into a compressed stream lands on the
wrong frame and will invent failures or, worse, hide them.

Usage:
    python scripts/caption_facesafe.py \\
        --captions <caption layer .mov with alpha> \\
        --matte <alpha matte of the subject> \\
        --facetrack <facetrack.json> \\
        --report qc-reports/<id>-facesafe.json
"""
import argparse
import json
import subprocess
import sys

import cv2
import numpy as np

ALPHA_FLOOR = 8   # includes the soft shadow, which is visible on screen
MATTE_FLOOR = 24  # above this the matte is meaningfully opaque


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--captions", required=True, help="caption layer with alpha")
    p.add_argument("--matte", required=True)
    p.add_argument("--facetrack")
    p.add_argument("--head-frac", type=float, default=0.24)
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--height", type=int, default=1920)
    p.add_argument("--report")
    a = p.parse_args()
    W, H = a.width, a.height

    faces = {}
    if a.facetrack:
        for fr in json.load(open(a.facetrack))["frames"]:
            if fr["face"]:
                faces[fr["n"]] = fr["face"]

    cm = cv2.VideoCapture(a.matte)
    # OpenCV drops the alpha channel, so pipe raw RGBA out of ffmpeg instead.
    pr = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", a.captions, "-f", "rawvideo",
         "-pix_fmt", "rgba", "-"], stdout=subprocess.PIPE)

    n = 0
    offending = []
    worst = (0, -1)
    caption_px = 0
    try:
        while True:
            okm, mf = cm.read()
            buf = pr.stdout.read(W * H * 4)
            if not okm or len(buf) < W * H * 4:
                break
            alpha = np.frombuffer(buf, dtype=np.uint8).reshape(H, W, 4)[:, :, 3]
            cap = alpha > ALPHA_FLOOR
            caption_px += int(cap.sum())

            head = np.zeros((H, W), dtype=bool)
            sub = cv2.cvtColor(mf, cv2.COLOR_BGR2GRAY) > MATTE_FLOOR
            rows = np.where(sub.any(axis=1))[0]
            if len(rows):
                top, bot = int(rows[0]), int(rows[-1])
                hb = int(top + (bot - top) * a.head_frac)
                head[top:hb + 1, :] = sub[top:hb + 1, :]
            f = faces.get(n)
            if f:
                head[max(0, int(f[1] * H)):min(H, int((f[1] + f[3]) * H)),
                     max(0, int(f[0] * W)):min(W, int((f[0] + f[2]) * W))] = True

            ov = int((cap & head).sum())
            if ov:
                offending.append({"frame": n, "pixels": ov})
                if ov > worst[0]:
                    worst = (ov, n)
            n += 1
    finally:
        cm.release()
        pr.stdout.close()
        pr.wait()

    ok = not offending
    out = {
        "frames_checked": n,
        "caption_pixels_drawn": caption_px,
        "frames_with_overlap": len(offending),
        "worst_overlap_pixels": worst[0],
        "worst_overlap_frame": worst[1],
        "offending": offending[:50],
        "pass": ok,
    }
    print(f"frames checked       : {n}")
    print(f"caption pixels drawn : {caption_px:,}")
    print(f"frames with overlap  : {len(offending)}")
    print(f"worst overlap        : {worst[0]} px (frame {worst[1]})")
    print("\nRESULT: " + ("PASS - no caption pixel touches the head on any frame"
                          if ok else
                          f"FAIL - {len(offending)} frame(s) draw text on his head"))
    if a.report:
        json.dump(out, open(a.report, "w"), indent=1)
        print(f"report -> {a.report}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
