#!/usr/bin/env python3
"""Analyze and correct the lighting/color mismatch between a generated or
stock plate and the real footage it will sit next to or be composited onto.

What this can actually do, and why
-----------------------------------
There is no GPU relighting model available in this container: no Blender, no
DaVinci Resolve Fusion (neither runs headless without a GPU, and this
container has none -- `torch.cuda.is_available()` is False), and ComfyUI's
`custom_nodes/` holds only the stock example nodes, no IC-Light or other
relighting workflow. So this tool draws an honest line between what it can
fix and what it can only flag:

1. **CORRECT exposure and color temperature.** This is the proven part --
   the same channel-gain-solve `make_broll.py` already uses in production
   (measure mean B/G/R across sampled frames of the reference and of the
   plate, solve the per-channel gain that lands the plate on the reference's
   balance). That logic lives here now (`channel_means`, `solve_gains`) and
   `make_broll.py` imports it, instead of two copies of the same formula
   existing in two files.

2. **ANALYZE, never silently correct, light direction and shadow
   character.** A coarse OpenCV estimate of which side of frame reads
   brighter (the dominant large-scale luminance gradient, after blurring
   away texture) and how hard-edged the shadows are (gradient magnitude in
   the darkest regions). There is no model here that can actually *move* a
   shadow or change which way a highlight falls -- reporting a mismatch is
   the honest output, not pretending to fix it. A large mismatch means
   "this plate needs a different lighting prompt and regeneration," which
   is a creative/generation decision for a human or the background-
   generation skill to act on, not something this script papers over.

Usage
-----
    python scripts/lighting_match.py analyze <reference> <plate>
    python scripts/lighting_match.py grade <reference> <plate>

`analyze` prints exposure, color-temperature (R/B ratio) and light-
direction/shadow-hardness numbers for both inputs and their deltas.
`grade` additionally prints the per-channel ffmpeg `colorchannelmixer` gains
that would bring the plate's exposure/color-temperature onto the
reference's -- the same numbers `make_broll.py --reference ... --plate ...`
computes and applies, exposed standalone for a case that isn't "animate a
still into b-roll" (e.g. checking a composite frame-by-frame, or a plate
that's already a video).

<reference> and <plate> can each be a video (sampled across frames) or a
still image.
"""
import sys
import argparse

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


def solve_gains(reference_means, plate_means, lift=1.0):
    """Per-channel (B,G,R) gain that lands plate_means on reference_means*lift."""
    target = reference_means * lift
    return target / plate_means


def luminance(bgr_means):
    b, g, r = bgr_means
    return float(0.114 * b + 0.587 * g + 0.299 * r)


def read_one_frame(path):
    """A representative BGR frame: the still itself, or a middle frame of a video."""
    img = cv2.imread(path)
    if img is not None:
        return img
    cap = cv2.VideoCapture(path)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, total // 2))
    ok, f = cap.read()
    cap.release()
    if not ok:
        raise SystemExit(f"could not read a frame from {path}")
    return f


