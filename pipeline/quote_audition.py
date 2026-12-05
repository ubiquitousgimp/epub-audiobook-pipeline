#!/usr/bin/env python3
"""Hear short quoted terms both ways before deciding how a book should read them.
  quote_audition.py <book-dir> [unit...] [--n 4] [--words 3] [--backend kokoro]
A quote that sits inside one of the narrator's sentences is normally rendered as a clip of its own, with a pause before
and after (right for speech, a stutter for a term in quotation marks). This picks a few such sentences, renders each one
both ways, and writes two files to <book-dir>/audition/:
  short quotes - A separate clips.m4a      how the book reads them now
  short quotes - B folded in.m4a           with "fold_short_quotes" on
Listen to both, then choose: nothing to do for A. For B, add "fold_short_quotes": <words> to book.json for the whole book,
or to one entry in its "units" list for that chapter only, and run `build.py <book-dir> plan` again.
Nothing in the book's chunk cache or plans is touched. Renders with the book's own backend when that is a local one,
otherwise with Kokoro: the stutter comes from splitting the sentence, not from the voice."""
import argparse, copy, difflib, os, subprocess, sys, tempfile
from pathlib import Path
import numpy as np
ap = argparse.ArgumentParser(); ap.add_argument("book"); ap.add_argument("units", nargs="*"); ap.add_argument("--n", type=int, default=4)
ap.add_argument("--words", type=int, default=3); ap.add_argument("--backend")
a = ap.parse_args()
tmp = tempfile.mkdtemp(prefix="quote-audition-"); os.environ["AUDIOBOOK_CACHE"] = tmp          # plans written here, never in the real cache
sys.path.insert(0, str(Path(__file__).resolve().parent)); import build, backends
LOCAL = {"kokoro", "qwen3tts"}
if a.backend: os.environ["AUDIOBOOK_BACKEND"] = a.backend
book = build.Book(a.book)
if not a.backend and book.backend_name not in LOCAL:
    os.environ["AUDIOBOOK_BACKEND"] = "kokoro"; book = build.Book(a.book)
build.log.setLevel("ERROR")

def plan(unit, n):
    os.environ["AUDIOBOOK_FOLD_SHORT_QUOTES"] = str(n); return copy.deepcopy(build.plan_unit(book, unit))

examples = []; total = 0
for u in a.units or book.units:
    if not (book.text / f"{u}.json").exists(): continue
    off, on = plan(u, 0), plan(u, a.words)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [c["id"] for c in off], [c["id"] for c in on], autojunk=False).get_opcodes():
        if tag != "replace": continue
        total += 1
        x, y = off[i1:i2], on[j1:j2]
        if len({c.get("backend", book.backend_name) for c in x + y}) == 1 and sum(len(c["text"]) for c in y) <= 600: examples.append((u, x, y))
if not examples: raise SystemExit(f"no quotes of {a.words} words or fewer inside the narrator's sentences: nothing to choose")
step = max(1, len(examples) // a.n); picked = examples[::step][:a.n]             # spread through the book, not the first few
bname = picked[0][1][0].get("backend", book.backend_name); be = backends.load(bname); sr = be.sr

def render(chunks):
    parts = []
    for c in chunks:
        text = book.apply_lexicon(c["text"]) if getattr(be, "ipa_links", True) else c["text"]
        parts += [build.normalize(build.fade_edges(build.trim(be.tts(text, c["voice"], c["speed"]), sr, pad=0.05), sr)), np.zeros(int(c["pause"] * sr), np.float32)]
    return np.concatenate(parts[:-1])                                              # drop the pause after the last chunk

import soundfile as sf
out = book.dir / "audition"; out.mkdir(exist_ok=True); gap = np.zeros(int(1.2 * sr), np.float32)
for label, idx in (("A separate clips", 1), ("B folded in", 2)):
    audio = []
    for ex in picked: audio += [render(ex[idx]), gap]
    wav = out / f"short quotes - {label}.wav"; sf.write(wav, np.concatenate(audio[:-1]), sr, subtype="PCM_16")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-af", "loudnorm=I=-18:TP=-1.5:LRA=11", "-ar", str(sr), "-c:a", "aac", "-b:a", "96k", str(wav.with_suffix(".m4a"))], check=True); wav.unlink()
    print(f"wrote {wav.with_suffix('.m4a')}")
print(f"{total} places in {len(a.units or book.units)} unit(s) would change; {len(picked)} are in the two files, in the same order, rendered with {bname}:")
for u, x, y in picked: print(f"  {u}: {len(x)} clips -> {len(y)}   …{y[0]['text'][:70]!r}")
print(f'A = as now. To choose B: "fold_short_quotes": {a.words} in book.json (whole book) or on a unit in "units" (that chapter), then plan again.')
