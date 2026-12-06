#!/usr/bin/env python3
"""Pack the Breeze chunks that still need rendering into <book-dir>/breeze_job.zip for a GPU notebook (docs/COLAB.md).
  export_jobs.py <book-dir> [unit...]        chunks planned for the breeze backend that are not in the cache yet
  export_jobs.py <book-dir> --skip-uncast    the same, but leave out chunks whose voice has no reference clip yet
  export_jobs.py <book-dir> --design         audition clips for every breeze_voices.json entry that has no reference yet
Run `build.py <book-dir> plan` first. <book-dir>/breeze_voices.json:
  {"narrator": {"ref_audio": "voices/narrator.flac", "ref_text": "The exact words spoken in that clip."},
   "old-man":  {"design": "An elderly man with a dry, slow, gravelly voice.", "sample": "About ten seconds of your own words."}}
An entry with ref_audio is ready to render with. An entry with only design + sample is a voice still to be made: --design
renders the sample a few times from the description; keep the take you like as ref_audio, with the sample as ref_text."""
import json, sys, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import build
from backends.breeze import split_tag
HERE = Path(__file__).resolve().parent
ROOT = "/content/job"                       # where the notebook unpacks the zip
CPS = 16.6                                  # characters per second of speech, measured on one chapter
DESIGN_SEEDS = (42, 7, 1234)

def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]; design = "--design" in sys.argv
    skip_uncast = "--skip-uncast" in sys.argv; skipped = {}      # pack what can be rendered now; leave chunks whose voice has no clip yet for a later job
    if not args: raise SystemExit(__doc__)
    book = build.Book(args[0]); vp = book.dir / "breeze_voices.json"
    if not vp.exists(): raise SystemExit(f"{vp} is missing (see the top of this file)")
    voices = build.jload(vp); jobs = []; refs = {}
    if design:
        for name, v in voices.items():
            if v.get("ref_audio") or not v.get("design"): continue
            if not v.get("sample"): raise SystemExit(f"breeze_voices.json: {name} needs a 'sample' sentence to speak")
            for s in DESIGN_SEEDS:
                jobs.append({"id": f"{name}-s{s}", "text": v["sample"], "instruction": v["design"], "cfg": 4, "seed": s, "out": f"{ROOT}/out/_design/{name}-s{s}.wav"})
    else:
        seen = set()
        for u in args[1:] or book.units:
            pp = book.out / u / "plan.json"
            if not pp.exists(): raise SystemExit(f"{pp} is missing: run build.py {args[0]} plan first")
            for c in build.jload(pp)["chunks"]:
                if c.get("backend", book.backend_name) != "breeze" or c.get("clip") or c["id"] in seen or build.valid_wav(build.chunk_wav(book, u, c)): continue
                v = voices.get(c["voice"])
                if skip_uncast and (not v or not v.get("ref_audio")): skipped[c["voice"]] = skipped.get(c["voice"], 0) + 1; continue
                if not v or not v.get("ref_audio"): raise SystemExit(f"breeze_voices.json has no reference clip for voice {c['voice']!r} (unit {u}, speaker {c.get('speaker')!r})")
                src = book.dir / v["ref_audio"]
                if not src.is_file(): raise SystemExit(f"reference clip not found: {src}")
                refs[c["voice"]] = src; seen.add(c["id"])
                text, ins = split_tag(c["text"])
                jobs.append({"id": c["id"], "text": text, "ref_audio": f"{ROOT}/voices/{c['voice']}{src.suffix}", "ref_text": v["ref_text"].strip(),
                             **({"instruction": ins, "cfg": 4.0} if ins else {"cfg": 1.0}), "seed": 42, "out": f"{ROOT}/out/{u}/{c['id']}.wav"})
    if skipped: print(f"left for a later job (no reference clip yet): {skipped}")
    if not jobs: print("nothing to render: every breeze chunk is already in the cache" if not design else "no voices waiting for a design"); return
    out = book.dir / "breeze_job.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("jobs.json", json.dumps(jobs, ensure_ascii=False))
        z.write(HERE / "render_breeze.py", "render_breeze.py")
        for name, src in refs.items(): z.write(src, f"voices/{name}{src.suffix}")
    chars = sum(len(j["text"]) for j in jobs); hours = chars / CPS / 3600
    print(f"{out}: {len(jobs)} chunks, {chars} characters, about {hours * 60:.0f} min of audio ({hours:.1f} h); voices {sorted(refs) or '(design)'}")
    print(f"on a Colab L4 in fast mode (about 1x realtime) allow roughly {hours * 60 + 8:.0f} min of GPU time")
    print("this zip holds the book's text: keep it private and delete it when the render is back")

if __name__ == "__main__": main()
