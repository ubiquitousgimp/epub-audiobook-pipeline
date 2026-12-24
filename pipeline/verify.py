#!/usr/bin/env python3
"""Transcribe every rendered chunk with the local whisper-server and compare it with the text it was supposed to say.
Autoregressive models (Qwen3-TTS) occasionally skip, repeat or wander; Kokoro never does. Flags chunks whose
word-level similarity is low or whose length is off, writes books/<id>/verify-<backend>.json and prints a report.
  verify.py <book-dir> [unit...]            report only
  verify.py <book-dir> --reroll [unit...]   delete the flagged chunks' wavs so the next `synth` re-renders them
Whisper: any OpenAI-compatible /audio/transcriptions endpoint (e.g. whisper.cpp server); set WHISPER_URL."""
import sys, os, re, json, subprocess, difflib
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
WHISPER = os.environ.get("WHISPER_URL", "http://127.0.0.1:8765/audio/transcriptions")
TAG = re.compile(r"^\[[^\]]+\]\s*")
ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "- - twenty thirty forty fifty sixty seventy eighty ninety".split()
def n2w(n):
    if n < 20: return ONES[n]
    if n < 100: return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    if n < 1000: return ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " and " + n2w(n % 100))
    if 1900 <= n <= 2099 and n % 100: return n2w(n // 100) + " " + (("oh " + ONES[n % 100]) if n % 100 < 10 else n2w(n % 100))   # years as spoken
    if n < 1000000: return n2w(n // 1000) + " thousand" + ("" if n % 1000 == 0 else " " + n2w(n % 1000))
    return str(n)
def words(t, fillers=False):
    t = t.lower().replace("’", "'").replace("-", " ")
    t = re.sub(r"\b(\d+)(st|nd|rd|th)\b", lambda m: m.group(1), t)                       # 22nd -> 22 (both sides)
    t = re.sub(r"\b\d{1,3}(,\d{3})+\b", lambda m: m.group(0).replace(",", ""), t)        # 4,467 -> 4467
    t = re.sub(r"\b\d+\b", lambda m: n2w(int(m.group(0))) if int(m.group(0)) < 1000000 else m.group(0), t)   # digits -> words (whisper writes digits, our text may spell them)
    return [w for w in re.findall(r"[a-z']+", t) if fillers or w not in ("and", "oh")]
def heard(wav):
    r = subprocess.run(["curl", "-s", "-m", "120", "-F", f"file=@{wav}", "-F", "response_format=json", "-F", "language=en", "-F", "temperature=0", WHISPER], capture_output=True, text=True)
    try: return json.loads(r.stdout)["text"]
    except Exception: return None      # endpoint down or not a transcription: the chunk was NOT checked
def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]; reroll = "--reroll" in sys.argv
    book = build.Book(args[0]); units = args[1:] or book.units; rows = []; flagged = []; errors = 0
    for u in units:
        plan = build.jload(book.out / u / "plan.json")
        for c in plan["chunks"]:
            wav = build.chunk_wav(book, u, c)
            if not wav.exists(): continue
            want = TAG.sub("", c["text"]); got = heard(wav)
            if got is None:          # never flag (or --reroll) a chunk just because whisper could not be reached
                errors += 1
                if errors >= 5 and not rows: raise SystemExit(f"no answer from {WHISPER}: nothing was checked and nothing was deleted (set WHISPER_URL)")
                continue
            a, b = words(want), words(got)
            if not a: a, b = words(want, True), words(got, True)      # a chunk that is only "and" / "Oh," used to be flagged every time (nothing left to compare)
            sim = difflib.SequenceMatcher(None, a, b).ratio() if a else 1.0
            ln = len(b) / max(1, len(a)); bad = sim < 0.75 or ln < 0.6 or ln > 1.5
            rows.append({"unit": u, "i": c["i"], "id": c["id"], "backend": c.get("backend", book.backend_name), "sim": round(sim, 3), "len_ratio": round(ln, 2), "bad": bad, "want": want, "heard": got.strip()})
            if bad: flagged.append(rows[-1]); print(f"FLAG {u} #{c['i']} sim={sim:.2f} len={ln:.2f}\n   want: {want[:110]}\n   heard: {got.strip()[:110]}", flush=True)
        print(f"{u}: {sum(r['unit']==u for r in rows)} chunks checked, {sum(r['unit']==u and r['bad'] for r in rows)} flagged", flush=True)
    out = book.dir / f"verify-{book.backend_name}.json"; out.write_text(json.dumps(rows, ensure_ascii=False, indent=1))
    print(f"TOTAL {len(rows)} chunks, {len(flagged)} flagged -> {out}")
    if errors: print(f"{errors} chunk(s) could not be transcribed ({WHISPER}); they were not checked and are not flagged")
    if reroll and flagged:
        for r in flagged: build.chunk_wav(book, r["unit"], {"id": r["id"], "backend": r["backend"]}).unlink(missing_ok=True)
        print(f"deleted {len(flagged)} chunk wavs; run `build.py {args[0]} synth` then `assemble` + `book`")
if __name__ == "__main__": main()
