# Music beds

`warm-pad-01.wav` — a synthesized ambient pad, 20.57s, 48kHz stereo. Generated
by `scripts/synth_ambient_bed.py` (additive synthesis, 4-chord slow progression
in A, light internal echo for width). No stock-music host is reachable from
this environment and the library started empty, so this was generated rather
than sourced, specifically to avoid shipping a file of unclear licensing.
Fully commercial-use safe since it's generated from scratch.

Re-run the generator with `--duration <seconds>` for a different-length job;
it isn't tied to listing-02 specifically. When a licensed track is added here,
prefer that over this for jobs where a particular genre/mood is asked for —
this is a safe default, not a creative statement.

Mix it under dialogue with sidechain compression keyed off the voice track
(see `scripts/mix_audio.py` or the inline ffmpeg `sidechaincompress` call in
qc-report-v5.md) so it ducks under speech and swells in pauses/cutaways,
rather than sitting at a fixed level under everything.
