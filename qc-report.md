# QC report — listing-01 v2 (Barsol cut + reference caption system)

Render: `edited/listing-01/final-v2.mp4` · plan: `edited/listing-01/edit-plan-v2.json`

## What changed from v1
| | v1 | v2 |
|---|---|---|
| Caption style | UPPERCASE Anton, heavy black outline, top of frame | lowercase Inter ExtraBold, pale cream, **behind the subject** |
| Caption colour | white / red #E63329 | cream #DDE0A8 @ 93% (sampled off the reference) |
| Outlines | 4-11 px black border | none — soft 22% shadow only |
| Denoise | afftdn | **RNNoise (arnndn, `sh` model) + afftdn** |
| Loudness | -15.9 LUFS | **-14.0 LUFS** (matches both references) |

## Container
| check | result | |
|---|---|---|
| Resolution / fps | 1080x1920, 30 fps, 623 frames | PASS |
| Duration | 20.77 s | PASS |
| Video | H.264 high, yuv420p, 5.2 Mbps, faststart | PASS |
| Audio | AAC-LC 48 kHz stereo 192 kbps | PASS |

## Audio
| | source | v1 | v2 | reference clips |
|---|---|---|---|---|
| Integrated | -46.3 LUFS | -15.9 | **-14.0 LUFS** | -14.0 / -14.1 |
| True peak | -23.9 dBFS | -1.1 | **-1.5 dBFS** | — |
| Loudness range | 11.4 LU | 3.9 | 3.4 LU | 2.2 / 3.1 |

Denoiser selection was measured, not assumed — four RNNoise models plus afftdn
were benchmarked on speech-vs-noise separation:

| chain | separation | speech lost |
|---|---|---|
| unprocessed | 11.0 dB | — |
| afftdn (v1) | 15.7 dB | 1.2 dB |
| arnndn `bd` | 22.9 dB | 1.9 dB |
| arnndn `sh` | 25.0 dB | 1.3 dB |
| arnndn `mp` | 26.0 dB | 4.9 dB (eats the voice) |
| **arnndn `sh` + afftdn** | **33.3 dB** | **1.5 dB** |

In the 300-3400 Hz speech band: **1.7 dB of voice lost, 18.7 dB of noise removed.**
Measured in real speech pauses at matched level, the noise floor drops **6 dB**
versus v1 (17.6 dB in sustained silence — arnndn takes a moment to clamp down
after speech stops).

## Face-safe captions — proven, not estimated
Captions are composited **behind** the subject using a per-frame alpha matte
(RobustVideoMatting, mobilenetv3, 623 frames at 0.14 s/frame).

Three successive tests were run; the first two were **inconclusive** because
H.264 re-encode noise between two renders swamped the signal, and an early
"genuine bleed" reading was an artefact of that, not real. The decisive test
rendered both variants **losslessly (FFV1)** with captions as the only
variable:

- pixels compared inside the subject at caption height: **80,801,349**
- mean absolute difference: **0.000000 / 255**
- max absolute difference: **0 / 255**

**No caption pixel reaches the subject at all.** The face is provably untouched.

Subject silhouette was measured from the matte (hair crown peaks at 24.3 % of
frame height) and the lead-in tier placed above it, so it is never swallowed.

## Visual spot-checks
Frames read at 0.40 / 2.30 / 4.20 / 7.80 / 9.20 / 12.60 / 16.50 / 19.80 s.
Hero words pass behind the head with clean hair edges; lead-in tier clears the
crown throughout; grade consistent across all eight punch-ins.

## Known limitations
1. **Residual hiss.** 30 dB of gain lifts the room with it. Far better than v1,
   but not a clean recording.
2. **Platform UI.** Captions now live at 20-46 % of frame height, which is
   clear of both the Reels/Shorts top bar and the bottom caption area — this is
   actually better than v1 on this point.
3. **Matte includes some chair.** RVM mattes the chair back along with the
   subject, so captions are occluded by it too. Physically correct, reads fine.
4. **No b-roll / no music.** All cuts remain digital punch-ins; audio is
   dialogue only.
