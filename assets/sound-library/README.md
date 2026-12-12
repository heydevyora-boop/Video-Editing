# Sound library

Music beds and SFX hits for `audio-design` to draw from, organized by type:

```
assets/sound-library/
├── music/   — background music beds, named by mood/genre (e.g. corporate-upbeat-01.mp3)
└── sfx/     — short one-shot effects (whoosh, ding, page-turn, etc.)
```

`audio-design` checks here before generating or sourcing anything new for a job.
The vendored `remotion-captions`/`remotion-markup` skills' `sfx.md` also lists a
small set of ready-to-use effects usable directly by URL if nothing local fits.

Keep files licensed for the intended use (commercial vs. personal) and name them
descriptively — `audio-design` picks by filename/mood, not by listening to every
file in the library each time.
