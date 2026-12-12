---
name: motion-design
description: Builds the Remotion composition — composites matted subjects over generated backgrounds, places animated typography/titles, applies transitions between scenes, and displays captions. Use after video-matting, background-generation and speech-captions have produced their layers, before audio-design and render-export.
---

This is the assembly stage: every visual layer other skills produced
(`video-matting`'s foreground+alpha, `background-generation`'s backgrounds,
`speech-captions`' captions, the original footage for scenes with no
segmentation/background work) gets composed into one Remotion project under
`projects/<project-id>/remotion/`.

You work mostly by loading the vendored Remotion skills for the specific task at
hand rather than re-deriving Remotion knowledge here:

- **New project / no Remotion project yet**: load `remotion-create`'s `REFERENCE.md`.
- **Composing layers, transitions, timing, color-correction, sequencing multiple
  scenes, animated titles/typography**: load `remotion-markup`'s `REFERENCE.md`
  and the specific topic file it points to (`transitions.md`, `timing.md`,
  `sequencing.md`, `color-correction.md`, `text-highlights.md`,
  `multi-scene-video.md`, `video-editing.md`, etc.).
- **Compositing the matted subject over a generated background**: load
  `remotion-markup`'s `video-matting.md` for the stacking/alignment rules — but
  see the note in `video-matting`'s own SKILL.md: skip its "Generate the layers"
  step, since `video-matting` already produced `foreground`/`alpha` via RVM; go
  straight to "Compose the result".
- **Displaying the transcript as on-screen captions**: load
  `remotion-captions`'s `display-captions.md`, feeding it
  `projects/<project-id>/captions/captions.json`.
- **Getting durations/dimensions of an input to size a composition**: load
  `remotion-multimedia`'s `get-video-duration.md` / `get-video-dimensions.md` /
  `get-audio-duration.md`.
- **After you're done arranging things**: load `remotion-best-practices` as the
  router for anything not covered above, and open Remotion Studio
  (`remotion-studio`'s `REFERENCE.md`) so the user can preview/steer before final
  render — unless the user explicitly only wants the final file and no preview step.

## Composition plan

1. Read `manifest.json` for `brief.aspect_ratio`/`target_duration_s`, and
   `video-analysis`'s scene list for per-scene durations/order.
2. For each scene, decide the layer stack bottom-to-top: generated background (if
   any) → original/base video (if the background is kept, this is the only visual
   layer) → matted foreground (if segmented) → captions → titles/graphics. Follow
   `remotion-markup`'s stacking guidance for whichever combination applies.
3. Sequence scenes in composition order per `remotion-markup`'s
   `multi-scene-video.md` / `sequencing.md`, applying transitions
   (`transitions.md`) between cuts per the brief's style (hard cuts for a
   documentary feel, cross-dissolve/wipe for a more produced look — pick something
   reasonable if the brief doesn't say, don't ask over a default this minor).
4. Apply any requested titles/lower-thirds/animated typography using
   `text-highlights.md`/the general markup patterns, matching fonts from
   `assets/fonts/` and the brief's style.
5. Keep the original audio track muted on any video layer that has one if
   `audio-design` is going to supply the mix — don't double up audio here; that
   skill owns final audio placement.

## Reusable setups

Save a composition's structure (not its per-project content) as a preset under
`assets/templates/remotion/<preset-name>/` when it's generic enough to reuse
across projects (e.g. "lower-third caption style", "cinematic background
intro/outro"). Check there first before building a composition from scratch for a
style the pipeline has used before.

## Handing off

Don't render here — `render-export` owns the actual `npx remotion render` /
FFmpeg encode step. This skill's job ends with a composition that previews
correctly in Remotion Studio.

```json
"motion-design": {
  "status": "done",
  "output": "projects/<project-id>/remotion/",
  "composition_id": "<the Remotion composition to render>"
}
```

If Remotion Studio's preview shows something clearly wrong (misaligned layers,
wrong timing, a transition that doesn't read correctly) fix it here before
setting `status: "done"` — don't rely on `quality-control` to catch composition
mistakes that are obvious on preview.
