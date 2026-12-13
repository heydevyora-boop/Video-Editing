#!/usr/bin/env python3
"""
Composite a matted subject and its real props onto a generated background.

Layer order, and why it is this order
-------------------------------------
    background   (generated, moved to match the real camera)
    props        (chair / table / the product on it -- REAL pixels from the plate)
    subject      (RVM foreground colour through RVM alpha)

The props layer exists because matting a person out of a seated interview and
dropping them on a new backdrop leaves them sitting on nothing. Their chair,
the side table and the product standing on it are part of the shot; deleting
them is not "replacing the background", it is losing content. They are rigid
and the camera only translates, so one mask measured on an anchor frame and
shifted per frame is geometrically exact and far cheaper than segmenting them
every frame.

Drawing the subject LAST is what makes the props layer safe: wherever the
props mask overreaches into the person, the person's own alpha paints over it,
so the mask only has to be right about background-vs-prop, never about
prop-vs-person.

Three things that make it read as one photograph rather than a cut-out
----------------------------------------------------------------------
1. **The background moves with the camera.** A real "locked-off" tripod still
   drifts; measured here, ~18px x and ~21px y over 21s. A static backdrop
   behind a drifting foreground makes the subject appear to swim. The drift is
   applied to the background at a fraction of full strength (--parallax), so
   the backdrop also sits further away than the subject instead of being glued
   to them.
2. **Decontaminated foreground.** Compositing the raw plate through the alpha
   leaves the ORIGINAL background inside every soft pixel; on this footage a
   motion-blurred hand came through as a green ghost. RVM's predicted fgr has
   that removed, so --fgr is strongly preferred over falling back to the plate.
3. **A contact shadow.** Without one the whole group hovers. A blurred,
   downward-offset silhouette is multiplied into the background only below the
   horizon line, where a floor would actually catch it.
4. **Light wrap.** In a real room the light behind someone spills around their
   edges; a composite has no such spill, so the silhouette reads as a sticker
   however accurate the matte is. A blurred copy of the new background is
   added back into a narrow band just inside the subject's own edge, which is
   that spill. This is the single change that most stops a correct matte from
   looking cut out.
5. **Edge softness that matches the plate.** A matte edge is pixel-sharp. A
   real edge at this focal length is not, and if the backdrop is defocused the
   mismatch is obvious. `--edge-soften` softens the alpha slightly and
   `--edge-defocus` blurs the subject's own colour only in the edge band, so
   the boundary belongs to the same lens as the rest of the frame.

Usage
-----
    python scripts/composite.py --plate P.mp4 --alpha A.mkv --background bg.png
        --out out.mp4 [--fgr F.mkv] [--props props.npz] [--camera camera.json]
        [--parallax 0.45] [--push 1.06] [--feather 3] [--despill 0.7]
        [--shadow 0.40] [--horizon 0.60] [--bg-blur 0] [--limit N]
        [--lightwrap 14] [--lightwrap-amount 0.35] [--edge-soften 0.8]
        [--edge-defocus 1.4]
"""
import argparse
import json
import subprocess
import sys

import cv2
import numpy as np


def shift(img, dx, dy):
    """Translate without wraparound.

    np.roll is circular: shifting a mask down by dy brings the bottom dy rows
    back in at the TOP. On this footage that printed a row of grass fragments
    along the top edge of every composited frame -- floor content reappearing
    in the ceiling. warpAffine with a zero border cannot do that, and it
    interpolates, so sub-pixel camera drift stops quantising to whole pixels."""
    M = np.array([[1, 0, dx], [0, 1, dy]], np.float32)
    return cv2.warpAffine(img, M, (img.shape[1], img.shape[0]),
                          flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT,
                          borderValue=0)


