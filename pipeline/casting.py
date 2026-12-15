#!/usr/bin/env python3
"""Cast Breeze voices by ear: several written descriptions per role, several takes of each, one page to listen and pick.

  casting.py plan   <book-dir> [...]               audition/spec.json -> audition/manifest.json (free, instant)
  casting.py render <book-dir> [...] [--clips-only] make the clips, then read a passage of the book in each (this Mac, resumable)
  casting.py page   <out.html> <book-dir> [...] [--embed clips|all] [--title T]
  casting.py pick   <picks.txt | -> <book-dir> [...]   apply the picks you pasted back from the page

You write <book-dir>/audition/spec.json:
  {"roles": {"narrator": {"who": "who this voice is speaking for: the character as the book gives them, without spoilers",
                          "note": "optional smaller line, e.g. how much of the book the part is",
                          "sample": "about ten seconds of your own words, in the register of the book",
                          "candidates": {"a": "A man in his sixties, dry and unhurried ...", "b": "..."},
                          "passage": {"unit": "ch01", "speaker": "", "skip": 0}}},
   "seeds": [42, 7, 1234]}
A role can also "borrow" a take that already exists, such as another book's narrator: add
  "borrow": [{"cand": "d", "seed": 7, "design": "its description", "sample": "the exact words spoken in its clip"}]
and copy the clip to audition/breeze/<role>-d-s7.wav and .m4a. (Designing it again here would give a different voice.)
passage.speaker "" = narration; a speaker label = that speaker's quoted lines (needs scripts/<unit>.json). skip = characters
of that text to pass over first. Write "who" for every role: a description of a voice is easy to hear, but the listener needs to know whose it is.

Per candidate and seed, render makes two things:
  audition/breeze/<role>-<cand>-s<seed>.wav/.m4a   the sample spoken from the description (each take is a different voice)
  audition/clone/<role>-<cand>-s<seed>.m4a         three consecutive chunks of the book cloned from that clip
The clip tells you whether you like a voice; the passage tells you whether it survives cloning, which is what the book will
be made of. Some takes sound right for ten seconds and fall apart over a paragraph.

page links the audio by relative path, so write it into the folder that holds the book folders and open it in a browser.
--embed puts the audio inside the HTML (clips, or clips and passages) so that one file can go to a phone.
pick copies each chosen clip to <book-dir>/voices/ and writes the voice to breeze_voices.json under the role's name, with
ref_audio and ref_text set. Point cast.json at those names (backends.breeze) and the book is ready to plan and render."""
import base64, html, json, os, re, shutil, subprocess, sys, tempfile, time, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
SEEDS = (42, 7, 1234); NCHUNK = 3; SR = 24000
MODEL_ID = os.environ.get("BREEZE_MLX_MODEL", "mlx-community/Breeze-TTS-2-mlx")

def passage(bdir, p):
    """The text a role is auditioned on: narration, or one speaker's quoted lines, as the chunks the book would be cut into."""
    doc = build.jload(bdir / "text" / f"{p['unit']}.json"); who = p.get("speaker", "")
    sp = build.jload(bdir / "scripts" / f"{p['unit']}.json")["speakers"] if who else {}
    texts = []; q = 0
    for para in doc["paras"]:
        for s in para.get("spans", []) if isinstance(para.get("spans"), list) else []:
            if s[0] == "d":
                q += 1
                if who and sp.get(str(q)) == who: texts.append(s[1].strip())
            elif s[0] == "n" and not who: texts.append(s[1].strip())
    t = " ".join(x for x in texts if x)[p.get("skip", 0):]
    if p.get("skip"): t = t[t.find(". ") + 2:]                       # start at a sentence
    chunks = [c for c in build.chunk_text(t[:2500], (300, 380)) if len(c) > 40][:NCHUNK]
    if len(chunks) < NCHUNK: print(f"  note: only {len(chunks)} chunk(s) for {bdir.name}:{p}")
    return chunks

