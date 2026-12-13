# devyora-grc revision 2 — QC

Deliverable: `renders/devyora-grc-v2.mp4` — 1080x1920, 30 fps, 626 frames,
20.866667 s, H.264 yuv420p + AAC 192k 48 kHz stereo, 14,720,338 bytes.
Aggregate verdict: **approved** (`qc-reports/devyora-grc-v2.json`),
`facesafe_checks_run: ['caption_facesafe']`, `missing_evidence: []`.

Everything below is measured on the rendered file or on the exact stems that
went into it, not on the plan. Where a number is compared against revision 1,
revision 1 was re-measured here with the same code rather than quoted from
its own report.

## The four changes that were asked for

### 1. Cut-out look

| | rev 1 | rev 2 |
|---|---|---|
| subject luma | 74.8 | 108.3 |
| room luma | 25.1 | 100.1 |
| subject vs room | **+9.5 dB** | **+0.7 dB** |
| subject pixels above the room's 99th percentile | **34.7%** | **0.3%** |

This was the whole defect. A subject three times brighter than the room he is
sitting in reads as two images however good the matte is.

Edge treatment, measured on the soft band (alpha 0.25–0.75):

* Soft-edge luma sits at most **7.1 luma units of 255 (2.8%)** outside the
  range spanned by the subject's interior and the room — that is the light
  wrap, and it is well under a visible halo.
* Green dominance in the soft band: mean **+0.9**, worst **+1.8** of 255. No
  spill from the original garden survives.

The "soft edge must sit *between* foreground and background luma" test used
in revision 1 was **retired, not failed-and-ignored**. It passed 16/16 then
because the subject/room gap was 48.9 luma units wide. That gap is now 8.5
units, so the test's window is too narrow to mean anything, and it reported
2/16 on a composite that is visibly better. The excess-in-luma-units figure
above replaces it.

### 2. The "hi ujjain" caption

Lone-word centring, measured on the rendered caption layer (solid glyphs):

| frame | rev 1 | rev 2 |
|---|---|---|
| 18 | 37.5% | **49.0%** |
| 20 | 37.5% | **49.0%** |
| 24 | 37.5% | **49.0%** |
| 26 | 37.5% | 40.1% (mid-move) |
| 34 | 49.0% | 49.0% |

Glyph extents over all 626 frames: **x 6.6%–92.9%, y 10.8%–78.7%** — inside
the 5–95% title-safe box, and identical to revision 1's bounds.

Two bugs were introduced by this change and caught before delivery by
diffing the rendered sequence against revision 1's rather than trusting the
centring number: the word gap collapsed to a quarter of its size
("wemanufacture"), and all 39 word widths had been measured in a fallback
font. Both are written up in `pipeline.md` §R2.2.

### 3. Dull background

| | rev 1 | rev 2 |
|---|---|---|
| plate luma median | 52.2 | **93.3** |
| caption contrast, median | 10.07:1 | 8.70:1 |
| caption contrast, minimum | 6.53:1 | **6.11:1** |
| samples below 4.5:1 | 0 / 34 | **0 / 34** |

The room is 79% brighter and every one of 34 sampled captions still clears
4.5:1 against its own shadowed surround, with the caption design untouched.
Contrast is lower than revision 1, as it has to be — revision 1 bought its
contrast by crushing the picture, which is what the complaint was about.

Lighting agreement on the final render: face brighter on the left in
**11/11** sampled frames (mean L−R +12.8); room brighter on the left in 9/11
(mean L−R +0.3). Skin R/B 1.860 against room R/B 1.615 — skin now reads
warmer than the plaster, which is the right way round for a daylit white
room.

### 4. Outside noise

* Voice band 300–3400 Hz: **unchanged**, 0.0 dB.
* Hiss under speech, 4–16 kHz: **−40.3 → −51.6 dB**, an 11.3 dB reduction.
* Sibilance: −1.0 dB.
* Between words: −63.7 → −82.1 dB, with the kept speech bit-identical
  (correlation 1.000000).

Honest qualification: measured in the finished mix, the between-words gating
is **inaudible**, because the music bed in those gaps sits at −31 to −37 dB
while what the gate removes sits at −67 to −177 dB. The audible improvement
is the 11.3 dB taken out from under his voice, not the gating.

## Standing checks

| check | result |
|---|---|
| caption face-safety | **PASS** — 626 frames, 46,350,812 caption pixels drawn, **0 frames with any overlap**, worst overlap 0 px |
| caption sync vs deliverable | **PASS** — 39 captions |
| caption sync vs dialogue stem (stricter) | **PASS** — 5 flagged onsets all land on a +62 to +82 dB attack |
| matte flicker | **PASS** |
| subject quality | **PASS** (matte-vs-SAM-box agreement not checked — no tracks.json; recorded as not-checked, not as passed) |
| audio | **PASS** — −14.0 LUFS, true peak −4.0 dBFS, LRA 2.1, **0 samples at full scale** |
| music ducking | 7.0 dB, measured on the ducked stem tapped straight out of the filter graph |
| render integrity | **PASS** — 1080x1920, 9:16, 30 fps, 626 frames, 20.866667 s, h264 + aac 48 kHz stereo |
| temporal stability | composite **19.6% steadier** than the source plate; final render +35.8% from deliberate grain |

## What is still limited

1. **"Ujjain" is still unverified** and is the first word on screen. Seven ASR
   passes gave "Ujjain" (p=0.70, highest), "Vijay", "Pooja", "Ajay". One line
   in `beats.json` and a re-render if it is wrong.
2. **0.4 s of real speech at ~6.28–6.70 s still has no caption.** Five ASR
   probes disagreed completely; the only repeated reading was "in our/your
   area" (2 of 5), all low confidence. It cannot be settled by measurement.
3. **The background is AI-generated** (SD 1.5, local ComfyUI). It is a
   plausible neoclassical interior, not a Devyora location.
4. **The music is synthesized locally**, not licensed stock — no music host is
   reachable under this container's network policy.
5. **Residual hiss has not been eliminated, only reduced.** The lav was
   recording at near-nothing and needed about 28 dB of makeup gain. The honest
   fix is a re-shoot with the mic actually feeding the recorder.
6. **The expander adds about 1 dB of high-frequency level jitter** (3.81 →
   4.71 dB across steadily-voiced frames) in exchange for 11.3 dB of hiss.
   There is no way to listen to this in this container; the trade is stated
   rather than assumed to be inaudible.
