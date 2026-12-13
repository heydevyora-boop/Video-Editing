# Caption system: placed kinetic captions

Derived from frame-by-frame analysis of two reference clips
(`assets/references/ref-c.mp4`, `ref-d.mp4`). This is a **caption system**, not
a whole style — it layers on top of a style's cut and grade.

## The two techniques, and when each applies

The references do something specific: the hero word is drawn **behind the
subject**, occluded by their head and shoulders. That is what lets text sit
across the middle of frame without ever covering a face, and it reads as
expensive.

It only works when the subject leaves usable background. Measure before
committing to it. On `listing-02` the subject's silhouette starts at y=0.23
and runs to the bottom edge, nearly edge to edge horizontally — so
behind-compositing left nothing but a thin strip above his head, and words
placed anywhere else came out as `u__ain` and `de__ora`. Text that is
*supposed* to be partly hidden and text that is *accidentally* unreadable
look identical to a viewer; the second is just a bug.

So:

- **Subject leaves real background** (wider framing, subject off to one side)
  → composite behind, per `scripts/composite_text_behind.py`. Keep the matte
  lossless (FFV1 gray) — a lossy matte makes "fully opaque" slightly less
  than opaque — and regenerate PTS on every layer (`setpts=N/FRAME_RATE/TB`),
  or an `overlay` will pair a frame with a stale matte.
- **Subject fills the frame** → composite in front, and solve placement so
  the text never lands on the head. This is the `listing-02` case.

Either way the placement problem is the same, and it is not a thing to
eyeball.

## Placement is measured, never guessed

`scripts/place_captions.py` decides where each caption goes by measuring the
frames that caption will actually be on screen for:

1. `scripts/facetrack.py` runs YuNet over the cut to get a per-frame face box,
   padded upward for hair and forehead, with short gaps bridged.
2. The solver unions those boxes with a head region derived from the verified
   alpha matte. Both, deliberately: the detector false-positives on
   architecture during cutaways, and the matte alone can't tell head from
   shoulder. Belt and braces.
3. `scripts/measure_captions.py` renders each line and measures its real alpha
   bounding box, so the solver knows the true width. Character-count estimates
   are off by -19%..+15% — enough on their own to push a line off frame.
4. A candidate position is rejected outright if a single head pixel falls
   inside its padded box.

A caption that cannot be placed is reported as an error, not quietly shoved
somewhere. That is the point: if there is nowhere clear, the fix is to shorten
the line, drop a tier, or cut away — not to let the renderer decide.

## Movement around the frame

Captions must not all stack in one band — that is the single clearest tell of
a template. The spec names a **zone** per caption (`top`, `upper`, `mid`,
`lower`) and the solver finds clear space inside it, falling back to the
nearest other zone and saying so when the preferred one is blocked.

Zones exist because the obvious alternative is worse. Letting the solver simply
maximise distance from the previous caption does produce variety, but it
thrashes top-bottom-top-bottom twice a second, which reads as a glitch rather
than a decision. Vary deliberately: no zone twice in a row, and let the four
share the load.

Expect some zones to be unavailable on a given cut. On `listing-02` the
`upper` zone (0.215-0.350) collides with his head on every frame, so every
caption assigned to it falls back — that is the system working, not failing.

### Assign the zone per shot, not per word

A zone is still a per-caption field, but choose it by *shot*, not by eye per
word. The failure mode this avoids: four words of one uninterrupted sentence,
spoken over one unbroken shot, independently assigned four different zones.
Nothing on screen changed to justify that — the picture is static and the text
is teleporting around it, which reads as noise, not design.

Instead, break the timeline into its real shot segments (the base interview
plus however many cutaways) and give every caption that falls inside one
segment the same zone. A zone then only changes when the picture does — at an
actual cut — which is also the one moment a viewer's eye naturally resets, so
the jump never reads as arbitrary. On `listing-02` this produced six segments
(base / facade cutaway / base / capital cutaway / cornice cutaway / base) and
six zones, each held for every caption inside it. A caption whose own window
straddles a cut is still safe either way — the solver's head check unions
every frame in its range regardless of which zone it nominally belongs to —
it just gets assigned by whichever shot its midpoint falls in.