def spec_of(bdir): return build.jload(bdir / "audition" / "spec.json")
def manifest(bdir):
    p = bdir / "audition" / "manifest.json"
    if not p.exists(): raise SystemExit(f"{bdir.name}: no audition/manifest.json; run `casting.py plan {bdir}` first")
    return build.jload(p)

def plan(books):
    for bdir in books:
        spec = spec_of(bdir); man = []
        for role, r in spec["roles"].items():
            n = len(passage(bdir, r["passage"]))
            for cand, desc in r["candidates"].items():
                for s in spec.get("seeds", SEEDS):
                    man.append({"role": role, "cand": cand, "seed": s, "id": f"{role}-{cand}-s{s}", "design": desc, "sample": r["sample"], "chunks": n})
            for x in r.get("borrow", []):                              # a take made elsewhere (another book's audition): its clip is copied in by hand
                man.append({"role": role, "cand": x["cand"], "seed": x["seed"], "id": f"{role}-{x['cand']}-s{x['seed']}", "design": x["design"], "sample": x["sample"], "chunks": n})
        (bdir / "audition" / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
        print(f"{bdir.name}: {len(man)} candidate voices in {len(spec['roles'])} roles")

def m4a(wav): subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-c:a", "aac", "-b:a", "128k", str(wav.with_suffix(".m4a"))], check=True)

def render(books, clips_only=False):
    import numpy as np, soundfile as sf
    jobs = [(b, m) for b in books for m in manifest(b)]
    need_clip = [(b, m) for b, m in jobs if not (b / "audition" / "breeze" / f"{m['id']}.wav").exists()]
    need_pass = [] if clips_only else [(b, m) for b, m in jobs if not (b / "audition" / "clone" / f"{m['id']}.m4a").exists()]
    if not need_clip and not need_pass: print("nothing to render: every clip and passage is there"); return
    warnings.filterwarnings("ignore")
    c = Path.home() / ".cache/huggingface/hub" / ("models--" + MODEL_ID.replace("/", "--")) / "snapshots"
    if c.is_dir() and any(c.iterdir()): os.environ.setdefault("HF_HUB_OFFLINE", "1")      # weights are on disk: no call to Hugging Face
    import mlx.core as mx
    from mlx_audio.tts.utils import load_model
    model = load_model(MODEL_ID); gap = np.zeros(int(0.3 * SR), np.float32)
    def speak(text, **kw):
        o = [np.array(r.audio, dtype=np.float32).reshape(-1) for r in model.generate(text=text, max_tokens=1500, repetition_penalty=1.1, split_pattern=None, **kw) if r.audio is not None]
        mx.clear_cache(); return np.concatenate(o) if o else np.zeros(0, np.float32)
    print(f"{len(need_clip)} clip(s), then {len(need_pass)} passage(s)", flush=True)
    for b, m in need_clip:                                             # all clips first: they are quick, and something to listen to early
        t = time.time(); d = b / "audition" / "breeze"; d.mkdir(parents=True, exist_ok=True)
        au = speak(m["sample"], instruct=m["design"], cfg_scale=4.0, seed=m["seed"])
        sf.write(d / f"{m['id']}.wav", au, SR, subtype="PCM_16"); m4a(d / f"{m['id']}.wav")
        print(f"clip {b.name}:{m['id']}: {len(au) / SR:.1f}s in {time.time() - t:.0f}s", flush=True)
    chunks = {}
    for b, m in need_pass:
        t = time.time(); d = b / "audition" / "clone"; d.mkdir(parents=True, exist_ok=True)
        if (b, m["role"]) not in chunks: chunks[b, m["role"]] = passage(b, spec_of(b)["roles"][m["role"]]["passage"])
        parts = [speak(c, ref_audio=str(b / "audition" / "breeze" / f"{m['id']}.wav"), ref_text=m["sample"].strip(), seed=42, cfg_scale=1.0) for c in chunks[b, m["role"]]]
        wav = d / f"{m['id']}.wav"; sf.write(wav, np.concatenate([x for p in parts for x in (p, gap)]), SR, subtype="PCM_16"); m4a(wav); wav.unlink()
        print(f"passage {b.name}:{m['id']}: {sum(len(p) for p in parts) / SR:.0f}s in {time.time() - t:.0f}s", flush=True)
    print("ALL_DONE", time.strftime("%H:%M:%S"))

CSS = """:root{color-scheme:light dark} body{font:15px/1.45 -apple-system,system-ui,sans-serif;max-width:1100px;margin:24px auto;padding:0 16px}
h1{font-size:22px} h2{font-size:19px;margin-top:38px;border-bottom:1px solid #8886;padding-bottom:4px} h3{font-size:16px;margin:22px 0 2px}
.who{margin:2px 0 6px;max-width:800px} .note{opacity:.75;margin:0 0 8px} .cand{margin:12px 0 4px;font-size:14px} .cand b{font-size:15px}
.takes{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}
.take{border:1px solid #8885;border-radius:8px;padding:8px 10px} .take label{font-weight:600;display:block;margin-bottom:4px}
.take small{display:block;opacity:.7;margin-top:4px} audio{width:100%;height:32px} .missing{opacity:.5;font-size:13px}
textarea{width:100%;height:150px;font:13px ui-monospace,monospace} .bar{position:sticky;top:0;background:Canvas;padding:6px 0;border-bottom:1px solid #8885;font-size:13px;z-index:2}"""
JS = """const roles = %s;
const picked = r => document.querySelector('input[name="'+r+'"]:checked');
function upd(){
  document.getElementById('picks').value = roles.map(r => r + ' = ' + (picked(r) ? picked(r).value : '?')).join('\\n');
  try { localStorage.setItem(KEY, JSON.stringify(Object.fromEntries(roles.map(r => [r, (picked(r)||{}).value||''])))); } catch(e) {}
  document.getElementById('bar').innerHTML = roles.map(r => '<a href="#'+r+'">'+r.split(':')[1]+(picked(r) ? ' ✓' : '')+'</a>').join(' · '); }
const KEY = 'picks:' + roles.join(',');
try { const s = JSON.parse(localStorage.getItem(KEY)||'{}'); for (const r in s) { const e = document.querySelector('input[name="'+r+'"][value="'+s[r]+'"]'); if (e) e.checked = true; } } catch(e) {}
document.addEventListener('change', upd); upd();
document.addEventListener('play', e => { document.querySelectorAll('audio').forEach(a => { if (a !== e.target) a.pause(); }); }, true);"""

def page(out, books, embed="", title="Voice casting"):
    def player(b, m, kind, label):
        p = b / "audition" / kind / f"{m['id']}.m4a"
        if not p.exists(): return f'<div class="missing">{label}: not rendered yet</div>'
        if not embed: return f'<small>{label}</small><audio controls preload="none" src="{os.path.relpath(p, out.parent)}"></audio>'
        if kind == "clone" and embed != "all": return ""
        t = Path(tempfile.gettempdir()) / "casting_embed.m4a"            # a smaller mono encode, as a standard .m4a a phone will play
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(p), "-ac", "1", "-c:a", "aac", "-b:a", "56k" if kind == "breeze" else "40k", "-movflags", "+faststart", str(t)], check=True)
        return f'<small>{label}</small><audio controls preload="none" src="data:audio/mp4;base64,{base64.b64encode(t.read_bytes()).decode()}"></audio>'
    h = [f'<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(title)}</title><style>{CSS}</style><h1>{html.escape(title)}</h1>',
         '<p class="note">Each take is a different voice. <b>Clip</b> is the ten-second sample the voice was made from; <b>Passage</b> is the book read in that voice, which is what you would actually hear. Tick one take per role; your picks collect in the box at the bottom.</p>',
         '<div class="bar" id="bar"></div>']
    roles = []
    for b in books:
        spec = spec_of(b)["roles"]; seen = {}
        h.append(f"<h2>{html.escape(build.jload(b / 'book.json').get('title', b.name))}</h2>")
        for m in manifest(b): seen.setdefault(m["role"], {}).setdefault(m["cand"], []).append(m)
        for role, cands in seen.items():
            key = f"{b.name}:{role}"; roles.append(key)
            h.append(f'<h3 id="{key}">{html.escape(role.capitalize())}</h3>')
            for k in ("who", "note"):                                # who the voice speaks for, then anything else worth knowing
                if spec.get(role, {}).get(k): h.append(f'<p class="{k}">{html.escape(spec[role][k])}</p>')
            for cand, takes in cands.items():
                h.append(f'<div class="cand"><b>{cand.upper()}</b> &nbsp;{html.escape(takes[0]["design"])}</div><div class="takes">')
                for m in takes:
                    h.append(f'<div class="take"><label><input type="radio" name="{key}" value="{cand}-s{m["seed"]}"> {cand.upper()} · take {m["seed"]}</label>{player(b, m, "breeze", "Clip")}{player(b, m, "clone", "Passage")}</div>')
                h.append("</div>")
    h.append(f'<h2>Your picks</h2><textarea id="picks" readonly></textarea><script>{JS % json.dumps(roles)}</script>')
    out.write_text("\n".join(h)); print(f"{out}: {len(roles)} roles, {out.stat().st_size / 1048576:.1f} MB")

