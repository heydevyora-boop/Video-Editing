# devyora-grc — QC report

Deliverable: `renders/devyora-grc.mp4`
Machine-readable: `qc-reports/devyora-grc.json` (**result: approved**)

Every number below was measured against the rendered file or the exact stem
that went into it, not against the edit plan. Where a check objected, the
objection is written down along with what the follow-up measurement showed.

## Render integrity — PASS

| | |
|---|---|
| Resolution / aspect | 1080x1920, 9:16 |
| Frame rate / count | 30 fps, 626 frames |
| Duration | 20.866667 s (video), 20.864 s (audio) |
| Codecs | H.264 yuv420p + AAC 48 kHz stereo |
| Full decode | clean, no errors, no dropped frames |

## Audio — PASS

| | |
|---|---|
| Integrated loudness | **-14.0 LUFS** (target -14) |
| True peak | -4.1 dBFS |
| Loudness range | 2.1 LU |
| Clipped samples | **0** |

Dialogue stem, measured in real pauses and real speech:

| moment | level |
|---|---|
| pause 3.05–3.25 s | -78.8 dB |
| pause 12.20–12.45 s | -63.3 dB |
| pause 15.35–15.60 s | -77.1 dB |
| speech (4 windows) | -11.9 to -14.4 dB |

Music balance, from the ducked stem tapped out of the mix graph:

| | |
|---|---|
| music in gaps | -32.5 dB |
| music under dialogue | -39.8 dB |
| ducking depth | **7.3 dB** |
| dialogue above ducked music | 26.8 dB |

An earlier mix had the bed 34–48 dB under dialogue, which is effectively
inaudible. Four settings were built and measured before settling here.

## Captions: timing — PASS

39 word captions, checked against the deliverable with `caption_sync.py`.

The check first objected to three captions ("Hi", "at", "with") as starting
inside a detected silence. Measuring the waveform at each showed the opposite:
pre-roll -46 to -61 dB, then a 31–45 dB rise within 60 ms of the captioned
time. The captions sit on the leading edge of each word's own attack;
`silencedetect`'s single -30 dB gate simply has not opened yet, 20–27 ms in,
which is less than one video frame.

`caption_sync.py` now measures that attack as a second step
(`_common.measure_onset_attacks`) and tells the two cases apart. It is not a
waiver: a negative control that shoved captions into the middle of real gaps
still fails, and a caption with no rise behind it still fails.

Because the music bed raises the noise floor and hides some gaps from the
gate, the same check was re-run against the dialogue stem, where nothing can
mask a gap. That run is stricter — 5 silent gaps instead of 3 — and also
passes, with every flagged caption sitting on a 49–73 dB attack:

| caption | time | rise at onset |
|---|---|---|
| Hi | 0.48 s | +48.9 dB |
| mansions | 3.31 s | +72.8 dB |
| capitals | 12.66 s | +60.8 dB |
| at | 15.71 s | +71.0 dB |
| with | 18.49 s | +62.2 dB |

**Beat level** (the blocks as they appear) flags three blocks, and that one is
by design: a block opens 30–50 ms before its first word so the container is
on screen when the word lands. Measured lead-in across all 8 beats: 0, 30, 40,
40, 42, 45, 50, 50 ms — one to one and a half frames, consistent.

## Captions: face safety — PASS

`caption_facesafe.py` reads the caption layer's own alpha — what was actually
drawn, not what the plan asked for — against the subject matte and the face
track, on **every** frame.

| | |
|---|---|
| Frames checked | 626 |
| Caption pixels drawn | 47,481,889 |
| Frames with any overlap | **0** |
| Worst overlap | 0 px |

The head region is the union of the top 24% of the matte's vertical extent and
the detected face box, because the matte alone cannot tell head from shoulder
and the detector both misses frames and fires on architectural detail.

