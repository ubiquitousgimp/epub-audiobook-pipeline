#!/usr/bin/env python3
"""Audit every Storyteller v2 read-along from its .storyteller/report.json: aligned audio %, unaligned tracks, sentences aligned, not-found chapters.
  audit.py [ASSETS_DIR]   default $STORYTELLER_ASSETS or ./assets (Storyteller's data/assets folder).
Storyteller v2 only (web-v2.x). On v3 the server keeps a fuller report per book: use v3.py report.
The report gives no length for a track that was not aligned at all. Storyteller deletes its transcoded audio when a book is
done, so the length can usually not be measured afterwards either: the percentage is then marked with * and counts only the
tracks that were placed, and a book can show 99% with a whole chapter missing. Always read the unal.trk column next to it.
(While the transcoded files still exist, the script measures them with ffprobe and the figure is complete.)"""
import json, os, glob, sys, subprocess, shutil
def track_seconds(book_dir, fp):
    if not shutil.which("ffprobe"): return None
    for cand in (fp, os.path.join(book_dir, fp), os.path.join(book_dir, "transcoded audio", os.path.basename(fp)), os.path.join(book_dir, "audio", os.path.basename(fp))):
        if os.path.isfile(cand):
            try: return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", cand], capture_output=True, text=True, timeout=60).stdout.strip())
            except Exception: return None
    return None
os.chdir(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("STORYTELLER_ASSETS", "assets"))
rows = []
for d in sorted(os.listdir(".")):
    rp = f"{d}/.storyteller/report.json"
    if not os.path.exists(rp): continue
    r = json.load(open(rp))
    dur = sum(a.get("duration", 0) for a in r["audioFiles"]); ald = sum(a.get("alignedDuration", 0) for a in r["audioFiles"])
    un_audio = r["unalignedAudioFiles"]; n_audio = len(r["audioFiles"]) + len(un_audio)
    un_secs = [track_seconds(d, u.get("filepath", "")) for u in un_audio]; unknown = any(x is None for x in un_secs)
    dur += sum(x for x in un_secs if x)          # unaligned tracks count as audio with nothing aligned
    sent = sum(c["chapterSentenceCount"] for c in r["chapters"]); als = sum(c["alignedSentenceCount"] for c in r["chapters"])
    nf = [u["href"] for u in r["unalignedChapters"] if u["reason"] == "not-found"]
    nf_text = sum(len(u.get("start", "")) + len(u.get("end", "")) for u in r["unalignedChapters"] if u["reason"] == "not-found")
    ali = glob.glob(f"{d}/aligned/*.epub"); asz = os.path.getsize(ali[0]) / 1e6 if ali else 0
    ebk = glob.glob(f"{d}/text/*.epub"); esz = os.path.getsize(ebk[0]) / 1e6 if ebk else 0
    rows.append((d[:48], dur / 3600, ald / max(dur, 1), len(un_audio), n_audio, als, sent, len(nf), asz, esz, unknown))
print(f"{'book':48} {'audio_h':>7} {'aligned%':>8} {'unal.trk':>8} {'sent_ok/total':>14} {'notfound_ch':>11} {'ra_MB':>7} {'ebook_MB':>8}")
for d, h, frac, ua, na, als, sent, nf, asz, esz, unknown in sorted(rows, key=lambda x: x[2]):
    print(f"{d:48} {h:7.1f} {frac*100:6.1f}%{'*' if unknown else ' '} {ua:3d}/{na:<4d} {als:6d}/{sent:<7d} {nf:11d} {asz:7.0f} {esz:8.1f}")
print(len(rows), "books with reports")
if any(r[-1] for r in rows): print("* the length of the unaligned tracks is unknown (Storyteller has removed its transcoded audio), so audio_h and aligned% leave them out.\n  A few short unaligned tracks are usually credits; compare audio_h with the audiobook's real length to be sure nothing bigger is missing.")
