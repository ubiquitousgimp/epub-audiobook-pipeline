#!/usr/bin/env python3
"""Import checkpoint zips as the browser saves them: the local half of colab/checkpoint_cell.py.
  watch_downloads.py <book-dir> [--from DIR] [--keep DIR] [--once]
Every 20 seconds, each breeze_ckpt_NNN.zip in the downloads folder (--from, default ~/Downloads) is checked, imported into the
chunk cache with import_chunks.py, and moved to --keep (default: a colab-zips folder next to the book's chunk cache). A second
copy of a zip that is already there ("breeze_ckpt_003 (1).zip", from asking for a download twice) is deleted if it is
byte-for-byte the same, and left alone if it is not. Ctrl-C stops it; --once makes one pass and exits.
If zips stop arriving while the render is still going, look at the Colab tab: the browser is probably asking whether to
allow multiple downloads."""
import argparse, datetime, hashlib, os, re, shutil, subprocess, sys, time, zipfile
from pathlib import Path
HERE = Path(__file__).resolve().parent; sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("AUDIOBOOK_BACKEND", "breeze")
import build
ap = argparse.ArgumentParser(); ap.add_argument("book"); ap.add_argument("--from", dest="src", default=str(Path.home() / "Downloads")); ap.add_argument("--keep"); ap.add_argument("--once", action="store_true")
a = ap.parse_args(); book = build.Book(a.book); src = Path(a.src).expanduser()
keep = Path(a.keep).expanduser() if a.keep else Path(book.out).parent.parent / "colab-zips"; keep.mkdir(parents=True, exist_ok=True)
NAME = re.compile(r"^(breeze_ckpt_\d+)(?: \(\d+\))?\.zip$"); warned = set()
def say(m): print(f"{datetime.datetime.now():%m-%d %H:%M:%S} {m}", flush=True)
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def whole(p):
    """True once the browser has finished writing the file and it is a sound zip."""
    if p.with_name(p.name + ".crdownload").exists() or time.time() - p.stat().st_mtime < 5: return False
    try:
        with zipfile.ZipFile(p) as z: return z.testzip() is None
    except zipfile.BadZipFile: return False
def one_pass():
    for p in sorted(src.glob("breeze_ckpt_*.zip"), key=lambda p: (len(p.name), p.name)):      # "x.zip" before "x (1).zip"
        m = NAME.match(p.name)
        if not m: continue
        if not whole(p):
            if time.time() - p.stat().st_mtime > 120 and p not in warned: warned.add(p); say(f"{p.name}: not a readable zip (a broken or unfinished download). Left where it is")
            continue
        kept = keep / (m.group(1) + ".zip")
        if kept.exists():
            if sha(kept) == sha(p): p.unlink(); say(f"{p.name}: a second copy of {kept.name}, deleted")
            else: say(f"{p.name}: differs from the {kept.name} already imported. Left where it is: look at it by hand")
            continue
        r = subprocess.run([sys.executable, str(HERE / "import_chunks.py"), a.book, str(p)], capture_output=True, text=True)
        lines = [l for l in r.stdout.splitlines() if l.startswith("imported")] or [(r.stderr.strip() or "no output")[-200:]]
        say(f"{p.name}: {lines[0][:160]}")
        if r.returncode == 0: shutil.move(str(p), str(kept))
say(f"watching {src} for breeze_ckpt_*.zip; imported zips are kept in {keep}")
while True:
    one_pass()
    if a.once: break
    time.sleep(20)
