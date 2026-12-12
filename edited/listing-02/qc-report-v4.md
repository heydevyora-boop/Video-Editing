# listing-02 v4 — QC record

Deliverable: `renders/listing-02-v4.mp4`
1080x1920, 30 fps, 617 frames, 20.566667 s, H.264 crf 17, AAC 48 kHz mono.

v4 addresses three things that were wrong with v3: the audio, caption sync,
and caption placement. What follows is what was measured, including the
checks that failed first.

## 1. Audio

v3 used DeepFilterNet3 at its defaults. v4 enables the model's **post-filter**,
which turned out to be a large free win rather than a trade-off. Measured on
the real pauses and speech of the edit window (raw 20.45-41.02 s), per band:

| band (Hz) | pause: v3 | pause: v4 | speech: v3 | speech: v4 |
|---|---|---|---|---|
| 160-300 | -13.1 | **-36.2** | 39.4 | 40.5 |
| 300-800 | -18.5 | **-40.1** | 39.7 | 40.2 |
| 800-2000 | -25.2 | **-45.8** | 24.8 | 25.2 |
| 2000-4000 | -30.1 | **-42.5** | 15.3 | 16.2 |
| 4000-8000 | -33.7 | **-47.4** | -2.6 | -3.8 |

20-24 dB less noise through the core speech bands, with the speech itself
*louder*, not quieter. Broadband pause floor: v3 -54.6 dB, v4 **-59.3 dB**.

Two candidates were built and compared, not guessed between: `G` (post-filter,
v3's EQ tail) and `H` (post-filter, relaxed HF — lowpass 14 kHz instead of
11 kHz, -3 dB shelf at 10.5 kHz instead of -6 dB at 9 kHz). `H` shipped: it
keeps 4 dB more of the voice's own top end (8-12 kHz speech -6.0 vs -10.4),
which is what stops it sounding muffled, and it scored the **highest ASR mean
confidence of any candidate tried** (0.815, against v3's chain at 0.799 and
even the unprocessed-but-gained reference at 0.805).

That ASR check is not decoration. An earlier v4 attempt (double DeepFilterNet
+ afftdn) posted the best noise numbers of all and was rejected because
transcribing it produced hallucinated nonsense — the chain was deleting speech
along with noise. Noise metrics alone cannot see that; intelligibility can.

Final master: -13.7 LUFS integrated, LRA 3.0, true peak -1.5 dBFS, 48 kHz.

## 2. Caption sync

v3's captions were timed from a transcript of a differently-trimmed file and
ran 0.5-1.35 s early on five lines. v4's are timed from a transcript of the
**shipping master itself**, so there is no offset to get wrong.

Verified by transcribing the delivered MP4's own audio and comparing each
caption's start to the spoken word:

- 18 of 21 captions matched a spoken word; **17 land within 0.04 s**.
- `we manufacture` was 0.20 s late and was pulled to 8.14 s (`devyora`
  shortened to 8.12 s to make room). Re-rendered after the fix.
- The 3 unmatched lines are the 3 ASR corrections listed in `captions-v4.json`
  (`neoclassical`, `devyora`, `cornices`) — the recogniser hears "new
  classical", "deviant" and "forms", so there is no token to match against.

## 3. Caption placement

v3 composited captions *behind* the subject. On this footage the subject's
silhouette starts at y=0.23 and runs to the bottom edge nearly edge to edge,
so there was almost nowhere for text to be except a thin strip above his head
— which is why words rendered as `u__ain` and `de__ora`. v4 composites in
front and solves placement so text never lands on his head.

- **Width is measured, not estimated.** Character-count estimates were off by
  -19% to +15% and put 6 of 21 captions outside the title-safe box.
  `scripts/measure_captions.py` renders each line and measures its real alpha
  box; `scripts/place_captions.py --metrics` plans against that, plus a 2%
  edge reserve for the anti-aliased shadow.
- **All 21 captions verified inside the title-safe box** (x 0.055-0.945,
  y 0.105-0.835) by measuring the rendered alpha, not by trusting the plan.
- Positions span x 0.124-0.865 and y 0.165-0.710 across four zones, with no
  zone used twice in a row. The `upper` zone (0.215-0.350) collides with his
  head on every frame, so captions assigned there fall back and say so.
- Four colours (cream / gold / warm / soft white) and six entrance motions
  (rise, drop, pop, slideL, slideR, fade).

## 4. Face safety — failed first, then fixed

`scripts/caption_facesafe.py` reads the caption layer's **own alpha channel**
against the head region (matte head band unioned with the YuNet face box),
frame by frame.

First run: **FAIL — 7 frames, worst 62,244 px of text across his face.**

Root cause: `place_captions.py` seeked with `CAP_PROP_POS_FRAMES` to read each
caption's frame range from the matte. Seeking into a compressed stream lands
on the wrong frame, so the solver was reading the wrong frames and clearing
positions that were not clear. It reported `capitals` as "clear" on a range
where his head was plainly present.

This is the same seeking mistake already recorded in the skill's QC notes —
it had been fixed in the *verification* code and then repeated in the
*planning* code. `forbidden_union` now reads the matte through once,
sequentially, and keeps per-frame rectangles.

Final run, on the shipped caption layer:

```
frames checked       : 617
caption pixels drawn : 29,264,801
frames with overlap  : 0
worst overlap        : 0 px
RESULT: PASS
```

Report: `qc-reports/listing-02-v4-facesafe.json`.

## 5. Other defects found and fixed this pass

- **Remotion exited 0 on a fatal render error.** `--pixel-format=yuva444p10le`
  without `--image-format=png` fails with a clear message but returns success,
  so the background task reported "completed" with no file written. Output
  existence and frame count are now checked explicitly.

## Known limitations — unchanged from v3, stated again

1. **The name in the first line is genuinely ambiguous.** Seven transcription
   passes over the same audio produced "Ujjain" (p=0.70), "Vijay" (0.53-0.68),
   "Pooja" (0.53) and "Ajay". The highest-confidence reading, from the
   least-processed audio, is "Ujjain", and that is what ships — but it is the
   first word of the video and worth confirming. One line in
   `captions-v4.json`, then a re-render.
2. **Residual hiss remains.** The lav mic was on him but not recording; the
   usable audio needed +28 dB of gain, which lifts the room with it. v4 is far
   cleaner than v3, but a re-shoot with the lav actually feeding the recorder
   is the real fix.
3. **The three architectural cutaways are AI-generated plates.** They show the
   product *category*, not Devyora's own work. For a client-facing post,
   real product photography should replace them.
4. **No music.** `assets/sound-library/` is empty; the track is dialogue only.
5. **Platform UI will cover some text.** Instagram Reels overlays roughly the
   top 10-12% and bottom 18-20%. Captions sit within y 0.105-0.835, so the
   `top` zone (y~0.165) is close to the Reels header. A platform-safe variant
   that drops the top zone is a re-solve away.
