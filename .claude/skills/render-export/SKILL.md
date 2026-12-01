---
name: render-export
description: Renders the Remotion composition to a video file and runs FFmpeg to normalize/mux/encode the final deliverable. Use after motion-design and audio-design are both done; always hand off to quality-control afterward, never report a render as finished before QC runs.
---

Two steps: Remotion renders frames+audio into a video, then FFmpeg (if needed)
normalizes it to the final deliverable spec. Don't skip the FFmpeg pass even if
Remotion's direct output looks fine — codec/container requirements for the
delivery target (web, social, broadcast) often need an explicit re-mux or encode
Remotion's defaults don't guarantee.

## 1. Render with Remotion

List composition IDs if unsure which to render:

```bash
npx remotion compositions
```

Render (see the vendored `remotion-render` skill for the full option set —
license keys, transparent video, frame-range renders, OpenTimelineIO export):

```bash
npx remotion render <composition-id> "projects/<project-id>/remotion/out/render.mp4" \
  --props="projects/<project-id>/manifest.json"
```

- Pass `--license-key` only if the user/org has one and this is commercial use
  past Remotion's free tier (see https://www.remotion.dev/license); use
  `--is-production=false` for test/iteration renders so they aren't billed.
- If the composition needs transparency (e.g. output meant to be composited
  further downstream outside this pipeline), follow `remotion-render`'s
  `transparent-videos.md` instead of the plain command above.

## 2. Normalize with FFmpeg

Check `video-analysis`'s `recommendations` and the brief's delivery needs, then
apply what's actually needed — don't re-encode unnecessarily if Remotion's output
already matches:

```bash
ffmpeg -i "projects/<project-id>/remotion/out/render.mp4" \
  -c:v libx264 -preset slow -crf 18 -pix_fmt yuv420p \
  -c:a aac -b:a 192k -ar 48000 \
  -movflags +faststart \
  "renders/<project-id>.mp4"
```

Adjust per target:
- Vertical/social (`brief.aspect_ratio` like 9:16): typically `-crf 20 -b:a 128k`
  is fine; keep `-movflags +faststart` for fast web playback start.
- If `audio-design` already normalized loudness, don't re-normalize here —
  just transcode; re-applying loudnorm on top can push it off target. If it
  wasn't normalized upstream for some reason, apply
  `-af loudnorm=I=-16:TP=-1.5:LRA=11` here as a fallback, not routinely.
- Preserve `-pix_fmt yuv420p` for broad compatibility unless the brief needs a
  different delivery pixel format.

## 3. Verify the mux

```bash
ffprobe -v error -show_format -show_streams "renders/<project-id>.mp4"
```

Confirm duration matches the composition's intended length (within a frame or
two), both video and audio streams are present and not corrupt, and the
container/codec match what was requested.

## 4. Update the manifest and hand off to QC

```json
"render-export": {
  "status": "done",
  "output": "renders/<project-id>.mp4",
  "video_codec": "h264", "audio_codec": "aac"
}
```

Then **always** invoke `quality-control` — never tell the user the video is done
right after this step. If `ffprobe` verification in step 3 fails, set
`status: "failed"` with the specific problem and don't hand off a broken file to
QC.
