# QC report — listing-01 (Barsol Media)

Render: `edited/listing-01/final.mp4` · plan: `edited/listing-01/edit-plan.json`

## Container
| check | result | |
|---|---|---|
| Resolution | 1080x1920 (9:16) | PASS |
| Frame rate | 30 fps, 623 frames | PASS |
| Duration | 20.77 s video / 20.70 s audio | PASS |
| Codec | H.264 high, yuv420p, 5.2 Mbps, faststart | PASS |
| Audio | AAC-LC 48 kHz stereo 192 kbps | PASS |

## Audio
| check | source | render | target | |
|---|---|---|---|---|
| Integrated loudness | -46.3 LUFS | **-15.9 LUFS** | -16 | PASS |
| True peak | -23.9 dBFS | -1.1 dBFS | < 0 | PASS |
| Loudness range | 11.4 LU | 3.9 LU | 7-11 | tightened deliberately for a reel |

## Face-safe text placement
Face detection (YuNet) ran on the **rendered output**: 42/42 samples detected.
Every text layer was compared against the measured face box in the shots it
overlaps.

- Layers checked: 22 (top zone) + 1 brand tag
- Collisions: **0**
- Worst clearance: **+7.4 %** of frame height (142 px) on "UJJAIN"
- Skill minimum: 5 %  -> PASS with margin on every layer

## Visual spot-checks
Frames read at 0.60 / 2.25 / 5.10 / 7.75 / 9.20 / 12.50 / 16.40 / 19.90 s.
Typography tiers render as designed, punch-ins hold composition, grade is
consistent across cuts, brand tag clears the foreground sculpture.

## Known limitations
1. **Platform UI safe area** — setup phrases sit at 3.8-7.4 % and the brand tag
   at 84.5-86.2 %. Instagram Reels / YouTube Shorts overlay the top ~10-12 %
   and bottom ~18-20 %, so those two tiers may be partly covered. The hero
   words (9.5-20.5 %) are mostly clear. Fully platform-safe placement is not
   simultaneously achievable with the 5 % face margin at this framing without
   dropping the setup-phrase tier.
2. **Noise floor** — lifting the dialogue 30 dB lifted the room tone with it.
   Denoising is applied but audible hiss remains.
3. **No b-roll** — all cuts are digital punch-ins (1.0x / 1.15x / 1.3x) from a
   single take. Capped at 1.3x; beyond that the 1080-wide source softens.
