#!/usr/bin/env python3
"""Composite a caption layer *behind* a matted subject.

    base.mp4  ──┐
                ├─> [base + captions] ──┐
    captions ───┘                       ├─> output
    base x matte (subject cutout) ──────┘

The subject is drawn back on top of the captions, so text appears to pass
behind the person's head and shoulders. That is what keeps large centred
typography off the face without shrinking or repositioning it.

Why this exists as a script rather than an inline ffmpeg command
----------------------------------------------------------------
`overlay` pairs frames by *timestamp*, not by frame index. A matte written
with a 1/1000 timebase (ffmpeg's default for Matroska) stores frame n at
round(n*1000/30)/1000 seconds, which for 30 fps lands a fraction of a
millisecond LATE on about a third of all frames. At those frames `overlay`
has no new matte frame yet and silently reuses the previous one.

Mid-shot that is invisible, because consecutive mattes are nearly identical.
Immediately after a cut it is not: the silhouette jumps, the stale matte is
the *previous shot's* subject, and caption pixels leak through what should be
opaque — including over the face. We hit exactly this once in 617 frames,
with 561 px of caption bleeding across a jawline two frames after a cut.

Regenerating PTS from the frame index (`setpts=N/FRAME_RATE/TB`) on every
input makes the pairing frame-exact and removes the race entirely. Always
composite through this script rather than hand-rolling the overlay.
"""
import argparse
import json
import subprocess
import sys


def probe_frames(path):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-count_frames", "-show_entries", "stream=nb_read_frames",
         "-of", "json", path],
        capture_output=True, text=True, check=True).stdout
    return int(json.loads(out)["streams"][0]["nb_read_frames"])


def build_filter(fps, feather):
    """Build the compositing filter graph.

    Note on temporal widening: it is tempting to also take a running maximum of
    the matte over a couple of frames as insurance against RVM's recurrent state
    lagging across a cut. Do not reach for `tblend=all_mode=lighten` to do it --
    tblend emits one frame fewer than it consumes (verified: 30 in, 29 out),
    which silently desynchronises every layer downstream. If temporal widening
    is ever actually needed, do it as an explicit pre-pass that writes a new
    matte file and assert the frame count afterwards.
    """
    f = []
    # Regenerate PTS from frame index on every input -> frame-exact pairing.
    f.append(f"[0:v]setpts=N/{fps}/TB,format=yuv444p[base]")
    f.append(f"[1:v]setpts=N/{fps}/TB,format=rgba[cap]")
    matte = f"[2:v]setpts=N/{fps}/TB,format=gray"
    if feather > 0:
        matte += f",gblur=sigma={feather}"
    f.append(matte + "[matte]")
    f.append("[base]split=2[base_bg][base_fg]")
    f.append("[base_bg][cap]overlay=format=auto:shortest=1[withtext]")
    f.append("[base_fg][matte]alphamerge[subject]")
    f.append("[withtext][subject]overlay=format=auto:shortest=1[out]")
    return ";".join(f)


def main():
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base", required=True, help="graded base video")
    p.add_argument("--captions", required=True, help="caption layer with alpha")
    p.add_argument("--matte", required=True, help="subject matte (white=subject)")
    p.add_argument("--out", required=True)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--feather", type=float, default=0.6,
                   help="gaussian sigma softening the matte edge (0 to disable)")
    p.add_argument("--lossless", action="store_true",
                   help="write FFV1/yuv444p instead of H.264 (for QC diffs)")
    p.add_argument("--no-captions", action="store_true",
                   help="render the identical graph with the caption layer blanked, "
                        "for a lossless face-safety diff against the real render")
    p.add_argument("--audio", help="optional audio file to mux")
    p.add_argument("--audio-rate", type=int, default=48000,
                   help="sample rate for the muxed track (default 48000)")
    p.add_argument("--run", action="store_true", help="execute (otherwise just print)")
    a = p.parse_args()

    counts = {n: probe_frames(v) for n, v in
              (("base", a.base), ("captions", a.captions), ("matte", a.matte))}
    if len(set(counts.values())) != 1:
        print(f"ERROR: inputs disagree on frame count: {counts}", file=sys.stderr)
        print("Every layer must be rendered at the same length, or overlay will "
              "hold the last frame of the short one.", file=sys.stderr)
        return 1
    print(f"[composite] {counts['base']} frames on every layer", file=sys.stderr)

    cap = a.captions
    fg = build_filter(a.fps, a.feather)
    if a.no_captions:
        # Blank the caption layer but keep the graph byte-identical otherwise,
        # so a diff isolates caption pixels and nothing else.
        fg = fg.replace(f"[1:v]setpts=N/{a.fps}/TB,format=rgba[cap]",
                        f"[1:v]setpts=N/{a.fps}/TB,format=rgba,geq=r=0:g=0:b=0:a=0[cap]")

    cmd = ["ffmpeg", "-y", "-i", a.base, "-i", cap, "-i", a.matte]
    if a.audio:
        cmd += ["-i", a.audio]
    cmd += ["-filter_complex", fg, "-map", "[out]"]
    if a.audio:
        # Resample explicitly. `loudnorm` runs its second pass at 192 kHz and
        # leaves the output there unless told otherwise; muxing that straight to
        # AAC yields a 96 kHz track, which is wasteful and which some players and
        # platforms handle badly. `-shortest` keeps a longer audio tail from
        # extending the file past the picture.
        cmd += ["-map", f"{3}:a", "-af", f"aresample={a.audio_rate}:resampler=soxr",
                "-c:a", "aac", "-b:a", "192k", "-ar", str(a.audio_rate), "-shortest"]
    if a.lossless:
        cmd += ["-c:v", "ffv1", "-level", "3", "-pix_fmt", "yuv444p"]
    else:
        cmd += ["-c:v", "libx264", "-preset", "slow", "-crf", "17",
                "-pix_fmt", "yuv420p", "-colorspace", "bt709",
                "-color_primaries", "bt709", "-color_trc", "bt709"]
    cmd += ["-r", str(a.fps), a.out]

    print(" ".join(f"'{c}'" if " " in c or ";" in c else c for c in cmd))
    if a.run:
        return subprocess.run(cmd).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