def light_direction(frame):
    """Coarse large-scale light-direction estimate.

    Blur away texture/edges so only the broad shading gradient survives,
    then take the average Sobel gradient vector of that blurred luminance.
    The gradient points from dark toward bright, i.e. toward the lit side.
    `strength` is that vector's magnitude relative to overall contrast --
    near 0 means the lighting is diffuse/ambient with no dominant
    direction (don't trust an angle reading when strength is low);
    `angle_deg` is degrees from frame-right, counterclockwise (0=right,
    90=top, 180=left, 270=bottom), matching standard atan2 convention
    with y flipped for image coordinates.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    h, w = gray.shape
    k = max(31, (min(h, w) // 6) | 1)  # odd kernel, scales with frame size
    blurred = cv2.GaussianBlur(gray, (k, k), 0)
    gx = cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=5)
    gy = cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=5)
    mean_gx, mean_gy = float(gx.mean()), float(gy.mean())
    angle_deg = float(np.degrees(np.arctan2(-mean_gy, mean_gx))) % 360
    strength = float(np.hypot(mean_gx, mean_gy) / (gray.std() + 1e-6))
    return angle_deg, strength


def shadow_hardness(frame, dark_percentile=25):
    """Gradient magnitude in the darkest `dark_percentile`% of pixels.

    Hard, sharp-edged shadows have a steep brightness falloff at their
    boundary (high gradient magnitude); soft shadows fall off gradually
    (low gradient magnitude). Normalized by the frame's overall gradient
    level so this reads as "shadows relative to this image's own texture,"
    not an absolute unit comparable across wildly different content.
    """
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    threshold = np.percentile(gray, dark_percentile)
    dark_mask = gray <= threshold
    if not dark_mask.any():
        return 0.0
    return float(mag[dark_mask].mean() / (mag.mean() + 1e-6))


def angle_diff(a, b):
    """Smallest difference between two angles in degrees, 0-180."""
    d = abs(a - b) % 360
    return d if d <= 180 else 360 - d


def describe_angle(angle_deg):
    dirs = ["right", "upper-right", "top", "upper-left", "left",
            "lower-left", "bottom", "lower-right"]
    return dirs[round(angle_deg / 45) % 8]


def analyze_one(path, label):
    means = channel_means(path)
    frame = read_one_frame(path)
    lum = luminance(means)
    rb = float(means[2] / means[0])
    angle, strength = light_direction(frame)
    hardness = shadow_hardness(frame)
    print(f"[{label}] luminance {lum:6.1f}   R/B {rb:.3f}   "
          f"lit-from {describe_angle(angle):>11s} ({angle:5.1f} deg, "
          f"directional strength {strength:.3f})   shadow hardness {hardness:.3f}")
    return {"means": means, "lum": lum, "rb": rb, "angle": angle,
            "strength": strength, "hardness": hardness}


def cmd_analyze(ref_path, plate_path):
    ref = analyze_one(ref_path, "reference")
    plate = analyze_one(plate_path, "plate   ")
    print()
    print(f"luminance delta       {plate['lum'] - ref['lum']:+.1f}")
    print(f"R/B delta             {plate['rb'] - ref['rb']:+.3f}")
    dir_mismatch = angle_diff(ref["angle"], plate["angle"])
    print(f"light-direction delta {dir_mismatch:.1f} deg", end="")
    if min(ref["strength"], plate["strength"]) < 0.15:
        print("  (low confidence -- one side has no clear dominant direction)")
    elif dir_mismatch > 90:
        print("  -- LARGE mismatch: lit from roughly opposite sides. "
              "Correcting exposure/color won't fix this; regenerate the "
              "plate with a matching lighting direction in the prompt.")
    else:
        print()
    hardness_ratio = plate["hardness"] / (ref["hardness"] + 1e-6)
    print(f"shadow-hardness ratio {hardness_ratio:.2f}x "
          f"({'plate shadows harder-edged' if hardness_ratio > 1.3 else 'plate shadows softer' if hardness_ratio < 0.7 else 'comparable'})")


def cmd_grade(ref_path, plate_path):
    ref = analyze_one(ref_path, "reference")
    plate = analyze_one(plate_path, "plate   ")
    gains = solve_gains(ref["means"], plate["means"])
    b, g, r = gains
    print()
    print(f"ffmpeg gains to match reference exposure/color:  "
          f"colorchannelmixer=rr={r:.4f}:gg={g:.4f}:bb={b:.4f}")
    if max(gains) > 2.5 or min(gains) < 0.25:
        print("WARNING: extreme gain -- the plate is a poor match for this "
              "footage; consider regenerating it rather than grading this hard.")
    dir_mismatch = angle_diff(ref["angle"], plate["angle"])
    if dir_mismatch > 90 and min(ref["strength"], plate["strength"]) >= 0.15:
        print(f"NOTE: light-direction mismatch is {dir_mismatch:.1f} deg -- "
              "these gains fix exposure/color only, not which way the light "
              "falls. Run 'analyze' for the full picture before using this plate.")


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("analyze", "grade"):
        sp = sub.add_parser(name)
        sp.add_argument("reference")
        sp.add_argument("plate")
    a = p.parse_args()
    if a.cmd == "analyze":
        cmd_analyze(a.reference, a.plate)
    else:
        cmd_grade(a.reference, a.plate)


if __name__ == "__main__":
    sys.exit(main())
