# devyora-grc — what actually ran

A record of the stages executed for this job, in order, with the real commands
and the decisions behind them. Paths beginning `$G/` are this session's
scratchpad working directory; everything the deliverable depends on has been
copied into this folder or into `assets/`.

Source: `raw/listing-01-raw.mp4` — HEVC 1920x1080 carrying a `Display Matrix`
rotation of -90 (so it displays 1080x1920), 30 fps, 45.97 s, AAC 48 kHz stereo.

Deliverable: `renders/devyora-grc.mp4` — 1080x1920, 30 fps, 626 frames,
20.866667 s, H.264 yuv420p + AAC 192k.

## 1. Analysis (OpenCV 5.2, ffprobe)

`scripts/facetrack.py` over every frame of the selected take: 626/626 frames
detected a face, no gaps bridged. Four frames (40, 45, 52, 53) drop onto his
torso rather than his head; those were kept as a conservative bound, because a
face box that is too large can only over-restrict where text may go, never
allow text onto a face.

Take selection was by ear and by energy profile, not by scene detection — the
footage is one continuous seated take with verbal restarts at the head of it.
The clean take starts at source 20.50 s; picture is cut at 20.35 → 41.20 s.

The trailing phrase after "experience." was **dropped deliberately**. Four
independent ASR passes read it as four different things ("serving and
enjoying", "serving and improving", "seven times in a day", "Serving and
implementing"). Captioning words nobody can verify would break the one rule
this edit is built around, so the edit ends on "experience."

## 2. Audio (DeepFilterNet3 via scripts/audio_master.py)

```
python scripts/audio_master.py diagnose raw/listing-01-raw.mp4
```

Verdict: `integrated_lufs -49.4, pause_db -58.2, speech_db -48.7, snr_db 9.5,
suggested_makeup_gain_db 28.7` → `RECOVERABLE -- needs the heavy chain
(preset: dialogue-heavy)`. The lav was on him but recording at almost nothing;
about 28 dB of makeup gain was required, and that lifts the room with it.

```
python scripts/audio_master.py process raw/listing-01-raw.mp4 $G/voice_final.wav --preset dialogue-heavy
```

Measured on the resulting dialogue stem: real pauses sit at -63 to -79 dB
while speech sits at -12 to -14 dB.

## 3. Transcript and word timing (Whisper → WhisperX → onset refinement)

ASR was run on the **mastered** audio, not the gain-boosted raw: transcribing
the raw +28 dB signal produced garbage consonants. Language was forced to
English (`edited/devyora-grc/asr_en.py`) because auto-detection chose Hindi
(p=0.32) on Indian-accented English and emitted Devanagari.

```
python scripts/caption_align.py --audio $G/voice_final.wav --transcript <verified text>
python scripts/refine_word_onsets.py --words $G/words.json --audio $G/voice_final.wav --window 0.15
```

Forced alignment is the source of truth for timing, but it runs consistently
20–130 ms late on onsets, so word starts are snapped to the measured waveform
attack. 38 of 40 words moved earlier, by 20–131 ms. Every word that follows a
real gap shows a 14–71 dB rise at its snapped onset; words inside continuous
speech correctly show no rise. Result: `edited/devyora-grc/words-aligned.json`.

## 4. Subject isolation (RobustVideoMatting) and props (SAM 2.1)

```
python scripts/matte.py <plate> ... $G/person.mkv $G/person_fgr.mkv
```

RVM `resnet50` at `--downsample-ratio 0.27` was chosen over `mobilenetv3` by
measurement on a 40-frame busy slice: soft-edge fraction 0.0234 vs 0.0174 (34%
more hair/edge detail) at 0.23 s/frame vs 0.12.

The second output matters: `fgr` is RVM's predicted foreground **colour**,
with the old background's contribution removed. Compositing the raw plate
through `pha` instead leaves garden green inside every soft pixel.

He is not alone in frame. He sits on an ornate metal garden chair, and a white
GRC corbel — his own product — stands on a small table in the foreground. RVM
mattes people, so those had to be carried across separately or he would float
on an invisible chair with his product deleted.

SAM 2.1 video propagation measured 5.04 s/frame on CPU (≈103 minutes for this
clip, each direction). Instead the image predictor was run on four keyframes
and the masks unioned (`edited/devyora-grc/sam_keys.py`), with point prompts
moved per frame by the measured camera drift. Scores: chair 0.735–0.798, table
0.811–0.831, corbel 0.977–0.979. Union coverage 0.1345 vs 0.1290 for a single
frame — the union fills the bites taken out by his arms.

## 5. Camera track (OpenCV ECC)

```
python scripts/camera_track.py --video $G/pic_raw.mp4 --roi 0.0,0.60,0.26,0.95 --anchor 290 --min-ecc 0.8
```

Phase correlation over the whole frame was unusable (response ≈1.007) because
the top of frame is wind-blown foliage. ECC translation on a rigid wall+table
ROI gives dx range 18.0 px, dy range 21.2 px, ecc mean 0.9744 / min 0.9169.
That is enough drift that a pinned background would visibly swim, which is why
the background is warped per frame rather than simply laid behind him.

## 6. Background (ComfyUI, SD 1.5, CPU)

`edited/devyora-grc/gen_bg.py` drives a local ComfyUI server over its
`/prompt` HTTP + websocket API. 512x896, 26 steps, dpmpp_2m/karras, ~5.5 min
per image on CPU. Seed 7731 was kept: fluted columns, Corinthian capitals,
cornice moulding — literally the products he names.

```
python scripts/lighting_match.py grade <background-only reference> <plate>
```

Reference reads lum 106.5 / R/B 1.705, lit from the left (159.1°); the
generated plate lum 143.9 / R/B 1.299, lit from the left (200.8°). Both left,
so the prompt's lighting direction took and his key light is compatible.

The tool's solved gains were **not** used as-is. They match the garden's
channel means exactly and turned the interior olive — the garden's green cast
is the wrong target for an interior. A warm-interior grade was solved by hand
instead (`assets/backgrounds/devyora-grc-interior.png`, lum 62.4 / R/B 1.531).
It is darker than the raw generation on purpose: caption contrast was measured
first and the bright plate washed the text out at every beat. The exact grade,
applied to the upscaled plate:

```
ffmpeg -i bg_7731.png -vf "scale=1274:2266:flags=lanczos,\
  colorchannelmixer=rr=0.430:gg=0.400:bb=0.365" assets/backgrounds/devyora-grc-interior.png
```

Channel means go B 121.45 / G 141.05 / R 157.80 -> B 44.32 / G 56.44 / R 67.85,
i.e. luminance 143.2 -> 58.0 and R/B 1.299 -> 1.531.

## 7. Composite (scripts/composite.py)

```
python scripts/composite.py \
  --plate $G/pic_raw.mp4 --alpha $G/person.mkv --fgr $G/person_fgr.mkv \
  --props $G/props.npz --camera $G/camera.json \
  --background assets/backgrounds/devyora-grc-interior.png \
  --out $G/composite.mp4 --fps 30 \
  --parallax 0.45 --push 1.06 --bg-scale 1.18 --bg-blur 6 --feather 3 \
  --despill 0.7 --shadow 0.40 --horizon 0.60 --prop-degreen 0.9
```

Layer order is background → props (real pixels) → subject. Drawing him last
means the props mask only ever has to be right about background-vs-prop, never
prop-vs-person, so a mask error cannot eat into him.

All streams are read as raw ffmpeg pipes in lockstep. The earlier version of
this pipeline matched frames by presentation timestamp and a 0.33 ms rounding
error made 205 of 617 frames reuse the previous matte; reading in lockstep
removes that class of bug structurally rather than tuning around it.

Background drifts at 0.45 of the real camera drift, so it reads as depth
rather than as a backdrop glued to the lens.

Grade, scrim and grain:

```
ffmpeg -i $G/composite.mp4 -i $G/scrim.png -filter_complex \
 "[0][1]overlay,eq=contrast=1.055:saturation=1.04:gamma=0.985,\
  vignette=PI/4.2,noise=alls=3:allf=t+u" ... $G/graded.mp4
```

## 8. Captions (Remotion)

`edited/devyora-grc/beats.json` is the caption score; `remotion/Captions.tsx`
renders it to a 626-frame PNG sequence with alpha, which is overlaid at the
end. Two styles:

* **pop** — the word does not exist until it is spoken, then springs in from
  22 px below, 0.88 → 1 scale, 7 → 0 px blur. The arrival *is* the sync cue.
* **highlight** — the whole phrase is present and the live word turns amber
  and grows 7.5%; unspoken words sit at 0.42 opacity, spoken ones at 0.62.

Deliberately no stroke or outline anywhere — a black outline is the single
thing that most dates a caption. Legibility comes from a four-layer soft
shadow plus the scrim baked into the grade.

Zones change on the beat, not on the word, so a block holds still while he
finishes a sentence and only moves at a cut. Blocks open 30–50 ms before
their first word (one to one and a half frames) so the container is already
there when the word lands.

## 9. Mix and master

```
ffmpeg -i $G/voice_final.wav -i $G/music.wav -filter_complex \
 "[0:a]aformat=...,apad=whole_dur=20.8667[v];
  [1:a]aformat=...,volume=1.25,afade=t=in:st=0:d=1.2,afade=t=out:st=19.4:d=1.4[m];
  [v]asplit=2[v1][vk];
  [m][vk]sidechaincompress=threshold=0.040:ratio=2.5:attack=15:release=260:makeup=1[md];
  [v1][md]amix=inputs=2:duration=first:dropout_transition=0:normalize=0[mix]" ...
```

then a two-pass `loudnorm` (`linear=true`) to -14 LUFS.

The music bed is synthesized locally by `scripts/synth_ambient_bed.py`; no
stock-music host is reachable from this container's network policy.

The ducking settings were measured, not guessed. Four candidate settings were
built and the ducked music stem tapped straight out of the same filter graph.
An earlier attempt measured ducking by subtracting the dialogue stem from the
AAC-decoded mix; the encoder's own delay made that residual meaningless during
speech and showed music apparently rising under dialogue. Tapping the stem
from the graph is exact.

## 10. Final assembly

```
ffmpeg -i $G/graded.mp4 -framerate 30 -i $G/capseq/element-%03d.png -i $G/audio_final2.wav \
 -filter_complex "[0:v][1:v]overlay=0:0:format=auto:eof_action=pass,format=yuv420p[v]" \
 -map "[v]" -map 2:a -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -g 60 \
 -movflags +faststart -c:a aac -b:a 192k -ar 48000 -ac 2 -shortest renders/devyora-grc.mp4
```

QC results are in `qc-report.md` and `qc-reports/devyora-grc.json`.

---

# Revision 2 — four changes asked for after the first delivery

The feedback named four things and said to change nothing else: the subject
looked cut out, the "hi ujjain" caption was placed wrong, the background was
dull, and outside noise was still audible. Everything below is scoped to
those four. Timing, the caption score, the typography system, the music bed,
the scrim and the layer order are all unchanged from revision 1.

## R2.1 Cut-out look — light wrap and edge treatment (`scripts/composite.py`)

The matte was not the problem. Tight crops of hair, glasses and beard in the
shipped render show a clean, correctly-decontaminated edge. What gave it away
was **exposure**: the subject measured mean luma 73.2 against a room at 25.9,
i.e. 9.0 dB brighter, with 29.0% of his pixels above the room's own 99th
percentile. A person cannot be three times brighter than the room he is
sitting in; the eye reads that as two images, not one.

Two fixes, one in each half of the problem:

* **Exposure** — addressed by R2.3 below, which stops crushing the plate.
* **Edge integration** — `composite.py` gained `--lightwrap`,
  `--lightwrap-amount`, `--edge-soften` and `--edge-defocus`. Light wrap
  takes a blurred copy of the new background and adds it back into a narrow
  band just inside the subject's own edge, so the room's light appears to
  spill onto him the way it would if he were really there. It is composited
  with a **screen** operation rather than an add: spill brightens an edge
  toward the room's own value and stops there, instead of clipping to white.

```
--lightwrap 16 --lightwrap-amount 0.40 --edge-soften 0.8 --edge-defocus 1.4
```

## R2.2 The "hi ujjain" caption (`remotion/Captions.tsx`)

Measured on the shipped render, the lone word "hi" sits centred at **39.4%**
of frame width, not 50%. The cause is in the `pop` style: a word that has not
been spoken yet was rendered at `opacity: 0`, which hides it but still
reserves its **width**. So the line was centred around "hi ujjain" while only
"hi" was visible, and "hi" was pushed left to hold a gap open for a word
nobody could see.

The first attempt used an inline-grid whose single column was animated from
`0fr` to `1fr`. That does not work: in a shrink-to-fit box an `fr` track still
resolves to its max-content size, so the slot never collapsed and the measured
centre stayed at 39.4%. Confirmed by rendering, not assumed.

What works is an exact pixel width. `measure_words.js` measures every word
once, offline, in headless Chromium with these exact font files and each
tier's real font-size and letter-spacing, and writes `wpx` into `beats.json`.
Each word then sits in a slot whose width animates 0 → `wpx` over four frames,
leading the opacity fade by two frames so neighbours have finished moving
before the glyphs become legible. The line re-centres itself every frame.

Measured after the fix: frame 20 (only "hi" spoken) centres at **50.1%**,
frame 26 mid-transition at 42.4%, frame 30 onward at **50.0%**.

Two further bugs in this change were caught by checking the rendered
sequence against revision 1's, rather than by trusting the centring number:

* **The word gap collapsed** -- "we manufacture" rendered as "wemanufacture".
  The `0.26em` word gap had moved onto the new wrapper span, which carries no
  font-size of its own, so the `em` resolved against the inherited 16px root
  instead of the tier's 44-132px and the gap came out about a quarter of its
  intended size. It is now computed in px from the tier's own font size.
* **Every measured width was wrong.** `measure_words.js` awaited
  `document.fonts.ready` before putting any text on the page, and a declared
  `@font-face` is not downloaded until something uses it -- so all 39 words
  were measured in a fallback face. "Devyora" was out by 214 px and "60,000"
  by 101 px. The probe now calls `document.fonts.load()` for each face and
  prints each face's status, so a silent fallback cannot recur.

Together these pushed the right-aligned beat's glyphs out to 96.6% of frame
width, past the 95% title-safe edge, which is how they were noticed.

This also fixes the same defect, unnoticed, in the right-aligned beat b5,
where reserved width for unspoken words pushed the whole visible line left.

## R2.3 The dull background (ComfyUI, `scripts/lighting_match.py`)

Revision 1's plate was crushed to luminance 58.0 (median 52.2) by a
`colorchannelmixer=rr=0.430` applied purely to win caption contrast. That is
what made it dull, and it is also what created the exposure mismatch in R2.1.

A new plate was generated rather than the old one merely brightened: SD 1.5 at
512x896, 28 steps, then a hires pass (LatentUpscale bislerp → second KSampler,
14 steps, denoise 0.45) to 768x1344, so the detail is real rather than
upscaled. Prompt asked for a large arched window spilling daylight from the
left — matching his measured key light, which falls from the left in 10 of 11
sampled frames.

`lighting_match.py analyze` on the new plate against the footage:

```
[reference] luminance 108.9  R/B 1.406  lit-from upper-left
[plate    ] luminance 145.7  R/B 1.402  lit-from lower-left
R/B delta -0.004
```

Colour temperature needed **no** correction — the plate matched the footage to
within 0.004 on R/B. Only exposure was graded, and only enough to clear the
caption-contrast bar.

Three grades were built and the real glyph-against-surround contrast measured
on a composited frame with the actual caption layer and its shadow:

| plate | median luma | contrast (mean) | contrast (worst) |
|---|---|---|---|
| as generated | 136.6 | 3.70:1 | 2.67:1 |
| ×0.82 | 110.9 | 5.20:1 | 3.88:1 |
| **×0.70 (chosen)** | **93.3** | **6.68:1** | **5.10:1** |

The chosen plate is the brightest one that clears 4.5:1 at its worst point
with the caption design untouched. At median 93.3 against revision 1's 52.2
the room is 79% brighter. The subject measures 108.0, so the white plaster
room now sits 2.6 dB *above* him — which is how a person in a daylit white
room actually reads, and the inverse of the 9.0 dB the other way that made
revision 1 look pasted.

## R2.4 Outside noise (`scripts/voice_isolate.py` + multiband expander)

Two separate problems, found by measuring instead of reaching for a stronger
denoiser.

**Between words.** `voice_isolate.py` gates the gaps using the word
alignment — a move no denoiser can make, because a denoiser cannot know a gap
is a gap. A loudness guard refuses to gate anything within 25 dB of the
measured speech level however the word list reads; it rescued 7 spans the
aligner had missed, including 0.9 s of real speech at 6.2–7.1 s. Gaps fell
from −63.7 to −82.1 dB with the kept speech bit-identical (correlation
1.000000, level change 0.000 dB).

But measured **in the finished mix**, this turned out to be inaudible: what
the gate removes sits at −67 to −177 dB while the music bed in those same gaps
sits at −31 to −37 dB. The gate is kept because it is free and correct, not
because it is what the listener was hearing.

**Under his voice.** This is what was actually audible, and no gate can reach
it. Measuring frames where he is speaking but not producing a fricative, the
residual hiss sits at −40.3 dB in the 4–16 kHz band while the voice bands are
45–61 dB down — a broadband HF floor riding under the speech.

The first measurement of this was wrong and was discarded: "loud" frames were
selected by overall RMS, which is dominated by low-frequency voiced energy, so
the frames being compared contained no sibilants at all and the chain looked
like it was destroying sibilance when it was not. Frames are now selected by
**high-frequency** energy — top 4% for sibilants, bottom 25% for hiss.

A three-band downward expander (`acrossover` at 3.5 kHz and 8 kHz, `compand`
per band) was then measured against the alternatives:

| chain | hiss 4–16 kHz | sibilance | voice 0.3–3.4 kHz |
|---|---|---|---|
| gated only | −40.3 | — | — |
| 1-band @6 kHz | −46.6 (−6.3) | −0.6 | −0.0 |
| **3-band (chosen)** | **−51.6 (−11.3)** | **−1.0** | **−0.0** |
| 3-band, harder | −53.8 (−13.5) | −1.6 | −0.1 |
| 3-band + low-mid band | −51.6 (−11.3) | −1.0 | −0.0 |

The chosen chain removes 11.3 dB of hiss for 1.0 dB of sibilance and no
measurable change to the voice band. The harder variant buys 2.2 dB more for
0.6 dB more sibilance, which is not worth it; adding a low-mid band bought
nothing at all. Checked for pumping by measuring HF level jitter across
steadily-voiced frames: 3.81 → 4.71 dB mean, i.e. about 1 dB of added
modulation for 11 dB of hiss, which is the trade this chain is making.

```
acrossover=split=3500 8000
  [mid] compand=attacks=0.002:decays=0.09:points=-90/-110|-52/-76|-36/-48|-26/-29|-14/-14|0/0
  [top] compand=attacks=0.002:decays=0.06:points=-90/-120|-50/-84|-34/-52|-24/-28|-12/-12|0/0
```

Mix, ducking and loudnorm are unchanged from revision 1.