def pick(src, books):
    by = {b.name: b for b in books}; n = 0
    for line in (sys.stdin.read() if src == "-" else Path(src).read_text()).splitlines():
        g = re.match(r"\s*([^:\s]+):(\S+)\s*=\s*(\S+)-s(\d+)\s*$", line)
        if not g:
            if line.strip() and not line.strip().endswith("?"): print(f"  skipped: {line.strip()}")
            continue
        book, role, cand, seed = g.groups()
        if book not in by: print(f"  skipped (book not named on the command line): {line.strip()}"); continue
        b = by[book]; vid = f"{role}-{cand}-s{seed}"; clip = b / "audition" / "breeze" / f"{vid}.wav"
        m = next((m for m in manifest(b) if m["id"] == vid), None)
        if not m or not clip.exists(): print(f"  skipped (no such take): {line.strip()}"); continue
        (b / "voices").mkdir(exist_ok=True); shutil.copy2(clip, b / "voices" / clip.name)
        vp = b / "breeze_voices.json"; vs = build.jload(vp) if vp.exists() else {}
        vs[role] = {"design": m["design"], "sample": m["sample"], "ref_audio": f"voices/{clip.name}", "ref_text": m["sample"].strip()}
        vp.write_text(json.dumps(vs, ensure_ascii=False, indent=1)); n += 1; print(f"{book}: voice {role!r} = {vid}")
    print(f"{n} voice(s) written. Use these names in cast.json under backends.breeze.")

def main():
    a = sys.argv[1:]
    def opt(name, default=""):
        if name not in a: return default
        i = a.index(name); v = a[i + 1]; del a[i:i + 2]; return v
    embed = opt("--embed"); title = opt("--title", "Voice casting"); clips_only = "--clips-only" in a
    a = [x for x in a if x != "--clips-only"]
    if len(a) < 2 or a[0] not in ("plan", "render", "page", "pick") or (a[0] in ("page", "pick") and len(a) < 3): raise SystemExit(__doc__)
    if a[0] == "plan": plan([Path(x) for x in a[1:]])
    elif a[0] == "render": render([Path(x) for x in a[1:]], clips_only)
    elif a[0] == "page": page(Path(a[1]), [Path(x) for x in a[2:]], embed, title)
    else: pick(a[1], [Path(x) for x in a[2:]])

if __name__ == "__main__": main()
