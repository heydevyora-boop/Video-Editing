#!/usr/bin/env python3
"""Measure how wide each caption actually renders, for scripts/place_captions.py.

Why this exists: the placement solver has to know a caption's width *before*
it can decide where the caption goes. Estimating width from the character
count is tempting but wrong by -19%..+15% in practice, because it can't know
which letters a word contains -- "hi ujjain" is mostly narrow stems, dots and
spaces, while "mansions" is mostly wide round letters. That error is large
enough to push a line past the frame edge, which is exactly the "caption gets
cut off" failure this pipeline is supposed to make impossible.

So instead of guessing, we render each caption once through the real Remotion
component with the real font and measure the alpha channel's bounding box.
The result is stored as a ratio to font size, which stays correct if the
solver later shrinks the type to fit.

The measured box deliberately includes the text shadow (alpha > 8), because
the shadow is visible on screen and therefore counts as part of the caption
when deciding whether it fits.

Usage:
    python scripts/measure_captions.py \\
        --remotion <dir with the Captions composition> \\
        --captions edited/<project>/captions.json \\
        --out edited/<project>/caption-metrics.json

Feed the output back in via place_captions.py --metrics. Re-run it whenever
the caption text, tier, font or font size changes -- stale metrics are worse
than none, because the solver will trust them.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

import cv2
import numpy as np

ALPHA_FLOOR = 8  # includes the soft shadow, which is visible and so counts


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--remotion", required=True, help="Remotion project directory")
    p.add_argument("--captions", required=True, help="caption spec (list under 'captions')")
    p.add_argument("--out", required=True)
    p.add_argument("--entry", default="src/index.ts")
    p.add_argument("--composition", default="Captions")
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--height", type=int, default=1920)
    a = p.parse_args()

    spec = json.load(open(a.captions))
    caps = spec["captions"] if isinstance(spec, dict) else spec

    missing = [c["text"] for c in caps if "fontSize" not in c]
    if missing:
        print("ERROR: these captions have no fontSize yet, so there is nothing to\n"
              "measure against. Run place_captions.py once without --metrics to get\n"
              "a first pass, then measure, then re-run it with --metrics:\n  "
              + "\n  ".join(repr(m) for m in missing), file=sys.stderr)
        return 1

    metrics = {}
    with tempfile.TemporaryDirectory() as td:
        for i, c in enumerate(caps):
            # Sample the middle of the caption's life: at the very start it is
            # still mid-entrance (scaled down, partly transparent), which would
            # measure smaller than the caption ever actually appears.
            frame = int(round((c["start"] + c["end"]) / 2 * a.fps))
            png = os.path.join(td, f"c{i}.png")
            r = subprocess.run(
                ["npx", "remotion", "still", a.entry, a.composition, png,
                 f"--frame={frame}", "--image-format=png"],
                cwd=a.remotion, capture_output=True, text=True)
            if not os.path.exists(png):
                print(f"ERROR: Remotion produced no still for {c['text']!r} "
                      f"(frame {frame}).\n{r.stdout[-800:]}\n{r.stderr[-800:]}",
                      file=sys.stderr)
                return 1

            im = cv2.imread(png, cv2.IMREAD_UNCHANGED)
            if im is None or im.shape[2] < 4:
                print(f"ERROR: {png} has no alpha channel. The composition must "
                      f"render on a transparent background.", file=sys.stderr)
                return 1
            ys, xs = np.where(im[:, :, 3] > ALPHA_FLOOR)
            if len(xs) == 0:
                print(f"ERROR: nothing drawn for {c['text']!r} at frame {frame}. "
                      f"Check the caption's start/end against the composition "
                      f"length.", file=sys.stderr)
                return 1

            px = c["fontSize"] * a.height
            metrics[f"{c['tier']}|{c['text']}"] = {
                "widthRatio": round(float(xs.max() - xs.min() + 1) / px, 4),
                "heightRatio": round(float(ys.max() - ys.min() + 1) / px, 4),
            }
            print(f"  {c['text'][:24]:24s} w={xs.max()-xs.min()+1:5d}px  "
                  f"h={ys.max()-ys.min()+1:4d}px")

    json.dump(metrics, open(a.out, "w"), indent=1)
    print(f"\nmeasured {len(metrics)} captions -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