This is also where the normally-unusable `upper` zone earns its keep: assign
it to a cutaway segment, where there is no head to collide with at all.

## Lead-ins anchor to the word they introduce

Barsol's own spec for the setup-phrase tier is explicit: it "sits just above
or below the hero word to complete the sentence." A lead-in solved
independently of its hero — correct, safe, but in an unrelated part of the
frame — technically satisfies every rule here and still fails that one.

A lead-in caption can carry `"anchorTo": "<hero text>"`. The solver places
every other caption first (hero included), then revisits anchored captions and
tries to put each one directly above or below its named hero — same
horizontal center, whichever side clears both the title-safe box and that
*lead-in's own* head region (it runs at a different timestamp than the hero
and can have a different frame to avoid). If neither side is clear it keeps
the zone-search placement already computed, which is always safe; anchoring
is a visual refinement on top of a safe fallback, never a precondition for one.
On `listing-02`, three of four lead-ins anchored directly to their hero; the
fourth ("are you making") fell back to its zone placement because both sides
of "neoclassical" were blocked — correct behavior, not a bug to chase.

## Entrance motion

Each line gets its own entrance so consecutive words don't arrive identically:
`rise`, `drop`, `pop`, `slideL`, `slideR`, `fade`. All read the same spring
curve, so the timing stays consistent while the direction differs, and all
carry a slow drift over the caption's life so nothing sits dead-still.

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

### Two hierarchy markers, used on top of the two tiers

Both are opt-in per caption and grounded in the same Barsol spec rather than
invented from nothing — and a word gets at most one, never both, since they
make different claims about the word.

- **`listItem`** — a small bullet before the word, for when several captions
  in a row genuinely are one enumerated list ("villas, hotels, resorts,
  banquet halls"). Without it, four unrelated-looking words flying past in
  half a second leave the viewer to work out they belong together; the bullet
  just says so directly.
- **`accent`** — a thin underline that grows in beneath a true headline word,
  using the same spring as its entrance so it never looks bolted on
  afterward. This is Barsol's hero-word tier — "the single warm accent color
  is what keeps it feeling premium" — carried into a lowercase, no-outline
  system that doesn't have the heavy uppercase treatment left to do that job.

Both are rendered by the Remotion component itself (`listItem` prepends a `•`
span, `accent` draws the bar), not baked into the caption's `text` string —
so `text` always stays exactly the spoken word (useful for sync-checking
against a transcript) and `scripts/measure_captions.py`, which renders the
real component, still measures the true width/height including whichever
decoration is on.

## Timing — forced alignment, not raw ASR or eyeballing

Every word's `start`/`end` must come from `scripts/caption_align.py`
(WhisperX forced alignment against the human-verified transcript), not from
Whisper's own ASR timestamps and not from eyeballing a waveform.

Two real problems surfaced by actually running this check against the
listing-02 captions that had shipped before this tool existed — kept here
because they're exactly the class of bug forced alignment is for, not
because listing-02 itself matters:

- **Timing drift.** The shipped caption for "devyora" ran 7.32–8.12s; forced
  alignment places the word itself at 7.74–8.06s — the caption was appearing
  0.42s *before* he says it. "we manufacture" switched to the next caption at
  8.72s while forced alignment shows "manufacture" was still being spoken
  until 9.05s. Both are the kind of drift a viewer feels as "captions don't
  match what he's saying" without being able to say why.
- **A silently dropped word.** "in-house" was in the human-verified
  script (`In-house at our 60,000+ sq ft facility,`) but vanished from the
  shipped captions entirely during an earlier edit of the lead-in phrase —
  nothing caught it because nothing was checking caption text against the
  transcript word-for-word. Forced alignment makes this class of bug
  structural, not just avoidable: if a script word has nowhere to go in the
  caption list, that's visible immediately instead of silently shipping.

Workflow: take the human-verified line-by-line script with rough
segment-level timing (doesn't need to be exact — a few seconds of slack is
fine, forced alignment finds the real boundaries), run
`scripts/caption_align.py <audio> <segments.json> <words.json>`, and build
the tiered caption groupings (hero/mid/small, list accents, etc.) from the
resulting word-level timestamps — never from Whisper's raw per-word ASR
output, which carries whatever timing error came with the word it originally
(mis)heard.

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
