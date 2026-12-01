#!/usr/bin/env python3
"""Coverage check: what text in each unit's EPUB file will NOT be narrated? Run after extract.py, before building.
Rule (user, 2026-10-25): narrate everything inside a chapter (sidebars, boxes, lists, pull quotes); only skip WHOLE
sections (notes, index, equations). Anything unspoken in the middle of a chapter breaks Storyteller read-alongs.
  coverage.py <book-dir> [min_words=8]      lists every unspoken block >= min_words with its position"""
import sys, re, json, zipfile, html, difflib
from pathlib import Path
def W(t): return re.findall(r"[a-z0-9']+", html.unescape(t).lower().replace("’", "'"))
book = Path(sys.argv[1]); mn = int(sys.argv[2]) if len(sys.argv) > 2 else 8
cfg = json.loads((book / "book.json").read_text()); z = zipfile.ZipFile(book / cfg["epub"])
units = json.loads((book / "units.json").read_text()) if (book / "units.json").exists() else cfg["units"]
bad = 0
for u in cfg["units"]:
    if not u.get("href"): continue
    tf = book / "text" / f"{u['id']}.json"
    if not tf.exists(): continue
    spoken = W(" ".join(p.get("text", "") for p in json.loads(tf.read_text())["paras"]))
    try: h = z.read(u["href"]).decode("utf8", "ignore")
    except KeyError: continue
    text = W(re.sub(r"<[^>]+>", " ", h.split("<body", 1)[-1]))
    sm = difflib.SequenceMatcher(None, text, spoken, autojunk=False)
    gaps = [(a1, a2) for op, a1, a2, b1, b2 in sm.get_opcodes() if op in ("delete", "replace") and a2 - a1 >= mn]
    where = lambda a, b=None: "END" if (b is not None and b >= len(text) - 2) or a > 0.9 * len(text) else ("START" if a < 0.05 * len(text) else "MIDDLE")
    if gaps:
        print(f"{u['id']:16} {len(text):6d} words, {sum(b - a for a, b in gaps):5d} unspoken in {len(gaps)} block(s)")
        for a, b in gaps[:6]:
            w = where(a, b); print(f"   {w:6} [{a}] {b - a:4d} words: {' '.join(text[a:a + 16])!r}"); bad += (w == "MIDDLE" and b - a >= 20)   # tiny figure legends are harmless
print(f"{bad} unspoken block(s) of 20+ words in the MIDDLE of a chapter" + (" -> narrate them (extract config) before building" if bad else " - OK"))
