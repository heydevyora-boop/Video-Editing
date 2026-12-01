---
name: video-matting
description: Produces a clean alpha matte and foreground extraction with RobustVideoMatting (RVM) — refines hair, edges, and motion blur beyond what SAM 2.1's coarse masks give. Use after subject-segmentation, before background-generation/motion-design composite the subject onto a new background.
---

RVM is a real-time, temporally-consistent matting model. Use its own built-in
recurrent tracking rather than feeding it SAM 2.1's per-frame masks as input (RVM
doesn't take an external mask — it mattes directly from video using recurrent
state); use SAM 2.1's output instead as a **sanity check and crop region**: a scene
RVM mattes should agree with where SAM 2.1 said the subject is.

## 1. Setup check

```bash
python -c "import torch, torchvision" 2>&1
```

Install if missing, from https://github.com/PeterL1n/RobustVideoMatting:

```bash
pip install -r requirements_inference.txt
```

and a checkpoint (`rvm_mobilenetv3.pth` for speed, `rvm_resnet50.pth` for quality —
default to `mobilenetv3`; use `resnet50` when the brief calls for broadcast-quality
or hair/fine-detail-critical output, e.g. close-up beauty/product shots).

## 2. Run matting per scene with a subject

```bash
python inference.py \
  --variant mobilenetv3 \
  --checkpoint rvm_mobilenetv3.pth \
  --device cuda \
  --input-source "projects/<project-id>/inputs/<scene-clip>.mp4" \
  --output-type video \
  --output-alpha "projects/<project-id>/matting/<scene-id>/alpha.mp4" \
  --output-foreground "projects/<project-id>/matting/<scene-id>/foreground.mp4" \
  --output-video-mbps 8 \
  --seq-chunk 4
```

Notes on the flags (from RVM's own `inference.py`):

- `--device`: use `cuda` if available (`python -c "import torch;print(torch.cuda.is_available())"`),
  else `cpu` (works, just slower — warn the user about longer run time).
- `--seq-chunk`: raise to 4–8 on GPU for throughput; keep at 1 on CPU.
- `--downsample-ratio`: leave unset (auto) unless the analysis report flagged the
  scene as `high-motion`, in which case set it explicitly lower (e.g. `0.25`) —
  RVM's auto-selection targets ~512px recognition size and can lose fine detail on
  fast motion at full auto settings.
- Request both `--output-alpha` and `--output-foreground`: motion-design needs the
  foreground (premultiplied, clean edges) and the alpha separately for compositing
  control (edge feathering, glow effects, etc.) rather than only a green-screened
  composite.
- Only pass `--output-composition` if you specifically need a quick green-screen
  preview to sanity check the matte by eye — it's not needed by later stages.

## 3. Cross-check against SAM 2.1's track

For a few frames, compare RVM's alpha matte's bounding box of non-zero pixels
against `subject-segmentation`'s `tracks.json` box for the same frame. If they
disagree substantially (RVM mattes a different region, or mattes nothing where SAM
2.1 found a subject), RVM likely locked onto the wrong subject or lost it — rerun
that scene with a tighter `--input-resize` crop around SAM 2.1's tracked box rather
than the full frame.

## 4. Edge quality check

Read a handful of alpha frames at full resolution around hair/fine-detail areas.
Look for: hard aliased edges (increase output resolution / avoid downsampling),
background bleed-through in hair strands (expected to be imperfect with
`mobilenetv3` — switch to `resnet50` if the brief demands broadcast quality),
flicker in the matte between adjacent frames (temporal instability — this is what
`quality-control`'s `flicker_check.py` formally measures later, but catch obvious
cases now rather than finding out after a full render).

## 5. Update the manifest

```json
"video-matting": {
  "status": "done",
  "output": "projects/<project-id>/matting/",
  "scenes": {
    "<scene-id>": {
      "alpha": "projects/<project-id>/matting/<scene-id>/alpha.mp4",
      "foreground": "projects/<project-id>/matting/<scene-id>/foreground.mp4",
      "variant": "mobilenetv3"
    }
  }
}
```

If no scene needs matting (no background replacement requested), set
`status: "done"` with an empty `scenes` object.

## Compositing downstream

`motion-design` composites this skill's `foreground`/`alpha` output over
`background-generation`'s background inside the Remotion composition, following
the stacking rules in the vendored `remotion-markup` skill's `video-matting.md`
("Compose the result": new background, then the sharp foreground, in that JSX
order; keep both layers' position/dimensions/`objectFit`/timing aligned; mute the
foreground's audio track and use the original clip's audio instead). Note for
`motion-design`: that skill's own instructions describe generating layers with
Remotion's own `@remotion/video-matting` (modnet/ben2) — **skip that step**, since
this skill already produced `foreground`/`alpha` via RVM; just re-encode RVM's
foreground video to an alpha-capable WebM if Remotion's `<Video>` layer needs one,
and feed it in directly. Don't pre-composite with FFmpeg here — keep foreground,
alpha and background as separate layers until `render-export` so `motion-design`
can still animate/color-correct each independently.
