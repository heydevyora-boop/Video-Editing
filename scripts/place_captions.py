#!/usr/bin/env python3
"""Decide where each caption goes by measuring the frame, not by eye.

The failure this exists to prevent: a caption centred in frame sits exactly
where the speaker's head is. With text composited behind the subject the word
is then cut in half -- "ujjain" renders as "u__ain" -- which looks like a bug
rather than a depth effect. Centring every caption in the same band also makes
the whole video feel static.

So for each caption this:

1. Takes the union of the subject mask across every frame the caption is on
   screen. Union, not a single frame -- the speaker gestures and leans, and a
   position that is clear on the first frame can be covered by the last.
2. Estimates the caption's box from its font size and text.
3. Scores every candidate anchor on a grid, rejecting any that collides with
   the subject (plus a margin) or leaves the title-safe area.
4. Among the survivors prefers positions far from the previous caption, so
   consecutive captions move around the frame instead of stacking in one spot.

Width is estimated from a character count only as a fallback before a first
measurement exists; prefer feeding real glyph widths in via --metrics (see
scripts/measure_captions.py). Either way, the placement this script chooses is
verified against the actual rendered caption layer by
scripts/caption_facesafe.py -- an estimate is fine for choosing a position but
must never be the last word on whether a word is covered.
"""
import argparse
import json
import os
import sys

import cv2
import numpy as np

# Inter ExtraBold, lowercase: measured mean advance as a fraction of font size.
# Verified against the rendered layer rather than trusted blindly.
# Extra width reserved beyond the measured glyph box, as a fraction.
EDGE_SAFETY = 1.02

CHAR_W = {"hero": 0.52, "mid": 0.53, "small": 0.55}
SIZE = {"hero": 0.082, "mid": 0.050, "small": 0.026}


def head_rects(matte_path, faces, head_frac, H, W):
    """Per-frame forbidden rectangles, built in ONE sequential pass.

    Captions render in FRONT of the subject, so the thing to avoid is the face,
    not the whole body -- his torso fills the bottom of frame, and treating that
    as forbidden leaves only a thin strip above his head, which is what made
    every caption stack in the same place.

    The head region is taken from the matte, not from the face detector: the
    matte is a verified per-frame silhouette, while YuNet misses frames and
    also fires on architectural detail in the cutaways. Detected face boxes are
    unioned in as well, so a frame where the two disagree is covered by
    whichever is larger.

    This reads the matte straight through rather than seeking to each caption's
    range. An earlier version seeked with CAP_PROP_POS_FRAMES and silently
    landed on the wrong frames, so the solver cleared positions that were not
    actually clear and seven frames of the render had text across his face.
    Seeking into a compressed stream is not reliable; one pass is also faster
    than one seek per caption.

    Each frame's region is at most two rectangles (the head band from the matte,
    and the detected face box), so we keep rectangles rather than masks -- 617
    full-frame boolean masks would be over a gigabyte.
    """
    cap = cv2.VideoCapture(matte_path)
    rects = []
    n = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        r = []
        g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY) > 40
        if g.any():                       # empty => cutaway frame, nobody there
            rows = np.where(g.any(axis=1))[0]
            top = int(rows[0])
            bot = min(H, top + int(head_frac * H))
            strip = g[top:bot]
            if strip.any():
                cols = np.where(strip.any(axis=0))[0]
                r.append((top, bot, int(cols[0]), int(cols[-1]) + 1))
        f = faces.get(n)
        if f:
            r.append((max(0, int(f[1] * H)), min(H, int((f[1] + f[3]) * H)),
                      max(0, int(f[0] * W)), min(W, int((f[0] + f[2]) * W))))
        rects.append(r)
        n += 1
    cap.release()
    return rects


def forbidden_union(rects, f0, f1, H, W):
    """Union of the forbidden rectangles over frames [f0, f1]."""
    acc = np.zeros((H, W), dtype=bool)
    any_rect = False
    for i in range(f0, min(f1, len(rects) - 1) + 1):
        for (y0, y1, x0, x1) in rects[i]:
            acc[y0:y1, x0:x1] = True
            any_rect = True
    return acc if any_rect else None

