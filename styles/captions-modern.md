# Caption system: text-behind-subject

Derived from frame-by-frame analysis of two reference clips
(`assets/references/ref-c.mp4`, `ref-d.mp4`). This is a **caption system**, not
a whole style — it layers on top of a style's cut and grade (it is currently
used with the Barsol Media cut on `listing-01`).

## The defining technique

The hero word is drawn **behind the subject**, occluded by their head and
shoulders. That one choice is what separates this look from older caption
styles, and it is why the text can sit across the middle of frame — exactly
where a talking head's face is — without ever covering the face.

It requires a per-frame alpha matte of the subject. `scripts/matte.py` produces
one with RobustVideoMatting; `scripts/assemble.py` composites it when the edit
plan carries a `matte` block:

```json
"matte": {"source": "edited/<id>/alpha-matte.mkv", "feather": 0.6}
```

The picture is split: captions are drawn on one copy, the matted subject is
laid back over the top. Store the matte **losslessly** (FFV1 gray) — a lossy
matte makes "fully opaque" slightly less than opaque.

## Typography

Two tiers only. There is no third tier and no brand tag in this system.

1. **Hero word** — one word (or a two-word unit) per beat, **lowercase**, heavy
   neutral grotesque (Inter ExtraBold matches the reference closely; it is not
   a geometric like Poppins — the bowls are not circular). Fills 70-78 % of
   frame width. Fill is a pale butter cream — sampled from the reference as
   **#D6DA9A**, used here as `0xDDE0A8@0.93`. Slightly translucent, so the
   background reads faintly through it.
2. **Lead-in** — the connective words ("are you making", "we are"), small
   white medium-weight sans, roughly 1/4 the hero size, sitting directly above.

**No outlines.** A heavy black border is the single thing that most makes
captions look dated. Separation comes from a soft shadow at ~22 % opacity and
from the cream fill itself, nothing more.

Acronyms and numerals keep their own case (`GRC`, `FRP`, `60,000+`, `25+ years`)
— lowercase is for words, not for everything.

## Placement — measure, don't guess

- **Hero band**: positioned to cross the subject from forehead to chin, so the
  matte occludes its middle. On `listing-01` that is y 31 %-45.5 %.
- **Lead-in band**: must sit **above the subject's silhouette crown**, or the
  head swallows it. Measure the crown from the matte itself rather than
  assuming — on `listing-01` the hair peaks at **24.3 %**, and an earlier pass
  that placed the lead-in at 27.9 % left "we are" almost entirely hidden.
- Short lead-in phrases are the risky ones: a long phrase peeks out either side
  of the head, a two-word one does not.

## Animation

Each element drifts up ~14 px and fades in over ~100 ms, then settles. Softer
than a hard pop — the reference captions arrive rather than snap.

## Verifying face-safety

Because the subject is composited on top, the face cannot be covered — but
prove it rather than asserting it. Comparing two separate H.264 renders will
**not** work: re-encode noise between them is larger than any bleed and reads
as a false positive. Render both variants losslessly with captions as the only
variable, then diff inside the eroded matte interior. The answer should be
exactly 0.
