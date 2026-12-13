---
name: background-generation
description: Generates new backgrounds (cinematic, anime, paper-cut, blueprint, or other styles the brief names) via a local ComfyUI server, matched to each scene's framing and duration. Use after video-analysis (for scene framing) and when the brief or user asks to replace/restyle a scene's background, before motion-design composites the matted subject over it.
---

Backgrounds are generated as still images (upscaled, then animated with subtle
parallax/motion in `motion-design`/Remotion) unless a scene is long enough or
dynamic enough to need an actually-moving generated background — prefer stills;
they're cheaper, more consistent, and avoid AI-video flicker. Only generate video
backgrounds if the brief explicitly asks for a moving/animated background that a
still + Remotion parallax can't deliver.

## 1. Setup check

ComfyUI must be running locally:

```bash
curl -s http://127.0.0.1:8188/system_stats
```

If it's not reachable, start it (`python main.py` from the ComfyUI install
directory) and confirm the required checkpoint/model files for the requested
style are present under its `models/checkpoints/` — don't assume a specific
model name; check what's actually installed (`curl http://127.0.0.1:8188/object_info/CheckpointLoaderSimple`
lists available checkpoints) and pick the closest match to the brief's style, or
ask the user which to use if none clearly fits.

## 2. Build the prompt per scene

For each scene needing a new background, derive a text prompt from:
`manifest.json`'s `brief.style` (cinematic / anime / paper-cut / blueprint / etc.)
+ the scene's `video-analysis` notes (indoor/outdoor, framing, what kind of
space/setting fits the subject) + the target resolution/aspect ratio from
`brief.aspect_ratio`. Keep a consistent style prompt prefix across all scenes in
one job so backgrounds don't look like they're from different videos; vary only
the scene-specific part (setting, mood).

## 3. Submit the workflow via ComfyUI's API

Export a workflow once in the ComfyUI UI (`File → Export (API)`) for the chosen
style/checkpoint and save it as a template under `assets/templates/comfyui/<style>.json`;
reuse it across jobs, only editing the prompt/seed/dimensions nodes per call. Submit:

```python
import json, uuid, urllib.request

def queue_prompt(prompt_graph, server="127.0.0.1:8188"):
    client_id = str(uuid.uuid4())
    payload = json.dumps({"prompt": prompt_graph, "client_id": client_id}).encode()
    req = urllib.request.Request(f"http://{server}/prompt", data=payload)
    return json.loads(urllib.request.urlopen(req).read())["prompt_id"]
```

Load the template JSON, set the `CLIPTextEncode` positive-prompt node's `text` to
this scene's prompt, set width/height to match the target aspect ratio (e.g.
1920x1080 for 16:9, 1080x1920 for 9:16), set a fixed seed per scene for
reproducibility if the user wants to regenerate with tweaks later, then
`queue_prompt`.

Poll `http://127.0.0.1:8188/history/<prompt_id>` until it has results (or open a
websocket to `ws://127.0.0.1:8188/ws?clientId=<client_id>` and wait for an
`executing` message with `data.node == null` for that `prompt_id` — faster than
polling). Fetch the output image via `GET /view?filename=...&subfolder=...&type=output`.

## 4. Save and cache

Save each generated background to
`projects/<project-id>/backgrounds/<scene-id>.png`, and also cache a copy under
`assets/backgrounds/<style>/<prompt-hash>.png` so an identical prompt in a future
job can reuse it instead of re-generating (check the cache before queuing a new
generation — hash the final prompt text + seed + dimensions).

## 5. Review before handing off

Read each generated background and check: does it match the requested style, is
there any obvious artifact (garbled text, malformed geometry) that would be
distracting behind a sharp foreground subject, does its framing/depth make sense
for where the matted subject will sit (e.g. not putting a standing presenter's
feet mid-air because the horizon line is wrong). Regenerate (new seed, same
prompt) rather than shipping a visibly broken background.

Also run `python scripts/lighting_match.py analyze <real-footage> <generated-plate>`
before accepting it. It reports exposure, color temperature, and light-
direction/shadow-hardness for both sides and flags a large light-direction
mismatch explicitly rather than letting it through silently — there's no
relighting model in this pipeline to fix a wrong light direction after the
fact, so catching it here (regenerate with a different lighting prompt) is
the only real fix. Exposure/color *can* be corrected after generation —
`scripts/lighting_match.py grade` prints the ffmpeg gain values, same
formula `scripts/make_broll.py` applies when it turns a still into b-roll.

## 6. Update the manifest

```json
"background-generation": {
  "status": "done",
  "output": "projects/<project-id>/backgrounds/",
  "scenes": { "<scene-id>": "projects/<project-id>/backgrounds/<scene-id>.png" }
}
```

If no scene needs a new background, set `status: "done"` with an empty `scenes`
object.