def rawpipe(path, w, h, pix):
    return subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", pix, "-"],
        stdout=subprocess.PIPE)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--plate", required=True)
    ap.add_argument("--alpha", required=True)
    ap.add_argument("--fgr")
    ap.add_argument("--props")
    ap.add_argument("--camera")
    ap.add_argument("--background", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--parallax", type=float, default=0.45,
                    help="fraction of the real camera drift applied to the background")
    ap.add_argument("--push", type=float, default=1.06,
                    help="background scale at the END of the clip (slow push-in)")
    ap.add_argument("--bg-scale", type=float, default=1.18,
                    help="how much larger than frame the background is prepared, so "
                         "drift and push never expose an edge")
    ap.add_argument("--bg-blur", type=float, default=0.0,
                    help="defocus the background by this sigma (depth separation)")
    ap.add_argument("--feather", type=float, default=3.0, help="props mask feather, px")
    ap.add_argument("--despill", type=float, default=0.7,
                    help="0..1 strength of green-spill removal on soft subject edges")
    ap.add_argument("--shadow", type=float, default=0.40, help="contact shadow strength 0..1")
    ap.add_argument("--horizon", type=float, default=0.60,
                    help="fraction of frame height below which the shadow may fall")
    ap.add_argument("--prop-degreen", type=float, default=0.9,
                    help="0..1 drop props alpha on green-dominant pixels (lawn seen "
                         "through the chair) so the new background shows there instead")
    ap.add_argument("--lightwrap", type=float, default=0.0,
                   help="sigma of the background spill wrapped onto the subject's "
                        "edge; 0 disables")
    ap.add_argument("--lightwrap-amount", type=float, default=0.35,
                   help="0..1 strength of that spill")
    ap.add_argument("--edge-soften", type=float, default=0.0,
                   help="sigma of alpha-edge softening, to kill the razor cut")
    ap.add_argument("--edge-defocus", type=float, default=0.0,
                   help="sigma of defocus applied to the subject's colour in the "
                        "edge band only, to match the plate's own edge softness")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v",
                            "-show_entries", "stream=width,height", "-of", "csv=p=0", a.plate],
                           capture_output=True, text=True).stdout.strip().split(",")
    W, H = int(probe[0]), int(probe[1])

    # ---- background prepared oversize so motion never runs off its edge ----
    bg0 = cv2.imread(a.background, cv2.IMREAD_COLOR)
    if bg0 is None:
        sys.exit(f"cannot read background {a.background}")
    # cv2 decodes to BGR; every other stream here is rgb24 from ffmpeg. Without
    # this the background's red and blue swap and a warm interior composites as
    # cyan -- it looks like a grading mistake rather than a channel-order one.
    bg0 = cv2.cvtColor(bg0, cv2.COLOR_BGR2RGB)
    BW, BH = int(W * a.bg_scale), int(H * a.bg_scale)
    bg0 = cv2.resize(bg0, (BW, BH), interpolation=cv2.INTER_LANCZOS4)
    if a.bg_blur > 0:
        k = int(a.bg_blur * 6) | 1
        bg0 = cv2.GaussianBlur(bg0, (k, k), a.bg_blur)
    bg0 = bg0.astype(np.float32)

    # ---- props mask, in anchor-frame coordinates ----
    props_anchor = None
    if a.props:
        z = np.load(a.props)
        props_anchor = np.unpackbits(z["mask"])[: int(z["h"]) * int(z["w"])] \
            .reshape(int(z["h"]), int(z["w"])).astype(np.float32)

    cam = None
    if a.camera:
        c = json.load(open(a.camera))
        cam = {r["n"]: (r["dx"], r["dy"]) for r in c["frames"]}

    pl = rawpipe(a.plate, W, H, "rgb24")
    al = rawpipe(a.alpha, W, H, "gray")
    fg = rawpipe(a.fgr, W, H, "rgb24") if a.fgr else None

    enc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(a.fps), "-i", "-",
         "-c:v", "libx264", "-preset", "slow", "-crf", "15",
         "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)

    nbytes3, nbytes1 = W * H * 3, W * H
    n = 0
    total = len(cam) if cam else 10 ** 9
    while True:
        bp = pl.stdout.read(nbytes3)
        ba = al.stdout.read(nbytes1)
        if len(bp) < nbytes3 or len(ba) < nbytes1:
            break
        P = np.frombuffer(bp, np.uint8).reshape(H, W, 3).astype(np.float32)
        A = np.frombuffer(ba, np.uint8).reshape(H, W).astype(np.float32) / 255.0
        if fg:
            bf = fg.stdout.read(nbytes3)
            if len(bf) < nbytes3:
                break
            F = np.frombuffer(bf, np.uint8).reshape(H, W, 3).astype(np.float32)
        else:
            F = P

        dx, dy = cam.get(n, (0.0, 0.0)) if cam else (0.0, 0.0)

        # ---------- background: drift at parallax strength + slow push ----------
        prog = n / max(1, total - 1)
        s = 1.0 + (a.push - 1.0) * prog
        # centre of the oversize plate, nudged by the camera's own drift
        cx = BW / 2.0 + dx * a.parallax
        cy = BH / 2.0 + dy * a.parallax
        M = np.array([[s, 0, W / 2.0 - cx * s],
                      [0, s, H / 2.0 - cy * s]], np.float32)
        B = cv2.warpAffine(bg0, M, (W, H), flags=cv2.INTER_LANCZOS4,
                           borderMode=cv2.BORDER_REPLICATE)

        # ---------- contact shadow from everything that is foreground ----------
        if a.shadow > 0:
            occ = A.copy()
            if props_anchor is not None:
                occ = np.maximum(occ, shift(props_anchor, dx, dy))
            sh = cv2.GaussianBlur(occ, (0, 0), 26)
            sh = shift(sh, 0, 22)                             # cast downward
            band = np.clip((np.arange(H) - a.horizon * H) / (0.12 * H), 0, 1)[:, None]
            B *= (1.0 - a.shadow * (sh * band)[:, :, None])

        # ---------- props: real pixels, feathered so the cut is not jaggy -------
        if props_anchor is not None:
            pm = shift(props_anchor, dx, dy)
            if a.feather > 0:
                pm = cv2.GaussianBlur(pm, (0, 0), a.feather)
            if a.prop_degreen > 0:
                # The chair is ornate metalwork and the seat is woven; SAM
                # necessarily includes the gaps between the bars, and what is
                # visible through those gaps is the ORIGINAL lawn. Carrying
                # those pixels over paints flecks of grass into an interior.
                # Green-dominant pixels inside the mask are exactly that, so
                # their props alpha is reduced and the new background shows
                # through the gap instead -- which is what belongs behind it.
                gdom = P[:, :, 1] - np.maximum(P[:, :, 0], P[:, :, 2])
                kill = np.clip((gdom - 2.0) / 14.0, 0.0, 1.0) * a.prop_degreen
                pm = pm * (1.0 - kill)
            pm3 = pm[:, :, None]
            B = P * pm3 + B * (1.0 - pm3)

        # ---------- subject: decontaminated colour through its own alpha -------
        if a.despill > 0:
            edge = ((A > 0.02) & (A < 0.98))
            if edge.any():
                r, g, b = F[:, :, 0], F[:, :, 1], F[:, :, 2]
                cap = (r + b) * 0.5
                over = np.maximum(g - cap, 0.0) * a.despill
                F = F.copy()
                F[:, :, 1] = np.where(edge, g - over, g)
        # ---------- edge: soften, defocus and light-wrap -----------------------
        # The band is computed from the alpha itself: blurring the OUTSIDE
        # inward and multiplying by the alpha gives a mask that peaks just
        # inside the silhouette and falls to nothing in the middle of him, so
        # nothing here touches his face or his shirt.
        if a.edge_soften > 0:
            A = cv2.GaussianBlur(A, (0, 0), a.edge_soften)
        if a.edge_defocus > 0 or (a.lightwrap > 0 and a.lightwrap_amount > 0):
            sigma = max(a.lightwrap, 1.0)
            band = np.clip(cv2.GaussianBlur(1.0 - A, (0, 0), sigma) * A, 0.0, 1.0)
            peak = float(band.max())
            if peak > 1e-4:
                band = band / peak
                if a.edge_defocus > 0:
                    Fb = cv2.GaussianBlur(F, (0, 0), a.edge_defocus)
                    w = band[:, :, None]
                    F = F * (1.0 - w) + Fb * w
                if a.lightwrap > 0 and a.lightwrap_amount > 0:
                    Bb = cv2.GaussianBlur(B, (0, 0), sigma)
                    w = (band * a.lightwrap_amount)[:, :, None]
                    # screen, not add: spill brightens an edge toward the room's
                    # own value and stops there, instead of clipping it white.
                    F = 255.0 - (255.0 - F) * (255.0 - Bb * w) / 255.0
        A3 = A[:, :, None]
        out = F * A3 + B * (1.0 - A3)

        enc.stdin.write(np.clip(out, 0, 255).astype(np.uint8).tobytes())
        n += 1
        if n % 100 == 0:
            print(f"  {n} frames", flush=True)
        if a.limit and n >= a.limit:
            break

    enc.stdin.close(); enc.wait()
    for p in (pl, al, fg):
        if p: p.kill()
    print(f"composited {n} frames -> {a.out}")


if __name__ == "__main__":
    main()
