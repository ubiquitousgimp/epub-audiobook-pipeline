#!/usr/bin/env python3
"""Audit every Storyteller read-along from its .storyteller/report.json: aligned audio %, unaligned tracks, sentences aligned, not-found chapters. 
  audit.py [ASSETS_DIR]   default $STORYTELLER_ASSETS or ./assets (Storyteller's data/assets folder)."""
import json, os, glob, sys
os.chdir(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("STORYTELLER_ASSETS", "assets"))
rows = []
for d in sorted(os.listdir(".")):
    rp = f"{d}/.storyteller/report.json"
    if not os.path.exists(rp): continue
    r = json.load(open(rp))
    dur = sum(a.get("duration", 0) for a in r["audioFiles"]); ald = sum(a.get("alignedDuration", 0) for a in r["audioFiles"])
    un_audio = r["unalignedAudioFiles"]; n_audio = len(r["audioFiles"]) + len(un_audio)
    sent = sum(c["chapterSentenceCount"] for c in r["chapters"]); als = sum(c["alignedSentenceCount"] for c in r["chapters"])
    nf = [u["href"] for u in r["unalignedChapters"] if u["reason"] == "not-found"]
    nf_text = sum(len(u.get("start", "")) + len(u.get("end", "")) for u in r["unalignedChapters"] if u["reason"] == "not-found")
    ali = glob.glob(f"{d}/aligned/*.epub"); asz = os.path.getsize(ali[0]) / 1e6 if ali else 0
    ebk = glob.glob(f"{d}/text/*.epub"); esz = os.path.getsize(ebk[0]) / 1e6 if ebk else 0
    rows.append((d[:48], dur / 3600, ald / max(dur, 1), len(un_audio), n_audio, als, sent, len(nf), asz, esz))
print(f"{'book':48} {'audio_h':>7} {'aligned%':>8} {'unal.trk':>8} {'sent_ok/total':>14} {'notfound_ch':>11} {'ra_MB':>7} {'ebook_MB':>8}")
for d, h, frac, ua, na, als, sent, nf, asz, esz in sorted(rows, key=lambda x: x[2]):
    print(f"{d:48} {h:7.1f} {frac*100:7.1f}% {ua:3d}/{na:<4d} {als:6d}/{sent:<7d} {nf:11d} {asz:7.0f} {esz:8.1f}")
print(len(rows), "books with reports")
