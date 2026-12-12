---
name: subject-segmentation
description: Runs SAM 2.1 (Segment Anything Model 2.1) over video scenes to produce per-frame subject masks and consistent object tracking across frames. Use after video-analysis identifies which scenes contain a subject to isolate, and before video-matting refines the mask edges.
---

You produce coarse-to-fine binary/soft masks and a tracked object ID per subject,
for every scene `video-analysis` flagged `has_subject: true`. SAM 2.1 is excellent
at *what is this object, in every frame* tracking; it is not an edge-refinement
tool — leave hair/motion-blur/edge quality to `video-matting`, which consumes this
skill's output.

## 1. Setup check

```bash
python -c "import sam2" 2>&1
```

If SAM 2.1 isn't installed, stop and tell the user to install it (don't silently
fall back to a weaker method, since downstream matting quality depends on getting
a correct subject mask here):

```bash
pip install git+https://github.com/facebookresearch/sam2.git
# plus a checkpoint, e.g. sam2.1_hiera_large.pt, and its matching config yaml
```

## 2. Seed the subject per scene

SAM 2's video predictor needs at least one prompt (point or box) on the first
frame of each scene to know what to track. Prefer deriving this automatically:

- If the brief names the subject (e.g. "the presenter", "the product"), read the
  scene's first frame and pick a point/box roughly in the described location —
  use the brief's description plus the scene framing from the analysis report
  (medium/close-up shots: center-weighted point; wide shots: look for the only
  moving/foreground object).
- If this is ambiguous (multiple people/objects, or the brief doesn't say), show
  the user the first frame and ask which subject to track rather than guessing —
  a wrong subject here propagates through matting, background-generation and the
  final composite.

## 3. Run video tracking

```python
from sam2.build_sam import build_sam2_video_predictor

predictor = build_sam2_video_predictor(config_yaml, checkpoint_path)
state = predictor.init_state(video_path=scene_frames_dir)  # or a video file

# seed frame 0 with the chosen point/box
frame_idx, obj_ids, masks = predictor.add_new_points_or_box(
    state, frame_idx=0, obj_id=1, points=[[x, y]], labels=[1]
)

# propagate through the rest of the scene
for frame_idx, obj_ids, masks in predictor.propagate_in_video(state):
    ...  # save each frame's mask
```

Save per-frame masks as a PNG sequence (8-bit grayscale, 255 = subject) under
`projects/<project-id>/segmentation/<scene-id>/masks/%05d.png`, plus the tracked
object's bounding box per frame in a small JSON (`tracks.json`) for QC and for
`video-matting` to crop around if it needs a tight working region.

For high-motion scenes (per the analysis report), run at the input's native
resolution rather than downscaling the predictor's internal frames — SAM 2.1 can
lose track on fast motion at lower resolution.

## 4. Sanity-check the mask before handing off

Spot-check a handful of frames per scene (first, middle, last, plus any frame
where the bounding box area jumps >40% between frames — a sign of lost tracking):
read the mask overlaid on the source frame. If tracking clearly jumped to the
wrong object or dropped the subject, re-seed from that frame (`add_new_points_or_box`
again at that frame_idx) rather than shipping a broken mask downstream.

## 5. Update the manifest

```json
"subject-segmentation": {
  "status": "done",
  "output": "projects/<project-id>/segmentation/",
  "scenes": { "<scene-id>": "projects/<project-id>/segmentation/<scene-id>/masks/" }
}
```

If no scene in the job needs a subject isolated, set `status: "done"` with an
empty `scenes` object rather than `"failed"` — this is a valid "nothing to do" outcome, not an error — and let `video-matting` skip accordingly.
