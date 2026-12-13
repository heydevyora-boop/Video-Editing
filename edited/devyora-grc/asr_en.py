import sys, json, os, wave, array
import numpy as np
from faster_whisper import WhisperModel
audio, out = sys.argv[1], sys.argv[2]
w = wave.open(audio, "rb")
a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
pcm = np.array(a, dtype=np.float32) / 32768.0
print(f"audio: {len(pcm)/16000:.2f}s", file=sys.stderr)
m = WhisperModel("large-v3", device="cpu", compute_type="int8", cpu_threads=4,
                 download_root=os.environ.get("ASR_CACHE"))
segs, info = m.transcribe(pcm, language="en", word_timestamps=True, vad_filter=True,
                          vad_parameters={"min_silence_duration_ms": 400},
                          beam_size=5, condition_on_previous_text=False)
data = {"segments": []}
for s in segs:
    data["segments"].append({
        "start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip(),
        "words": [{"w": x.word.strip(), "s": round(x.start, 2), "e": round(x.end, 2),
                   "p": round(x.probability, 2)} for x in (s.words or [])]})
    print(f"[{s.start:6.2f} - {s.end:6.2f}] {s.text.strip()}", file=sys.stderr)
json.dump(data, open(out, "w"), ensure_ascii=False, indent=2)
print(f"wrote {out} ({len(data['segments'])} segments)", file=sys.stderr)
