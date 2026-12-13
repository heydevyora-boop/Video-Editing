#!/usr/bin/env python3
"""Check that caption timing makes sense against the final render: captions
stay within the render's duration, are sequential and non-overlapping, and
line up with where speech actually is (via ffmpeg's silencedetect) rather
than drifting into silent gaps.

Two ways to call this, for the two pipelines that produce captions:

    python scripts/caption_sync.py --project projects/<project-id> [--render renders/<project-id>.mp4]
    python scripts/caption_sync.py --captions edited/<project-id>/captions-v5-placed.json --render edited/<project-id>/final.mp4

`--project` reads the manifest-driven word-level Caption[] format
(`startMs`/`endMs`/`text`) that video-production-master's speech-captions
stage writes. `--captions` reads video-editor's phrase/tier-level format
(`start`/`end`/`text` in seconds, as in captions.json or
captions-v5-placed.json) directly, with no manifest or project folder
needed -- that pipeline doesn't use one. Both paths normalize to the same
{start_s, end_s, text} shape and run through the identical check
(`_common.check_caption_timing`), so there's one tested implementation of
"is this caption sync correct," not two.
"""

import argparse
import json

from _common import (default_render_path, ffprobe_json, load_manifest,
                      project_paths, project_id_from_path, qc_report_dir,
                      write_report, detect_silence_intervals,
                      check_caption_timing, measure_onset_attacks)


def normalize_word_level(captions):
    """video-production-master's Caption[]: {startMs, endMs, text}."""
    return [{"start_s": c["startMs"] / 1000.0, "end_s": c["endMs"] / 1000.0,
              "text": c["text"]} for c in captions]


def normalize_phrase_level(captions):
    """video-editor's captions: {start, end, text (or hero/lead), ...} in seconds."""
    out = []
    for c in captions:
        text = c.get("text") or c.get("hero") or c.get("lead") or ""
        out.append({"start_s": c["start"], "end_s": c["end"], "text": text})
    return out


def run_check(captions, render_path, project_id):
    render_probe = ffprobe_json(render_path)
    render_duration_s = float(render_probe["format"]["duration"])
    silences = detect_silence_intervals(render_path)
    # Measure the attack only at the captions silencedetect's gate flags, so the
    # second measurement is cheap and only ever applied where the first objected.
    suspect = [c["start_s"] for c in captions
               if any(s <= c["start_s"] <= e for s, e in silences)]
    attacks = measure_onset_attacks(render_path, suspect) if suspect else {}
    issues, drifted, at_attack = check_caption_timing(
        captions, render_duration_s, silences, attacks=attacks)
    return {
        "project_id": project_id,
        "render_duration_s": render_duration_s,
        "caption_count": len(captions),
        "silence_intervals": len(silences),
        "words_starting_in_silence": drifted,
        "words_at_word_attack": at_attack,
        "pass": not issues,
        "issues": issues,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                      formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=None,
                         help="projects/<id> for the manifest-driven pipeline")
    parser.add_argument("--captions", default=None,
                         help="a video-editor captions JSON file, if not using --project")
    parser.add_argument("--render", default=None)
    args = parser.parse_args()

    if args.project:
        manifest = load_manifest(args.project)
        paths = project_paths(args.project)
        captions_stage = manifest.get("stages", {}).get("speech-captions", {})
        captions_path = captions_stage.get("output")
        project_id = paths["project_id"]
        report_dir = qc_report_dir(project_id)
        render_path = args.render or default_render_path(project_id)

        if not captions_path:
            report = {"project_id": project_id, "pass": True,
                       "note": "no speech-captions output for this project"}
            out = write_report(report_dir / "caption_sync.json", report)
            print(f"caption_sync: nothing to check -> {out}")
            return

        raw = json.loads(open(captions_path).read())
        captions = normalize_word_level(raw)
    elif args.captions:
        if not args.render:
            raise SystemExit("--captions requires --render (no manifest to find a default)")
        raw = json.loads(open(args.captions).read())
        # Some video-editor files wrap the array in {"captions": [...]}, others
        # (beat/word exports) are a bare array. Accept either -- the check is the
        # same, and crashing on a bare list only tempts you to skip the check.
        if isinstance(raw, dict):
            raw = raw.get("captions", raw)
        captions = normalize_phrase_level(raw)
        project_id = project_id_from_path(args.render)
        render_path = args.render
        report_dir = qc_report_dir(project_id)
    else:
        raise SystemExit("pass either --project or --captions")

    result = run_check(captions, render_path, project_id)
    out = write_report(report_dir / "caption_sync.json", result)
    print(f"caption_sync: {len(captions)} caption(s), pass={result['pass']} -> {out}")
    for c in result.get("words_at_word_attack", []):
        print(f"  ok {c['text']!r} at {c['start_s']:.2f}s sits on the word's own "
              f"attack (+{c['rise_db']:.1f} dB within 60ms) -- inside the silence "
              f"interval only because the gate had not opened yet")
    for issue in result["issues"]:
        print(f"  - {issue}")


if __name__ == "__main__":
    main()