The aggregator was also changed this round: it used to record a missing check
as "skipped, pass", so a report could read **approved** with no face-safety
evidence at all. It now refuses to approve in that case. Verified by hiding
the face-safety report and confirming the verdict flips to `rejected`.

## Captions: legibility — PASS

Contrast measured as WCAG relative luminance of the text core (alpha > 200) in
the deliverable against the same pixels in the plate underneath, at 24
sampled frames across all 8 beats.

| | |
|---|---|
| Median contrast | **9.92:1** |
| Worst | 5.20:1 (t = 3.50 s, beat 3) |
| Samples below 4.5:1 (WCAG AA) | **0** |
| Samples below 3:1 | **0** |

## Matte and composite — PASS

| | |
|---|---|
| Matte flicker, mean frame-to-frame | **0.0010** (threshold 0.08) |
| Matte flicker, max | 0.0054 |
| Sudden-jump frames | **0** |
| Subject coverage | 25.7% of frame |

Temporal stability of the picture itself:

| | mean frame-to-frame luma change |
|---|---|
| source plate | 0.00299 |
| composite, before grain | 0.00252 (**15.6% steadier** than source) |
| final render | 0.00313 (+23.9%, from the deliberate temporal grain) |

The composite is steadier than the original footage, because a warped still
plate moves more smoothly than real wind-blown foliage. The final render lands
back at the source's own level once film grain is added, so nothing strobes.

**Edge quality**, measured inside the soft alpha band (0.02 < A < 0.98) at 16
sampled frames: soft-edge luminance falls between the foreground-side and
background-side luminance on **16/16** frames, which is what a correct alpha
blend must do and what a halo would break. Green dominance in that band is
**negative** (-9.3 to -15.4, i.e. the edge is warm like the room, not green
like the lawn); green-dominant pixels are 0.0002% of the band on average,
0.0034% at worst.

**No garden leaks through.** Across all 626 frames, the maximum
green-dominance in the top 1% of frame is 0, and green-dominant pixels are
0.0088% of the whole clip.

## Lighting match — PASS

Measured on the deliverable at 11 sampled frames, subject and room separately.

| | key light | colour temp (R/B) |
|---|---|---|
| his face | brighter on the **left** in 10/11 frames (mean L-R +16.4) | 1.649 |
| the room | brighter on the **left** in 11/11 frames (mean L-R +7.6) | 1.823 |

They agree on which side the key comes from, and the subject is 0.17 cooler in
R/B than the room — a small difference, and in the direction skin normally
sits under warm interior light.

A first attempt at this measurement took the mean Sobel gradient over the
masked subject and reported a 134° mismatch. That measurement was invalid: on
an irregular mask the body silhouette and the vignette dominate the gradient,
not the key light. It was replaced with a left-half/right-half comparison
inside the face box, which is what the measurement was supposed to be asking.

## What is still limited

1. **"Ujjain" is unconfirmed, and it is the first word on screen.** Seven
   transcription passes returned "Ujjain" (p=0.70, highest), "Vijay", "Pooja"
   and "Ajay". The highest-confidence reading shipped. Please confirm it — if
   wrong it is one line in `beats.json` and a re-render.
2. **The background is AI-generated** (Stable Diffusion 1.5, CPU), not a real
   Devyora location. It shows the product *category* convincingly; it is not a
   photograph of their work.
3. **The music is synthesized locally**, not licensed stock. No stock-music
   host is reachable under this container's network policy.
4. **Residual hiss remains.** The lav was on him but recording at near-nothing,
   so about 28 dB of makeup gain was needed and that lifts the room with it.
   Far better than earlier passes, but a clean re-record is the real fix.
5. **The trailing phrase was cut**, because four ASR passes disagreed
   completely about it. The edit ends on "experience."
6. **This is the first end-to-end run** of the segmentation → matting →
   background → composite chain on real footage, as `CLAUDE.md` flags. Every
   stage was individually verified before, but the chain had never been run
   for a real deliverable until now.
