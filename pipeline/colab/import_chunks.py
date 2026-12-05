#!/usr/bin/env python3
"""Copy chunks rendered on a GPU into the chunk cache, giving them the same trim, fade and level as a local synth.
  import_chunks.py <book-dir> <breeze_out.zip | folder>     the notebook's download: out/<unit>/<chunk-id>.flac (or .wav)
Then: build.py <book-dir> assemble, verify.py <book-dir>, build.py <book-dir> book."""
import io, re, sys, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build
NAME = re.compile(r"(?:^|/)out/([\w.\-]+)/([0-9a-f]{12})\.(flac|wav)$")      # nothing else in the archive is read

def main():
    if len(sys.argv) != 3: raise SystemExit(__doc__)
    import soundfile as sf
    book = build.Book(sys.argv[1]); src = Path(sys.argv[2]); found = {}
    if src.is_dir():
        for p in src.rglob("*"):
            m = NAME.search(p.as_posix())
            if m: found[(m.group(1), m.group(2))] = p.read_bytes
    else:
        z = zipfile.ZipFile(src)
        for n in z.namelist():
            m = NAME.search(n)
            if m: found[(m.group(1), m.group(2))] = (lambda n=n: z.read(n))
    got = miss = odd = 0
    for u in book.units:
        pp = book.out / u / "plan.json"
        if not pp.exists(): continue
        for c in build.jload(pp)["chunks"]:
            if c.get("backend", book.backend_name) != "breeze" or c.get("clip"): continue
            dst = build.chunk_wav(book, u, c)
            if build.valid_wav(dst): continue
            rd = found.get((u, c["id"])) or next((f for (fu, fi), f in found.items() if fi == c["id"]), None)    # the same line in another unit is the same audio
            if rd is None: miss += 1; continue
            a, sr = sf.read(io.BytesIO(rd()), dtype="float32", always_2d=True); a = a.mean(axis=1)
            if sr != 24000: raise SystemExit(f"{u}/{c['id']}: {sr} Hz, expected 24000")
            a = build.normalize(build.fade_edges(build.trim(a, sr, pad=0.05), sr)); prob = build.check(a, sr, c["text"])
            if prob: odd += 1; build.log.warning(f"{u} #{c['i']}: {prob} :: {c['text'][:60]!r} (kept; verify.py --reroll will drop it if it is wrong)")
            dst.parent.mkdir(parents=True, exist_ok=True); tmp = dst.with_suffix(".tmp.wav"); sf.write(tmp, a, sr, subtype="PCM_16"); tmp.rename(dst); got += 1
    print(f"imported {got} chunks ({odd} with an odd length), {miss} still missing" + ("" if miss else ": run build.py assemble, then verify.py"))
    if miss: print("re-run export_jobs.py for the rest (it packs only what is missing)")

if __name__ == "__main__": main()
