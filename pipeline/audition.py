#!/usr/bin/env python3
"""Voice audition packs: for each main speaker, one characteristic line of theirs rendered in every
candidate Kokoro voice (filtered by gender), each introduced by a spoken label, joined into
books/<book>/audition/<speaker>.m4a.  Listen, then reply e.g. "Marek -> onyx".
Always renders with Kokoro, whatever backend the book uses: the candidates are Kokoro voices. Run export_script.py first.
Usage: audition.py <book-dir> [--top 8] [--speakers A,B] [--voices v1,v2]"""
import argparse, json, subprocess, sys
import numpy as np, soundfile as sf
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import build, backends
ap = argparse.ArgumentParser(); ap.add_argument("book"); ap.add_argument("--top", type=int, default=8); ap.add_argument("--speakers"); ap.add_argument("--voices")
a = ap.parse_args(); book = build.Book(a.book)
master = json.load(open(next((book.dir / "master").glob("*.script.json"))))
MALE = "am_adam am_echo am_eric am_fenrir am_liam am_michael am_onyx am_puck am_santa bm_daniel bm_fable bm_george bm_lewis".split()
FEMALE = "af_alloy af_aoede af_bella af_heart af_jessica af_kore af_nova af_river af_sarah af_sky bf_alice bf_emma bf_isabella bf_lily".split()
speakers = a.speakers.split(",") if a.speakers else [s for s in master["cast"] if s != "narrator"][:a.top]
be = backends.load("kokoro"); label_voice = master.get("narrator_kokoro_voice", "am_michael"); sr = be.sr
(book.dir / "audition").mkdir(exist_ok=True)
for spk in speakers:
    info = master["cast"].get(spk, {})
    lines = [s["text"] for s in master["segments"] if s.get("speaker") == spk and 110 <= len(s.get("text", "")) <= 260] or \
            sorted((s["text"] for s in master["segments"] if s.get("speaker") == spk), key=len)[-1:]
    line = lines[len(lines) // 2]
    cands = a.voices.split(",") if a.voices else (FEMALE if info.get("gender") == "f" else MALE)
    parts = []
    for v in cands:
        name = v.split("_", 1)[1].replace(":", " ").replace(",", " and ")
        parts += [build.normalize(build.trim(be.tts(f"{spk}. {name}.", label_voice, 1.0), sr)), np.zeros(int(0.4 * sr), np.float32),
                  build.normalize(build.trim(be.tts(book.apply_lexicon(line), v, 1.0), sr)), np.zeros(int(0.9 * sr), np.float32)]
    wav = book.dir / "audition" / f"{spk}.wav"; sf.write(wav, np.concatenate(parts), sr, subtype="PCM_16")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "aac", "-b:a", "64k", str(wav.with_suffix(".m4a"))], check=True); wav.unlink()
    print(f"{spk:14s} {info.get('gender','?')} {info.get('age','?'):6s} {len(cands):2d} voices  current={info.get('kokoro_voice')}  line: {len(line)} chars")
