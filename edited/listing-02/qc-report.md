# QC — listing-02 v3

**Render:** `renders/listing-02-v3.mp4` · 1080×1920 · 30 fps · 617 frames · 20.567 s · H.264 5.6 Mb/s · AAC 48 kHz mono

Every number below was measured on the delivered file (or on lossless renders of
its exact inputs), not on the plan.

---

## 1. Face safety — PASS

The hard rule for this skill is that text never covers the face. With
text-behind-subject that is a property of the composite, so it is verified by
rendering the composite twice — identical except the caption layer is blanked —
both **lossless**, and diffing them inside the subject's eroded interior.

| | |
|---|---|
| frames compared | 617 |
| subject-interior pixels | 276,817,129 |
| mean difference | 0.000000 / 255 |
| max difference | **2 / 255** (frame 105) |
| tolerance | 4 / 255 |
| offending frames | **0** |

2/255 is `overlay`'s RGB round-trip rounding. For scale, caption text actually
touching skin measured **172/255** during the investigation below — roughly two
orders of magnitude larger, so the tolerance is not covering anything up.

Report: `qc-reports/listing-02-facesafe.json`

### A real defect this caught

The first run returned **172/255 on frame 539**, not a pass. Investigation:

- The bled pixels sat where `matte[539]` was **fully opaque (255)**, so the
  subject should have covered them completely.
- `matte[537]` and `[538]` were transparent at those same pixels.
- Root cause: `matte.mkv` carries Matroska's default **1/1000 timebase**, so
  frame 539's PTS rounds to 17.967 s while the base frame sits at 17.9667 s.
  The matte arrives 0.33 ms late and `overlay` reuses the previous matte frame.
- **205 of 617 frames** were consuming a stale matte. It was only *visible* at
  frame 539, two frames after a cut, where the silhouette had jumped and a
  caption happened to overlap the new position.

Fixed by regenerating PTS from frame index (`setpts=N/FRAME_RATE/TB`) on every
layer, in `scripts/composite_text_behind.py`. Re-measured: 0 offending frames.

## 2. Audio — PASS

Chain: gain-match → **DeepFilterNet3** voice isolation → EQ / de-ess /
compression → two-pass `loudnorm` → resample to 48 kHz → trim + fades.

| | Final render | Gain-matched raw |
|---|---|---|
| pause @ 2.85 s | **−71.3 dB** | −35.3 dB |
| pause @ 12.28 s | **−64.5 dB** | −34.4 dB |
| pause @ 15.28 s | **−67.5 dB** | −33.9 dB |
| speech @ 6.50 s | −14.7 dB | — |

Background drops **30–36 dB** in the pauses; speech-to-pause separation is
**56.6 dB**. Integrated **−14.0 LUFS**, LRA 3.0 LU, true peak **−1.5 dBFS** —
on target for social delivery, and matching both reference clips (−14.0/−14.1).

Pause timestamps were taken from `silencedetect` **on the output**, not carried
over from the raw timeline — the edit re-times everything, and an earlier check
that reused raw timestamps measured speech while labelling it a pause.

### Two defects this caught

1. **192 kHz master muxed as 96 kHz AAC.** `loudnorm` runs its second pass at
   192 kHz and leaves the output there. Fixed with an explicit
   `aresample=48000` before encoding.
2. **Audio 0.63 s longer than the picture**, because the composite muxed the
   untrimmed master instead of the plan's window. Adding `-shortest` then
   truncated the *picture* to 615 frames, because the plan's window (20.5 s)
   was itself 2 frames shorter than the picture. The window was corrected to
   span exactly 617 frames.

## 3. Cutaways — PASS

Picture-only: the dialogue runs unbroken underneath, so there are no clicks at
the cuts and no lip-sync drift.

| frames | time | plate | over the line |
|---|---|---|---|
| 122–160 | 4.07–5.33 s | facade | "villas, hotels, resorts or banquet halls?" |
| 358–393 | 11.93–13.10 s | capital | "columns, capitals," |
| 394–432 | 13.13–14.40 s | cornice | "brackets, cornices — everything." |

3.80 s of 20.57 s (18.5%). Capital and cornice are deliberately adjacent
(393 → 394) so they read as one 2.5 s product montage with an internal cut.

Verified **sequentially across all 617 frames** (not by seeking — seeking into
H.264 is unreliable and produced three false readings): every frame inside a
cutaway has its picture replaced *and* its matte blanked; every frame outside is
untouched. **0 mismatches.** Mean difference inside cutaways 57.8, outside 0.78
(re-encode noise).

### A real defect this caught

The first implementation used `overlay=enable='between(n,a,b)'`. Only **18 of
114** cutaway frames were actually replaced — `overlay` pairs inputs by
timestamp, and a secondary input starting partway through the timeline does not
advance in step with the main one. Replaced with `select` + `concat`, where each
segment is an explicit frame range.

### Grade match

Plates were graded to the footage before cutting in, per channel:

| plate | before | after | target |
|---|---|---|---|
| facade | lum 135.7, R/B 1.222 | lum 85.8, R/B 1.691 | lum 87.6, R/B 1.677 |
| capital | lum 125.0, R/B 1.188 | lum 86.1, R/B 1.693 | — |
| cornice | lum 130.3, R/B 1.277 | lum 86.8, R/B 1.683 | — |

Each gets a slow 6% push so it does not read as a freeze-frame.

## 4. Rejected — the factory plate

A fourth cutaway was generated for *"in-house at our 60,000+ sq ft facility"*
and **rejected**. The plate came out as a generic heavy-industrial assembly line
— conveyors, overhead pipework — which is neither a GRC moulding workshop nor
Devyora's actual premises. Illustrating a specific factual claim about a real
business with a fabricated building is not a style decision, so that line stays
on the speaker, where his delivery carries it anyway.

## 5. Known limitations

- **The three architectural plates are AI-generated and illustrative.** They
  depict the *category* of product being named (classical portico, carved
  capital, cornice return), not Devyora's own work. For a client-facing post,
  swap in real product photography.
- **Residual hiss.** The lav was on him but recording at near-nothing, so the
  voice needed ~30 dB of gain, which lifts the room with it. DeepFilterNet3
  removes most of it; a clean re-record would remove the need.
- **No music.** `assets/sound-library/` is empty, so the mix is dialogue only.
- **Platform-safe margins not applied.** Setup phrases sit at 3.8–7.4% height;
  Reels/Shorts overlay roughly the top 10–12%. The hero words are clear. A
  platform-safe variant would need the setup tier dropped or the framing changed.
- **Three transcript words were corrected by hand** from low-confidence Whisper
  output: *Devyora* (heard "devoured"), *cornices* ("corners", 0.07),
  *in-house* ("in support", 0.07). Worth a read-through.