def measure(c, H, metrics, maxw):
    """Return (fontSize, width, height) in pixels for one caption.

    Shared by the zone-search pass and the anchor pass below, so a lead word
    anchored to a hero is sized by the exact same rule as everything else.
    """
    tier = c["tier"]
    fs = SIZE[tier] * H
    # Prefer a measured glyph width over a character-count estimate. The
    # estimate is off by -19%..+15% depending on which letters a word happens
    # to contain ("hi ujjain" is mostly narrow stems and spaces; "mansions" is
    # mostly wide round letters), and that error is enough to push a caption
    # past the frame edge. scripts/measure_captions.py renders each line and
    # measures its real alpha bounding box; the ratio is to font size, so it
    # stays valid when we shrink the type below.
    key = f"{tier}|{c['text']}"
    met = metrics.get(key)
    wr = met["widthRatio"] if met else len(c["text"]) * CHAR_W[tier]
    hr = met["heightRatio"] if met else 1.18
    # Reserve a little more room than we measured. The measurement is of an
    # anti-aliased edge, so the last column of faint shadow pixels can land a
    # pixel or two outside the box the solver planned; without this a
    # right-aligned line sits exactly on the title-safe edge and spills.
    tw = wr * fs * EDGE_SAFETY
    # Shrink to fit the title-safe width. A word running past the frame edge
    # is "cut" just as surely as one hidden behind a head, and the renderer
    # applies the same clamp, so the solver has to plan against the size the
    # caption will actually be.
    if tw > maxw:
        fs *= maxw / tw
        tw = maxw
    th = hr * fs
    return fs, tw, th


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--captions", required=True, help="caption spec in, with text+timing")
    p.add_argument("--matte", required=True)
    p.add_argument("--facetrack", help="scripts/facetrack.py output, unioned with the matte")
    p.add_argument("--head-frac", type=float, default=0.24,
                   help="head height as a fraction of frame height")
    p.add_argument("--metrics", help="scripts/measure_captions.py output: real glyph widths")
    p.add_argument("--out", required=True)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--height", type=int, default=1920)
    p.add_argument("--pad", type=float, default=0.022,
                   help="clearance from the subject, as a fraction of height")
    a = p.parse_args()

    spec = json.load(open(a.captions))
    caps = spec["captions"]
    W, H = a.width, a.height
    pad_px = int(a.pad * H)

    # Title-safe box. Text outside this risks being clipped by the player or
    # sitting under the platform's own UI.
    X0, X1 = 0.055 * W, 0.945 * W
    Y0, Y1 = 0.105 * H, 0.835 * H

    metrics = {}
    if a.metrics and os.path.exists(a.metrics):
        metrics = json.load(open(a.metrics))

    faces = {}
    if a.facetrack:
        for fr in json.load(open(a.facetrack))["frames"]:
            if fr["face"]:
                faces[fr["n"]] = fr["face"]

    rects = head_rects(a.matte, faces, a.head_frac, H, W)
    print(f"  read {len(rects)} matte frames sequentially")

    # Zones give the edit a designed rhythm. Letting the solver simply maximise
    # distance from the previous caption produces real variety but it thrashes --
    # top, bottom, top, bottom twice a second, which reads as a glitch rather
    # than a choice. So the spec names a zone per caption and the solver's job
    # is to find clear space inside it, falling back to the nearest other zone
    # (and saying so) only when the preferred one is blocked.
    ZONES = {"top":   (0.125, 0.205),
             "upper": (0.215, 0.350),
             "mid":   (0.470, 0.620),
             "lower": (0.640, 0.775)}
    ZONE_ORDER = ["top", "upper", "mid", "lower"]
    aligns = ["left", "center", "right"]

    prev = None
    placed = []
    for c in caps:
        f0 = int(round(c["start"] * a.fps))
        f1 = int(round(c["end"] * a.fps)) - 1
        tier = c["tier"]
        fs, tw, th = measure(c, H, metrics, X1 - X0)

        union = forbidden_union(rects, f0, max(f0, f1), H, W)
        has_subject = union is not None and union.any()

        want = c.get("zone", "top")
        order = [want] + [z for z in ZONE_ORDER if z != want]
        best = None
        used_zone = None
        for zone in order:
            lo, hi = ZONES[zone]
            for yf in np.arange(lo, hi + 1e-9, 0.01):
                cy = yf * H
                top, bot = cy - th / 2, cy + th / 2
                if top < Y0 or bot > Y1:
                    continue
                for align in aligns:
                    if align == "left":
                        x0 = X0
                    elif align == "right":
                        x0 = X1 - tw
                    else:
                        x0 = (W - tw) / 2
                    x1 = x0 + tw
                    if x0 < X0 - 1 or x1 > X1 + 1:
                        continue

                    if has_subject:
                        yy0 = max(0, int(top) - pad_px); yy1 = min(H, int(bot) + pad_px)
                        xx0 = max(0, int(x0) - pad_px); xx1 = min(W, int(x1) + pad_px)
                        box = union[yy0:yy1, xx0:xx1]
                        if box.size and box.any():
                            continue  # any head pixel in the box -> reject outright

                    cxn = (x0 + x1) / 2 / W
                    cyn = cy / H
                    # Within the zone, sit near its middle and keep a little
                    # distance from the previous caption so it visibly moves.
                    mid = (lo + hi) / 2
                    move = 0.0 if prev is None else abs(cxn - prev[0])
                    score = -abs(cyn - mid) * 2.0 + min(move, 0.25)
                    if best is None or score > best[0]:
                        best = (score, cxn, cyn, align)
                        used_zone = zone
            if best is not None:
                break

        if best is None:
            print(f"ERROR: nowhere clear for {c['text']!r} ({c['start']}-{c['end']}s) "
                  f"in any zone. Shorten the text, drop a tier, or cut away here.",
                  file=sys.stderr)
            return 1

        _, cxn, cyn, align = best
        c["x"] = round(cxn, 4)
        c["y"] = round(cyn, 4)
        c["align"] = align
        c["fontSize"] = round(fs / H, 5)
        c["zoneUsed"] = used_zone
        c["hasSubject"] = bool(has_subject)
        prev = (cxn, cyn)
        placed.append(c)
        moved = "" if used_zone == want else f"  (wanted {want}, moved to {used_zone})"
        print(f"  {c['start']:6.2f}-{c['end']:6.2f} {tier:5s} {align:6s} "
              f"x={cxn:.3f} y={cyn:.3f} {used_zone:5s} "
              f"{'head' if has_subject else 'clear'}  {c['text']}{moved}")

    # Second pass: pull an "anchorTo" caption directly against the hero word
    # it introduces. styles/barsol-media.md's own setup-phrase rule is "sits
    # just above or below the hero word" -- that only works once the hero's
    # final position is known, which is why this has to be a second pass
    # rather than something the zone search does inline. If neither side is
    # clear (title-safe, and clear of THIS caption's own head region -- it
    # runs at a different time than the hero and can have a different frame
    # range to avoid), the caption keeps the zone-search placement above,
    # which is already safe, just not visually tied to its hero.
    by_text = {c["text"]: c for c in placed}
    for c in placed:
        target_text = c.get("anchorTo")
        if not target_text:
            continue
        hero = by_text.get(target_text)
        if hero is None:
            print(f"  WARNING: {c['text']!r} anchors to {target_text!r}, "
                  f"which isn't in this caption set -- keeping its zone placement.",
                  file=sys.stderr)
            continue

        fs, tw, th = measure(c, H, metrics, X1 - X0)
        hero_fs, _, hero_th = measure(hero, H, metrics, X1 - X0)
        hero_cx = hero["x"] * W
        hero_cy = hero["y"] * H
        gap = hero_th / 2 + th / 2 + 0.016 * H

        f0 = int(round(c["start"] * a.fps))
        f1 = int(round(c["end"] * a.fps)) - 1
        union = forbidden_union(rects, f0, max(f0, f1), H, W)

        cx = min(max(hero_cx, X0 + tw / 2), X1 - tw / 2)
        x0, x1 = cx - tw / 2, cx + tw / 2
        placed_anchor = False
        for cy in (hero_cy - gap, hero_cy + gap):
            top, bot = cy - th / 2, cy + th / 2
            if top < Y0 or bot > Y1:
                continue
            if union is not None:
                yy0 = max(0, int(top) - pad_px); yy1 = min(H, int(bot) + pad_px)
                xx0 = max(0, int(x0) - pad_px); xx1 = min(W, int(x1) + pad_px)
                box = union[yy0:yy1, xx0:xx1]
                if box.size and box.any():
                    continue
            c["x"] = round(cx / W, 4)
            c["y"] = round(cy / H, 4)
            c["align"] = "center"
            c["fontSize"] = round(fs / H, 5)
            c["anchored"] = True
            placed_anchor = True
            side = "above" if cy < hero_cy else "below"
            print(f"  anchored {c['text']!r} {side} {target_text!r} "
                  f"at x={cx/W:.3f} y={cy/H:.3f}")
            break
        if not placed_anchor:
            c["anchored"] = False
            print(f"  {c['text']!r} could not anchor to {target_text!r} "
                  f"(blocked both sides) -- kept its zone placement", file=sys.stderr)

    spec["captions"] = placed
    json.dump(spec, open(a.out, "w"), indent=1)
    print(f"\nplaced {len(placed)} captions -> {a.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
