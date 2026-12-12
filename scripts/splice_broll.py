#!/usr/bin/env python3
"""Splice b-roll cutaways over a base video, and blank the matte underneath them.

Cutaways in this house style are *picture-only*: the dialogue runs unbroken
underneath while the image cuts away to product detail and back. That keeps the
voice seamless -- no clicks at the cuts, no lip-sync drift -- because the audio
track is never cut at all, only the picture is replaced for a beat.

The second job matters just as much as the first. In a text-behind-subject
composite the subject matte is used to draw the speaker back on top of the
captions. During a cutaway there is no speaker on screen, so if the matte is
left alone the compositor cheerfully stamps a cut-out of the talking head over
the architecture. Every range spliced here is therefore also blanked in the
matte, which is why both outputs are produced by one command from one list of
ranges -- keeping them in separate steps is how they drift apart.

Ranges are given in OUTPUT time and must not overlap. Two cutaways that touch
(end == start) are allowed and render as a hard cut between plates, which is
the right way to build a fast product montage.
"""
import argparse
import json
import subprocess
import sys


def load_ranges(spec):
    with open(spec) as fh:
        data = json.load(fh)
    cuts = data["cutaways"] if isinstance(data, dict) else data
    cuts = sorted(cuts, key=lambda c: c["start"])
    for a, b in zip(cuts, cuts[1:]):
        if b["start"] < a["end"] - 1e-6:
            raise SystemExit(f"cutaways overlap: {a} and {b}")
    return cuts


def segments(cuts, total):
    """Ordered [(kind, a, b)] covering every frame exactly once.

    kind is either "base" (keep frames a..b of the source) or an index into
    `cuts` (replace that span with the cutaway clip).
    """
    segs = []
    pos = 0
    for i, c in enumerate(cuts):
        if c["_f0"] > pos:
            segs.append(("base", pos, c["_f0"] - 1))
        segs.append((i, c["_f0"], c["_f1"]))
        pos = c["_f1"] + 1
    if pos <= total - 1:
        segs.append(("base", pos, total - 1))
    return segs


def build(cuts, segs, fps):
    """Cut the timeline into segments and concatenate them.

    An earlier version laid each clip over the base with
    `overlay=enable='between(n,a,b)'`. It did not work: only a handful of frames
    in each window were actually replaced, because overlay pairs the two inputs
    by timestamp and a secondary input that starts partway through the timeline
    does not advance in step with the main one. Measured, 18 of 114 cutaway
    frames had the clip on them.

    select + concat has no such coupling. Every segment is an explicit frame
    range, the pieces are joined in order, and the output length is the sum of
    the inputs -- which the caller then asserts against the source length.
    """
    parts = []
    base_segs = [s for s in segs if s[0] == "base"]
    if base_segs:
        labels = "".join(f"[bsrc{i}]" for i in range(len(base_segs)))
        parts.append(f"[0:v]split={len(base_segs)}{labels}"
                     if len(base_segs) > 1 else "[0:v]null[bsrc0]")
    order, bi = [], 0
    for kind, a, b in segs:
        if kind == "base":
            lab = f"seg_b{bi}"
            parts.append(f"[bsrc{bi}]select='between(n,{a},{b})',"
                         f"setpts=N/{fps}/TB,format=yuv420p[{lab}]")
            bi += 1
        else:
            lab = f"seg_c{kind}"
            parts.append(f"[{kind + 1}:v]setpts=N/{fps}/TB,format=yuv420p[{lab}]")
        order.append(f"[{lab}]")
    parts.append("".join(order) + f"concat=n={len(order)}:v=1:a=0[outv]")
    return ";".join(parts)


def build_matte_graph(segs, fps):
    """Same segmentation, but cutaway spans are blanked instead of replaced.

    Blanking comes from the matte itself (`lutyuv=y=0`) rather than a generated
    black source, so every segment has the same format and frame rate and the
    concatenated length cannot drift from the picture's.
    """
    parts = []
    labels = "".join(f"[msrc{i}]" for i in range(len(segs)))
    parts.append(f"[0:v]split={len(segs)}{labels}"
                 if len(segs) > 1 else "[0:v]null[msrc0]")
    order = []
    for i, (kind, a, b) in enumerate(segs):
        lab = f"mseg{i}"
        chain = f"[msrc{i}]select='between(n,{a},{b})',setpts=N/{fps}/TB"
        if kind != "base":
            chain += ",lutyuv=y=0"
        parts.append(chain + f",format=gray[{lab}]")
        order.append(f"[{lab}]")
    parts.append("".join(order) + f"concat=n={len(order)}:v=1:a=0[outm]")
    return ";".join(parts)


