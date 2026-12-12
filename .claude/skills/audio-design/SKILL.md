---
name: audio-design
description: Places the original voice track, music bed, and sound effects from assets/sound-library, balances levels, and hands a final mix to render-export. Use after motion-design has timing/transitions locked (SFX often syncs to cuts) and before render-export.
---

This skill decides *what plays when*, at the correct levels, for the final video's
audio — it does not touch video layers.

## 1. Original voice

If the source footage has spoken audio that stays in the edit (per
`video-analysis`'s report), that's the primary track.

**Before normalizing loudness, run voice isolation / noise cancellation** —
see `styles/audio-processing.md` for the full chain. In short: extract the
voice track, gain-match it, then run it through DeepFilterNet3
(`.venv-dfn/bin/python scripts/denoise.py <in> <out>` — set up once with
`bash scripts/setup_denoise.sh` if `.venv-dfn/` doesn't exist yet) *before*
loudness normalization, not after. This measurably beats an ffmpeg-only
RNNoise chain (~50dB vs ~33dB speech/noise separation on real footage — see
`TOOLING.md`) and should be the default for every job with real-world
background noise (room hiss, hum, traffic), not just ones where noise is
visibly bad. Skip it only for already-clean studio audio, and say so.

Then normalize loudness to around -16 LUFS for online video (check
`video-analysis`'s measured `integrated_lufs`; if it's already close, don't
over-process). Use the vendored `remotion-markup` skill's `audio.md`
(`<Audio>` from `@remotion/media`, `trimBefore`/`durationInFrames` for
trimming) to place the denoised, normalized track in the composition, muted
on any video layer per `motion-design`'s note so it isn't doubled.

## 2. Music

- If `manifest.json`'s `brief.music` names a track or mood, pick/generate
  accordingly; check `assets/sound-library/` first for an existing track that
  fits before sourcing a new one.
- If `brief.music` is null and the brief doesn't otherwise imply music vs. no
  music, ask the user rather than picking a track that colors the whole piece's
  tone without their input.
- Duck the music under the voice track (sidechain-style volume reduction, e.g.
  music at -20 LUFS while voice is active, back up to around -23 LUFS in
  voice-silent gaps) rather than a single flat level — use `<Audio volume={...}>`
  with keyframed values aligned to the transcript's speech segments from
  `speech-captions`' output.

## 3. Sound effects

For cut transitions, title reveals, or other moments `motion-design` placed that
would benefit from a SFX hit, check `assets/sound-library/` first; the vendored
`remotion-markup` skill's `sfx.md` also lists a small set of ready-to-use effects
(whoosh, page-turn, ding, etc. — via `<Audio src="https://remotion.media/....wav">`)
useful for quick transition punctuation. Don't over-use SFX — one per transition
at most, and only where the brief's tone calls for it (a corporate/documentary
edit usually wants none or very subtle ones).

## 4. Mix and check levels

Before handing off, read through the composition's audio timeline and check: no
track clips (peaks under 0 dBFS, headroom for encoding), voice is intelligible
over music at every point speech occurs, SFX don't mask the voice, overall
integrated loudness target around -16 LUFS (-14 for a more aggressive social-style
mix if the brief's platform calls for it, e.g. defined in `brief.aspect_ratio`
hinting at vertical/social delivery).

## 5. Update the manifest

```json
"audio-design": {
  "status": "done",
  "output": "projects/<project-id>/audio/",
  "tracks": {
    "voice": "...", "music": "assets/sound-library/<track>", "sfx": ["..."]
  },
  "target_lufs": -16
}
```

If the job has no audio at all (silent background video only, and the brief
doesn't ask for music), set `status: "done"` with empty `tracks` rather than
forcing a music bed onto something that doesn't need one.
