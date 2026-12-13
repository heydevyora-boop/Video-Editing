# QC report — listing-02 v5

Deliverable: `renders/listing-02-v5.mp4`
1080x1920, 30 fps, 617 frames, 20.566667 s, H.264 crf 17, AAC 48 kHz mono.

v5 answers three complaints about v4: no music, captions "old-fashioned" /
all one color / all one spot, and a request to use the new reference videos'
caption *technique* (motion, hierarchy) without copying their content.
Audio and caption **sync** themselves were already fixed in v4 and are
unchanged here — this pass only adds music and reworks caption placement,
color and typography.

## 1. Music — synthesized, not sourced

No stock-music host is in this environment's network allowlist, and starting
from an unlicensed file risked a worse problem than silence. So the bed is
a generated warm ambient pad (`scripts/synth_ambient_bed.py`, numpy additive
synthesis, 4-chord progression) rather than a stock track — documented in
`assets/sound-library/music/README.md`, including that a licensed track
should replace it later if the user wants a specific mood.

Measured, not assumed:

| | before ducking | after sidechain ducking |
|---|---|---|
| pause under dialogue | −44.5 dB → | **−53.8 dB** |
| speech region | (music unchanged) | — |

**9.3 dB real ducking depth** under the voice (`sidechaincompress`,
threshold 0.02, ratio 10, attack 6 ms, release 400 ms) — the pad is audible
between lines and recedes when he talks, not just mixed flat underneath.

Final mix (`voice_v4h.wav` + ducked pad, `amix`, duration-locked to picture):
- Integrated loudness **−13.7 LUFS**, LRA 3.0 (unchanged from v4's dialogue-only mix)
- True peak **−1.0 dBFS**
- **0 / 987,200 samples clipped** (checked directly in numpy, not inferred from LUFS)
- Duration exactly `20.566667 s`, matching the picture frame-for-frame

## 2. Captions — reorganized and redesigned

### Placement: shot-grounded zones, not per-word
v4 picked a zone per *word*. v5 picks one zone per *shot* (base interview /
facade cutaway / base / capital cutaway / cornice cutaway / base), so a zone
only changes at an actual cut — captions stay still through the middle of a
sentence and move only when the picture does.

### Lead-ins now anchor to their hero word
Per `styles/barsol-media.md`'s own rule ("setup phrase sits just above or
below the hero word"), four lead-in phrases (`we are`, `we manufacture`,
`at our`, `are you making`) try to place directly adjacent to the hero word
they introduce, checked against that lead-in's *own* frame window for
face-safety (not the hero's). **3 of 4 anchored**; `are you making` couldn't
clear either side without crossing title-safe bounds or the head, and
correctly fell back to its independently-safe zone placement — this is the
solver's designed fallback working, not a bug.

### Two new hierarchy markers
- **`listItem`** — a bullet prefix on 9 words forming two enumerated lists
  (`villas, hotels, resorts, banquet halls` / `pillars, columns, capitals,
  brackets, cornices`), rendered by the Remotion component so real-width
  measurement keeps working.
- **`accent`** — an animated underline bar on 7 true headline words
  (`hi ujjain, neoclassical, mansions, devyora, grc & frp, 60,000 sq ft,
  25+ years`).

### A measurement puzzle, resolved (not a rendering bug)
Mid-build, remeasuring showed the accent bar adding height for some accented
words (`neoclassical`, `mansions`) but apparently nothing for others
(`devyora`, `hi ujjain`, `grc & frp`, `25+ years`). Investigated rather than
assumed fixed:
- First found a real bug — the scratchpad Remotion project's `Captions.tsx`
  had gone stale (missing the `listItem`/`accent` code entirely) while the
  repo's canonical copy had it; every v5 render up to that point had silently
  shipped undecorated captions. Fixed by re-syncing the file.
- After the fix, the *same* uneven pattern persisted even on a clean re-render
  with the bundler cache cleared — so it wasn't the stale-component bug.
  Pulled raw alpha-channel row profiles and found the real explanation: words
  with descenders (`y`, `j`, `g`, `q`) already have glyph tails reaching down
  to about where the accent bar sits, so the bar renders correctly (confirmed
  by eye on manual stills of all three) but doesn't *extend* the measured
  bounding box past what the descender already occupied. `neoclassical` has
  no descender, so its bar shows a clean gap and a clear height increase.
  Nothing was broken; the bounding-box metric just isn't sensitive to an
  overlap that was never a safety or layout risk.

## 3. Face-safety — re-verified against the actual rendered layer

Re-ran the full solve → measure → render → check chain end to end after the
component fix (metrics, placement, and the 617-frame caption layer were all
rebuilt, not reused from the earlier broken run):

- **617 / 617 frames checked, 0 frames with any overlap, worst overlap 0 px**
  (`scripts/caption_facesafe.py`, run against the actual rendered caption
  layer's alpha channel, not the plan)

## 4. Composite reconstruction note

v5's base picture (punch-ins, grade, the 3 architectural cutaways) is
unchanged from v4 — rebuilt from `edited/listing-02/plan-base.json` and
`cutaways.json` rather than copied, to key in the new caption layer and new
audio. Verified against the original v4 render before trusting it: sampled a
caption-free frame from both and the visual match is exact (the ~2.7/255
mean pixel difference is independent H.264 encode noise, not a composition
error — confirmed by eye, not just the number).

## Carried over from v4 — still open

1. **First word ("Ujjain") is still not certain.** Seven transcription passes
   gave varying results; "Ujjain" has the highest confidence (0.70) and is
   what's shipped, but this is the video's first word — worth confirming.
2. **Residual mic hiss.** The lav wasn't actually recording — gain was
   recovered with +28 dB make-up gain, which is as far as it can go without
   the voice turning glassy. A re-shoot with a working lav would fix this at
   the source.
3. **The 3 architectural cutaway plates are AI-generated**, illustrating the
   product category, not Devyora's real work. A 4th (factory interior) was
   generated and deliberately rejected for being generic industrial, not a
   GRC workshop — that line stays on the speaker rather than show a fake
   building for a specific factual claim.
4. **Music is synthesized, not licensed.** Fine as a placeholder; swap for a
   licensed track if a specific mood/genre is wanted.
