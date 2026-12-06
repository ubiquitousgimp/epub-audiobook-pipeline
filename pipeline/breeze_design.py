#!/usr/bin/env python3
"""Make candidate voices for the breeze backend on this Mac (free; the GPU route is colab/export_jobs.py --design).
  breeze_design.py <book-dir> [voice...] [--seeds 42,7,1234]
For every entry in <book-dir>/breeze_voices.json that has "design" + "sample" and no "ref_audio" (or the ones named), speaks
the sample from the description once per seed and writes <book-dir>/audition/breeze/<voice>-s<seed>.wav (+ .m4a to listen to).
Each take is a different voice. Keep the one you like: copy its .wav to <book-dir>/voices/, then set "ref_audio" to it and
"ref_text" to the sample, exactly as written. Then clone a few consecutive chunks from it before trusting it with a book:
some takes sound right for ten seconds and fall apart when cloned."""
import argparse, json, subprocess, sys, time, warnings
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser(); ap.add_argument("book"); ap.add_argument("voices", nargs="*"); ap.add_argument("--seeds", default="42,7,1234"); ap.add_argument("--model", default="mlx-community/Breeze-TTS-2-mlx")
a = ap.parse_args(); book = Path(a.book); vs = json.loads((book / "breeze_voices.json").read_text())
todo = [(n, v) for n, v in vs.items() if (n in a.voices if a.voices else not v.get("ref_audio")) and v.get("design") and v.get("sample")]
if not todo: raise SystemExit("nothing to design: no entry with 'design' + 'sample' and no 'ref_audio'")
warnings.filterwarnings("ignore")
import os
_c = Path.home() / ".cache/huggingface/hub" / ("models--" + a.model.replace("/", "--")) / "snapshots"
if _c.is_dir() and any(_c.iterdir()): os.environ.setdefault("HF_HUB_OFFLINE", "1")      # weights are on disk: no call to Hugging Face
import mlx.core as mx, soundfile as sf
from mlx_audio.tts.utils import load_model
model = load_model(a.model); out = book / "audition" / "breeze"; out.mkdir(parents=True, exist_ok=True)
for name, v in todo:
    for seed in [int(s) for s in a.seeds.split(",")]:
        t = time.time()
        parts = [np.array(r.audio, dtype=np.float32).reshape(-1) for r in model.generate(text=v["sample"], instruct=v["design"], cfg_scale=4.0, seed=seed,
                 max_tokens=1500, repetition_penalty=1.1, split_pattern=None) if r.audio is not None]
        mx.clear_cache(); au = np.concatenate(parts); wav = out / f"{name}-s{seed}.wav"; sf.write(wav, au, 24000, subtype="PCM_16")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "aac", "-b:a", "128k", str(wav.with_suffix(".m4a"))], check=True)
        print(f"{wav.name}: {len(au)/24000:.1f}s in {time.time()-t:.0f}s", flush=True)
