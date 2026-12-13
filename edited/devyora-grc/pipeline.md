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
