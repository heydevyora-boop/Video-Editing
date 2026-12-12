#!/usr/bin/env python3
"""Prove that no caption pixel reaches the subject, by measurement.

The text-behind-subject technique lets large typography sit in the middle of
frame because the matted subject is drawn back on top of it. That makes the
face-safety guarantee a property of the *composite*, not of where the text was
placed -- so it has to be verified on the rendered result, not on the plan.

Method
------
Render the same composite twice, identical in every respect except that one has
the caption layer blanked (`composite_text_behind.py --no-captions`). Both must
be LOSSLESS (FFV1/yuv444p); comparing two H.264 encodes measures the encoder,
not the captions, and will produce false alarms. Then diff the two inside the
subject's interior. Any real difference there is a caption pixel on the subject.

The matte is eroded before testing so the antialiased silhouette edge -- which
legitimately blends caption and subject, and is what makes the effect look
natural rather than cut-out -- is excluded.

Tolerance
---------
A difference of a few LSB survives even with alpha fully opaque, because
`overlay` round-trips through RGB and back. Measured on a clean composite this
is <= 2/255. Caption text actually touching skin measures ~170/255 -- two orders
of magnitude larger -- so a tolerance of 4/255 separates them with enormous
margin and is not a way of excusing visible text.
"""
import argparse
import json
import sys

import cv2
import numpy as np

ROUNDING_TOLERANCE = 4  # /255; see module docstring


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--text", required=True, help="lossless composite WITH captions")
    p.add_argument("--no-text", required=True, dest="notext",
                   help="lossless composite with the caption layer blanked")
    p.add_argument("--matte", required=True, help="subject matte used in the composite")
    p.add_argument("--erode", type=int, default=9,
                   help="kernel size used to step inside the silhouette edge")
    p.add_argument("--tolerance", type=int, default=ROUNDING_TOLERANCE)
    p.add_argument("--json", help="write the report here")
    a = p.parse_args()

    caps = [cv2.VideoCapture(x) for x in (a.text, a.notext, a.matte)]
    kernel = np.ones((a.erode, a.erode), np.uint8)

    frames = total_px = max_diff = 0
    sum_diff = 0.0
    worst_frame = -1
    offenders = []

    while True:
        reads = [c.read() for c in caps]
        if not all(ok for ok, _ in reads):
            break
        f1, f2, fm = (f for _, f in reads)
        m = cv2.cvtColor(fm, cv2.COLOR_BGR2GRAY)
        interior = cv2.erode((m > 250).astype(np.uint8), kernel, 1).astype(bool)
        if interior.any():
            vals = cv2.absdiff(f1, f2).max(axis=2)[interior]
            total_px += vals.size
            sum_diff += float(vals.sum())
            fmax = int(vals.max())
            if fmax > max_diff:
                max_diff, worst_frame = fmax, frames
            over = int((vals > a.tolerance).sum())
            if over:
                offenders.append({"frame": frames, "pixels": over, "max": fmax})
        frames += 1

    for c in caps:
        c.release()

    if frames == 0:
        print("ERROR: no frames read -- check the input paths", file=sys.stderr)
        return 2

    passed = not offenders
    report = {
        "frames_compared": frames,
        "subject_interior_px": total_px,
        "mean_difference": round(sum_diff / total_px, 6) if total_px else 0,
        "max_difference": max_diff,
        "worst_frame": worst_frame,
        "tolerance": a.tolerance,
        "offending_frames": offenders[:50],
        "offending_frame_count": len(offenders),
        "passed": passed,
    }

    print(f"frames compared     : {frames}")
    print(f"subject-interior px : {total_px:,}")
    print(f"mean difference     : {report['mean_difference']:.6f} / 255")
    print(f"max  difference     : {max_diff} / 255   (worst frame {worst_frame})")
    print(f"tolerance           : {a.tolerance} / 255 (RGB round-trip rounding)")
    print()
    if passed:
        print(f"PASS - no caption pixel reaches the subject "
              f"(max {max_diff}/255 is below the {a.tolerance}/255 rounding floor)")
    else:
        print(f"FAIL - {len(offenders)} frame(s) carry caption pixels on the subject")
        for o in offenders[:10]:
            print(f"   frame {o['frame']:5d}  {o['pixels']:6d} px  max {o['max']}/255")

    if a.json:
        with open(a.json, "w") as fh:
            json.dump(report, fh, indent=2)
        print(f"\nreport -> {a.json}")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
