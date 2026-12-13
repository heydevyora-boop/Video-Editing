#!/usr/bin/env python3
"""
Measure per-frame global camera translation against a reference frame.

Why this exists
---------------
A "locked-off" tripod shot usually isn't. Measured on real footage in this
repo (a seated interview that looks perfectly still), the camera drifts
about 17px horizontally and 19px vertically over 21 seconds. Nobody notices
that in the original, because everything in frame drifts together.

It stops being invisible the moment you composite. Paste a perfectly static
generated background behind a foreground that drifts 19px and the subject
appears to swim against their own backdrop -- a small, constant wrongness
that reads as "fake" without the viewer being able to say why. The fix is
not to stabilise the footage (that crops it and throws away the real camera
feel); it is to move the background by the same amount, so the whole
composite shares one camera.

The same track lets a mask measured on one frame be reused on every other
frame: for translation-only motion, warping the mask by this offset is
exact, which is far cheaper than per-frame segmentation of rigid objects.

How it measures
---------------
Phase correlation over a whole frame is unreliable here -- wind-blown
foliage and the moving subject both inject motion that isn't the camera's.
So this takes an explicit ROI that should contain only rigid scene
(a wall, furniture, the floor) and runs ECC translation alignment on it.
ECC returns a correlation coefficient per frame; a frame whose ecc drops
below --min-ecc is reported rather than silently trusted, because a bad
alignment that is quietly accepted will warp the background wrongly for
that frame and show up as a one-frame jump.

Usage
-----
    python scripts/camera_track.py <video> <out.json>
        --roi X0,Y0,X1,Y1       fractions of frame, rigid content only
        [--anchor 0] [--scale 0.5] [--min-ecc 0.80] [--smooth 5]

Output: {"anchor": int, "frames": [{"n", "dx", "dy", "ecc"}, ...]}
dx/dy are in pixels at full resolution: the offset to apply to the ANCHOR
frame's content to land where it sits in frame n.
"""
import argparse
import json

import cv2
import numpy as np


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("out")
    ap.add_argument("--roi", required=True,
                    help="x0,y0,x1,y1 as fractions, rigid scene only (no subject, no foliage)")
    ap.add_argument("--anchor", type=int, default=0)
    ap.add_argument("--scale", type=float, default=0.5,
                    help="downscale for the match; offsets are reported full-res")
    ap.add_argument("--min-ecc", type=float, default=0.80)
    ap.add_argument("--smooth", type=int, default=5,
                    help="moving-average window over the track (0 = off)")
    a = ap.parse_args()

    x0, y0, x1, y1 = [float(v) for v in a.roi.split(",")]

    cap = cv2.VideoCapture(a.video)
    grays = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        g = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY)
        H, W = g.shape
        roi = g[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)]
        if a.scale != 1.0:
            roi = cv2.resize(roi, (int(roi.shape[1] * a.scale), int(roi.shape[0] * a.scale)))
        grays.append(roi.astype(np.float32))
    cap.release()

    ref = grays[a.anchor]
    crit = (cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 100, 1e-5)
    out = []
    low = []
    prev = np.eye(2, 3, dtype=np.float32)
    for n, g in enumerate(grays):
        if n == a.anchor:
            out.append({"n": n, "dx": 0.0, "dy": 0.0, "ecc": 1.0})
            continue
        w = prev.copy()          # seed from the previous frame: drift is gradual
        try:
            cc, w = cv2.findTransformECC(ref, g, w, cv2.MOTION_TRANSLATION, crit, None, 5)
        except cv2.error:
            cc, w = 0.0, prev.copy()
            low.append(n)
        if cc < a.min_ecc:
            low.append(n)
        prev = w
        out.append({"n": n, "dx": float(w[0, 2] / a.scale),
                    "dy": float(w[1, 2] / a.scale), "ecc": float(cc)})

    out.sort(key=lambda r: r["n"])
    if a.smooth and a.smooth > 1:
        k = a.smooth
        dx = np.array([r["dx"] for r in out])
        dy = np.array([r["dy"] for r in out])
        pad = k // 2
        for arr, key in ((dx, "dx"), (dy, "dy")):
            sm = np.convolve(np.pad(arr, pad, mode="edge"), np.ones(k) / k, mode="valid")
            for r, v in zip(out, sm):
                r[key] = float(v)

    json.dump({"anchor": a.anchor, "roi": [x0, y0, x1, y1], "frames": out},
              open(a.out, "w"), indent=1)

    dx = np.array([r["dx"] for r in out])
    dy = np.array([r["dy"] for r in out])
    ecc = np.array([r["ecc"] for r in out])
    print(f"{len(out)} frames, anchor {a.anchor}")
    print(f"  dx  {dx.min():+.2f} .. {dx.max():+.2f} px   (range {dx.max()-dx.min():.1f})")
    print(f"  dy  {dy.min():+.2f} .. {dy.max():+.2f} px   (range {dy.max()-dy.min():.1f})")
    print(f"  ecc mean {ecc.mean():.4f}  min {ecc.min():.4f}")
    if low:
        print(f"  !! {len(low)} frames below --min-ecc {a.min_ecc}: {low[:12]}")
    else:
        print(f"  all frames aligned above --min-ecc {a.min_ecc}")


if __name__ == "__main__":
    main()