def run(cmd, dry):
    print(" ".join(f"'{c}'" if " " in c or ";" in c else c for c in cmd))
    return 0 if dry else subprocess.run(cmd).returncode


def frames(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                          "-count_frames", "-show_entries", "stream=nb_read_frames",
                          "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True).stdout.strip()
    return int(out)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", required=True)
    p.add_argument("--matte", required=True)
    p.add_argument("--cutaways", required=True,
                   help='JSON: [{"start":4.05,"end":5.35,"clip":"broll/facade.mp4"}]')
    p.add_argument("--out-base", required=True)
    p.add_argument("--out-matte", required=True)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--width", type=int, default=1080)
    p.add_argument("--height", type=int, default=1920)
    p.add_argument("--run", action="store_true")
    a = p.parse_args()

    cuts = load_ranges(a.cutaways)
    # Resolve each window to exact frame indices, bounded by the clip's real
    # length. A window longer than its clip would hold the clip's last frame as
    # a freeze; shorter would truncate it. Both are bugs, so the clip decides.
    for c in cuts:
        c["_f0"] = int(round(c["start"] * a.fps))
        have = frames(c["clip"])
        want = int(round(c["end"] * a.fps)) - c["_f0"] + 1
        if want != have:
            print(f"[splice] note: window for {c['clip']} asks for {want} frames, "
                  f"clip has {have}; using the clip's length", file=sys.stderr)
        c["_f1"] = c["_f0"] + have - 1

    for a1, b1 in zip(cuts, cuts[1:]):
        if b1["_f0"] <= a1["_f1"]:
            print(f"ERROR: cutaways overlap after frame rounding: "
                  f"{a1['clip']} ends at frame {a1['_f1']}, "
                  f"{b1['clip']} starts at {b1['_f0']}", file=sys.stderr)
            return 1

    src_frames = frames(a.base)
    if cuts[-1]["_f1"] > src_frames - 1:
        print(f"ERROR: last cutaway ends at frame {cuts[-1]['_f1']} but the base "
              f"has {src_frames} frames", file=sys.stderr)
        return 1
    segs = segments(cuts, src_frames)

    total = sum(c["_f1"] - c["_f0"] + 1 for c in cuts) / a.fps
    print(f"[splice] {len(cuts)} cutaways, {total:.2f}s of picture replaced",
          file=sys.stderr)
    for c in cuts:
        print(f"   frames {c['_f0']:4d}-{c['_f1']:4d}  "
              f"({c['_f0']/a.fps:6.2f}-{c['_f1']/a.fps:6.2f}s)  {c['clip']}",
              file=sys.stderr)
    print(f"[splice] {len(segs)} segments covering {src_frames} frames",
          file=sys.stderr)

    vcmd = ["ffmpeg", "-y", "-i", a.base]
    for c in cuts:
        vcmd += ["-i", c["clip"]]
    vcmd += ["-filter_complex", build(cuts, segs, a.fps), "-map", "[outv]",
             # This is an intermediate that gets encoded again by the
             # compositor, so keep it near-lossless -- crf 16 twice is a
             # visible generation loss on a graded, low-key image.
             "-c:v", "libx264", "-preset", "medium", "-crf", "12",
             "-pix_fmt", "yuv420p", "-colorspace", "bt709",
             "-color_primaries", "bt709", "-color_trc", "bt709",
             "-r", str(a.fps), a.out_base]
    rc = run(vcmd, not a.run)
    if rc:
        return rc

    mcmd = ["ffmpeg", "-y", "-i", a.matte,
            "-filter_complex", build_matte_graph(segs, a.fps),
            "-map", "[outm]", "-c:v", "ffv1", "-level", "3",
            "-r", str(a.fps), a.out_matte]
    rc = run(mcmd, not a.run)
    if rc:
        return rc

    if a.run:
        fb, fm, fo = frames(a.out_base), frames(a.out_matte), frames(a.base)
        print(f"[splice] frames: base_in {fo}  base_out {fb}  matte_out {fm}",
              file=sys.stderr)
        if not (fb == fm == fo):
            print("ERROR: frame counts diverged -- the composite would desync.",
                  file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
