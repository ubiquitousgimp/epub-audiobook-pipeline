"""Usage: render.py <work-dir>  renders plan.json notes to clips/<n>.wav with Kokoro (voice af_heart)"""
import sys, json, re, numpy as np, soundfile as sf
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build, backends
S = sys.argv[1]; plan = json.load(open(f"{S}/plan.json")); be = backends.load("kokoro"); VOICE = "af_heart"
done = 0
for k, v in sorted(plan.items(), key=lambda x: int(x[0])):
    out = f"{S}/clips/{k}.wav"
    try:
        if sf.info(out).frames > 0: done += 1; continue
    except Exception: pass
    text = build.speech_normalize(v["spoken"].replace("​", ""))
    parts = []
    for piece in build.chunk_text(text, (320, 420)):
        a = be.tts(piece, VOICE, 1.0)
        parts += [build.fade_edges(build.trim(a, be.sr, pad=0.05), be.sr), np.zeros(int(0.18 * be.sr), np.float32)]
    sf.write(out, build.normalize(np.concatenate(parts[:-1])), be.sr, subtype="PCM_16"); done += 1
    if done % 50 == 0: print(done, "clips", flush=True)
print("rendered", done, "of", len(plan))
