#!/usr/bin/env python3
"""Track the speaker's face through a cut video, for caption placement.

Caption placement is only as trustworthy as its idea of where the face is, so
this records a box per frame rather than one box for the whole video. Punch-ins
and cuts move the face substantially between shots, and a caption placed from a
single sampled frame will sit on the face two seconds later.

Two details that matter:

- **Gaps are filled, not ignored.** YuNet misses a frame here and there (a hand
  crossing the face, motion blur). A missed frame must not read as "no face
  here, safe to put text" -- that is precisely the frame where text lands on a
  face. Short gaps are bridged from the neighbouring detections, and frames in
  a long gap are marked `interpolated: false, face: null` so the caller can
  decide.
- **Boxes are padded upward.** The detector returns a tight box around the
  features; hair, forehead and chin sit outside it. The pad is applied before
  anything downstream reasons about clearance.

Output: {"frames": [{"n": int, "face": [x,y,w,h] | null, "detected": bool}, ...]}
with coordinates normalised to 0..1 so they survive a resolution change.
"""
import argparse
import json
import sys

import cv2
import numpy as np


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--video", required=True)
    p.add_argument("--model", required=True, help="YuNet .onnx")
    p.add_argument("--out", required=True)
    p.add_argument("--conf", type=float, default=0.6)
    p.add_argument("--pad", type=float, default=0.35,
                   help="grow the box by this fraction of its height (hair/chin)")
    p.add_argument("--max-gap", type=int, default=12,
                   help="bridge detection gaps up to this many frames")
    a = p.parse_args()

    cap = cv2.VideoCapture(a.video)
    W = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    H = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    det = cv2.FaceDetectorYN.create(a.model, "", (W, H), a.conf, 0.3, 5000)

    raw = []
    n = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        _, faces = det.detect(fr)
        box = None
        if faces is not None and len(faces):
            f = max(faces, key=lambda r: r[2] * r[3])  # largest face
            x, y, w, h = f[:4]
            pad = h * a.pad
            x0 = max(0.0, x - pad * 0.45)
            y0 = max(0.0, y - pad)           # more above: hair and forehead
            x1 = min(float(W), x + w + pad * 0.45)
            y1 = min(float(H), y + h + pad * 0.6)
            # YuNet returns float32; json cannot serialise numpy scalars.
            box = [float(x0 / W), float(y0 / H),
                   float((x1 - x0) / W), float((y1 - y0) / H)]
        raw.append(box)
        n += 1
    cap.release()

    detected = sum(1 for b in raw if b is not None)
    print(f"[facetrack] {n} frames, face detected on {detected} "
          f"({100*detected/max(n,1):.1f}%)", file=sys.stderr)

    # Bridge short gaps. A gap longer than --max-gap is almost always a genuine
    # cutaway with no person in it, so leave it null rather than inventing a face.
    out = []
    for i, b in enumerate(raw):
        if b is not None:
            out.append({"n": i, "face": [round(v, 5) for v in b], "detected": True})
            continue
        prev = next((j for j in range(i - 1, -1, -1) if raw[j] is not None), None)
        nxt = next((j for j in range(i + 1, len(raw)) if raw[j] is not None), None)
        if prev is not None and nxt is not None and (nxt - prev) <= a.max_gap:
            t = (i - prev) / (nxt - prev)
            blend = [raw[prev][k] + t * (raw[nxt][k] - raw[prev][k]) for k in range(4)]
            out.append({"n": i, "face": [round(v, 5) for v in blend], "detected": False})
        else:
            out.append({"n": i, "face": None, "detected": False})

    bridged = sum(1 for f in out if f["face"] and not f["detected"])
    nofaces = sum(1 for f in out if f["face"] is None)
    print(f"[facetrack] bridged {bridged} gap frames; {nofaces} frames have no face "
          f"(cutaways)", file=sys.stderr)
    json.dump({"width": W, "height": H, "frames": out}, open(a.out, "w"))
    print(f"[facetrack] -> {a.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
