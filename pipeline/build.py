#!/usr/bin/env python3
"""Multi-voice audiobook builder, driven by books/<book>/book.json.

  build.py <book-dir> plan     [unit...]   text/ + scripts/ + cast.json + lexicon.json -> cache/<unit>/plan.json
  build.py <book-dir> synth    [unit...]   plan -> cache/<unit>/NNNNN_<hash>.wav  (resumable; model loaded once)
  build.py <book-dir> assemble [unit...]   chunks + pauses -> cache/<unit>.wav (loudnorm'd)
  build.py <book-dir> preflight            paid backend: refuse unless the book has the full treatment (scripts, cast, audition)
  build.py <book-dir> book                 all unit wavs -> <book-dir>/<Title>.m4b (chapters, cover, tags)
  build.py <book-dir> all      [unit...]   plan+synth+assemble each unit (synth in a fresh subprocess), book, push
  build.py <book-dir> cast                 (re)build cast.json from scripts/*.json, keeping manual picks
Chunk cache: $AUDIOBOOK_CACHE/<book-id>/{out,<backend>/out}, default ~/AudiobookCache (a plain folder, not Library/Caches,
which some backup tools skip). Set AUDIOBOOK_POST_BUILD to a command to run after `all` (e.g. a cache backup script).
"""
import hashlib, json, re, subprocess, sys, time, logging, os, resource
from pathlib import Path
import numpy as np

PIPE = Path(__file__).resolve().parent
sys.path.insert(0, str(PIPE))
import backends

NARRATOR_KEYS = {"-", "narrator", ""}   # add your first-person narrator's speaker label here if attribution uses their name
# pauses in seconds, tuned by ear for listening at 2-2.5x speed
P_WITHIN, P_SAME, P_CHANGE, P_PARA, P_BREAK, P_NUM, P_TITLE, P_END = 0.25, 0.30, 0.40, 0.80, 1.4, 0.8, 1.5, 2.0
MAX_CHUNK, HARD_MAX = 320, 420
CHUNK_SIZES = {"kokoro": (320, 420), "elevenlabs": (1400, 1800)}   # v4 takes 5k chars; long chunks = fewer seams in long sentences (book.json "chunk": [soft, hard] overrides)
PAID = {"elevenlabs"}                       # backends that cost money: preflight and the cost estimate apply to every voice routed to them
IPA_LINKS = {"kokoro"}                      # backends that read lexicon.json as inline [word](/ipa/) links (the others set ipa_links = False)
TAGGED = {"elevenlabs", "qwen3tts", "breeze"}         # backends that use the per-line delivery tags ([whispers]: v4 audio tag / Qwen3-TTS instruct / Breeze voice direction)
CREDITS_PER_CHAR = {"elevenlabs": 0.44}     # measured 2026-10-13 at the eleven_v4 list rate (0.12 during the launch discount that ended Oct 12)
# af_nicole is Kokoro's whisper/ASMR voice: never put it in a pool (2026-10-06)
TARGET_RMS_DB, PEAK_MAX = -20.0, 0.95
RSS_LIMIT_MB = 2500

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S", handlers=[logging.StreamHandler(sys.stdout)])
log = logging.getLogger("build")
def jload(p): return json.loads(Path(p).read_text())
def jsave(p, d): Path(p).write_text(json.dumps(d, ensure_ascii=False, indent=1))

class Book:
    def __init__(self, d):
        self.dir = Path(d).resolve(); self.cfg = jload(self.dir / "book.json")
        os.environ["AUDIOBOOK_BOOK_DIR"] = str(self.dir)      # for backends that keep per-book files (breeze_voices.json)
        self.id = self.cfg["id"]; self.text = self.dir / "text"; self.scripts = self.dir / "scripts"
        self.backend_name = os.environ.get("AUDIOBOOK_BACKEND", self.cfg.get("backend", "kokoro"))   # default backend; cast entries may route a voice elsewhere
        self.out = self.cache_dir(self.backend_name); self.out.mkdir(parents=True, exist_ok=True)     # plans + assembled units live under the default backend
        if (self.dir / "units.json").exists():      # written by extract.py (split files expand to many units)
            ex = jload(self.dir / "units.json"); self.units = [u["id"] for u in ex]
            byid = {u["id"]: u for u in self.cfg.get("units", [])}            # keep book.json per-unit keys (narrator, spoken_after_title) under split units
            self.unit_cfg = {u["id"]: {**byid.get(u["id"], {}), **u} for u in ex}
        else:
            self.units = [u["id"] for u in self.cfg["units"]]; self.unit_cfg = {u["id"]: u for u in self.cfg["units"]}
        self.cast_kokoro = jload(self.dir / "cast.json") if (self.dir / "cast.json").exists() else {"narrator": {"voice": "am_michael", "speed": 1.0}, "voices": {}}
        self.cast = self.cast_for(self.backend_name)
        lex = jload(self.dir / "lexicon.json") if (self.dir / "lexicon.json").exists() else {}
        self.lex = [(re.compile(r"(?<![\w\[\]/])" + re.escape(w) + r"(’s|s)?(?![\w\]/])"), ipa) for w, ipa in lex.items() if not w.startswith("_")]

    def cache_dir(self, backend):
        """Chunk wavs live per backend, so a mixed build reuses whatever any backend already rendered for the same text+voice."""
        root = Path(os.environ.get("AUDIOBOOK_CACHE", Path.home() / "AudiobookCache")) / self.id      # not under Library/Caches: some backup tools skip it
        return root / ("out" if backend == "kokoro" else f"{backend}/out")
    def chunk_sizes(self, backend):
        if backend == self.backend_name and self.cfg.get("chunk"): return tuple(self.cfg["chunk"])
        return tuple(self.cfg.get("chunk_sizes", {}).get(backend) or CHUNK_SIZES.get(backend, (320, 420)))
    def cast_for(self, backend):
        """The cast in one backend's voice-id space: cast.json top level is Kokoro, cast.json["backends"][name] the others."""
        if backend == "kokoro": return {"narrator": self.cast_kokoro["narrator"], "voices": self.cast_kokoro.get("voices", {}), "pools": self.cast_kokoro.get("pools", {})}
        alt = self.cast_kokoro.get("backends", {}).get(backend)
        if not alt: raise SystemExit(f"cast.json has no 'backends.{backend}' section (narrator + voices in that backend's voice ids)")
        return {"narrator": alt["narrator"], "voices": alt.get("voices", {}), "pools": alt.get("pools", {"m": [alt["narrator"]["voice"]], "f": [alt["narrator"]["voice"]]})}
    def backends_used(self):
        c = self.cast
        return {self.backend_name} | {v["backend"] for v in [c["narrator"], *c["voices"].values()] if v.get("backend")}

    def apply_lexicon(self, t):
        for rx, ipa in self.lex:
            def rep(m):
                suf = m.group(1) or ""; ph = ipa
                if suf: ph += "ᵻz" if ipa[-1] in "sz" else ("s" if ipa[-1] in "ptkfθ" else "z")
                return f"[{m.group(0)}](/{ph}/)"
            t = rx.sub(rep, t)
        return t

# ----------------------------------------------------------------- text prep
def numword(n):
    ones = "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen".split()
    tens = "- - Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()
    if n < 20: return ones[n]
    if n < 100: return tens[n // 10] + ("" if n % 10 == 0 else "-" + ones[n % 10])
    return str(n)

MONTHS = "- January February March April May June July August September October November December".split()
def ordinal(n): return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"
def year_words(y):
    """2014 -> 'twenty fourteen': LLM-style TTS misreads bare 4-digit years ('21-4', '10,015' heard in a test build)."""
    if 2000 <= y <= 2009: return "two thousand" + ("" if y == 2000 else " " + numword(y - 2000).lower())
    c, r = divmod(y, 100)
    if r == 0: return f"{numword(c).lower()} hundred"                     # 1900
    if r < 10: return f"{numword(c).lower()} oh {numword(r).lower()}"      # 1905 -> "nineteen oh five"
    return f"{numword(c).lower()} {numword(r).lower()}"
def full_year(yy): return yy + (2000 if yy < 40 else 1900)               # 09/22/14 -> 2014, 01/11/76 -> 1976; a fixed pivot (not today's date) keeps chunk ids stable

_D, _M = r"(0?[1-9]|[12]\d|3[01])", r"(0?[1-9]|1[0-2])"
def speech_normalize(t, dmy=False):
    t = t.replace("&", " and ").replace(" ", " ")
    t = re.sub(r"\bSra\b\.?", "Señora", t); t = re.sub(r"\bSr\b\.?", "Señor", t); t = re.sub(r"\bSrta\b\.?", "Señorita", t)
    t = re.sub(r"^[—–\-•·▪]+\s*", "", t)                   # epigraph attributions start with an em dash; bullets
    def date(m):          # 09/22/14, 04/03/2015 diary dates; with book.json "date_order": "dmy" the day comes first (2/5/92 = May 2nd)
        mo, d = (int(m.group(2)), int(m.group(1))) if dmy else (int(m.group(1)), int(m.group(2)))
        return f"{MONTHS[mo]} {ordinal(d)}, {year_words(int(m.group(3)) if len(m.group(3)) == 4 else full_year(int(m.group(3))))}"
    t = re.sub(rf"\b{_D}/{_M}/(\d{{2}}|\d{{4}})\b" if dmy else rf"\b{_M}/{_D}/(\d{{2}}|\d{{4}})\b", date, t)
    t = re.sub(r"(\. ){2,}\.", "…", t)                       # ". . . ." spaced ellipsis -> …
    return re.sub(r"\s+", " ", t).strip()

def title_case(t):
    small = {"of", "the", "and", "a", "an", "in", "on", "at", "to", "for", "de", "del"}
    w = t.lower().split()
    cap = lambda x: re.sub(r"^(\W*)(\w)", lambda m: m.group(1) + m.group(2).upper(), x)     # "(african" -> "(African"
    return " ".join(x if (i and x in small) else cap(x) for i, x in enumerate(w))

def split_sentences(t):
    return [p for p in re.split(r"(?<=[.!?…])\s+(?=[^a-z])", t) if p.strip()]

def split_long(s, hard=HARD_MAX):
    if len(s) <= hard: return [s]
    mid = len(s) / 2
    cands = [m.end() for m in re.finditer(r"[;:,]\s|\s[—–]\s", s) if 40 < m.end() < len(s) - 40] or \
            [m.end() for m in re.finditer(r"\s", s) if 40 < m.end() < len(s) - 40]
    if not cands: return [s]
    cut = min(cands, key=lambda c: abs(c - mid))
    return split_long(s[:cut].strip(), hard) + split_long(s[cut:].strip(), hard)

def chunk_text(t, sizes=(MAX_CHUNK, HARD_MAX)):
    soft, hard = sizes; chunks, cur = [], ""
    for s in split_sentences(t):
        for piece in split_long(s, hard):
            if cur and len(cur) + 1 + len(piece) > soft: chunks.append(cur); cur = piece
            else: cur = (cur + " " + piece).strip()
    if cur: chunks.append(cur)
    return chunks

# ----------------------------------------------------------------- plan
def voice_for(speaker, cast):
    if speaker in NARRATOR_KEYS: return cast["narrator"]
    v = cast["voices"].get(speaker)
    if v is None:
        log.warning(f"no voice for speaker {speaker!r}; using unknown")
        v = cast["voices"].get("unknown", cast["narrator"])
    return v

def resolve(book, speaker, cast):
    """Voice entry for a speaker, with its backend. A "backend" key on a cast entry routes that speaker to another
    backend: its "voice" is then an id in that backend's space, or omitted to reuse the same label from that backend's
    section of cast.json. Example (Kokoro book): "Gloria": {"backend": "elevenlabs"}  ->  backends.elevenlabs.voices.Gloria."""
    v = dict(voice_for(speaker, cast)); b = v.get("backend", book.backend_name)
    if b != book.backend_name and "voice" not in v:
        alt = book.cast_for(b); src = alt["narrator"] if speaker in NARRATOR_KEYS | {"narrator"} else alt["voices"].get(speaker)
        if not src: raise SystemExit(f"cast.json: {speaker!r} is routed to {b} but backends.{b}.voices has no entry for it (and no explicit 'voice')")
        v = {**v, **{k: x for k, x in src.items() if k != "backend"}}
    v["backend"] = b; return v

def merge_bare_punct(spans):
    """A span with no word characters (the '.' after a British closing quote, a stray ':' or dash)
    would become a chunk of its own and Kokoro voices it as a grunt. Glue it to its neighbour."""
    out = []
    for k, t in spans:
        if not re.search(r"\w", t):
            if out: out[-1] = [out[-1][0], (out[-1][1] + t).strip()]
            else: out.append([k, t])          # leading punctuation: keep, next span absorbs it below
            continue
        if out and not re.search(r"\w", out[-1][1]): out[-1] = [k, (out[-1][1] + " " + t).strip()]
        else: out.append([k, t])
    return out

def fold_short_quotes(spans, qn, speakers, book, n=0):
    """spans -> ([kind, text, quote_no], last quote_no). With book.json "fold_short_quotes": N, a quote of N words or fewer
    that sits inside one of the narrator's sentences (a term in quotation marks, not a line of speech) goes back into the
    narration around it, quote marks and all. Otherwise it is rendered as a clip of its own with a pause either side,
    mid-sentence, which every backend voices as a stutter. Quote numbers still count the folded ones, so scripts stay aligned.
    Never folded, however short: a quote a character speaks (scripts/<unit>.json), a quote that opens its paragraph, and a
    quote introduced by punctuation (He said, "No." / one word: "No."). Quick-fire dialogue is left exactly as it is.
    Off by default: turning it on changes the text of the chunks around each folded quote, so they re-render. While it is
    off, the quotes it would fold at N=3 are counted and `plan` says so (short_quote_hint). The setting can also sit on
    one unit in book.json, to fold in that chapter only; quote_audition.py renders both ways so the choice is made by ear."""
    dq = book.cfg.get("dialogue") or {}
    seen = book.__dict__.setdefault("short_quotes", {"quotes": 0, "short": 0, "examples": []})
    out = []; glue = False
    for k, t in spans:
        q = None; folded = False
        if k == "d":
            qn += 1; q = qn; spk = speakers.get(str(qn), "unknown" if speakers else "-"); seen["quotes"] += 1
            words = len(re.findall(r"\w+", t))
            term = spk in NARRATOR_KEYS and bool(out) and out[-1][0] == "n" and bool(re.search(r"[\w(\[—–-]$", out[-1][1].rstrip()))   # mid-sentence: the narration runs straight into it
            if term and words <= (n or 3) and not n:
                seen["short"] += 1
                if len(seen["examples"]) < 3 and t.strip() not in seen["examples"]: seen["examples"].append(t.strip())
            if n and term and words <= n:
                k, q, folded = "n", None, True; t = f"{dq.get('open', '“')}{t.strip()}{dq.get('close', '”')}"
        if k == "n" and out and out[-1][0] == "n" and (folded or glue):
            a, b = out[-1][1].rstrip(), t.lstrip()
            out[-1][1] = a + ("" if a[-1:] in "([—–-" or b[:1] in ",.;:!?)]—–" else " ") + b
        else: out.append([k, t, q])
        glue = folded
    return out, qn

def short_quote_hint(book):
    """After `plan`: say so if the narrator is reading many 1-3 word quotes as separate clips (common in non-fiction that
    puts terms in quotation marks). Nothing is changed; the fix is a setting the reader chooses."""
    s = getattr(book, "short_quotes", None)
    if not s or not s["short"]: return
    eg = ", ".join(f"“{e}”" for e in s["examples"])
    log.warning(f"{s['short']} of {s['quotes']} quotes are 1-3 words inside one of the narrator's sentences (e.g. {eg}). Each is rendered as its own clip with a pause "
                f"before and after, which can sound like a stutter mid-sentence. To hear a few of them both ways, run "
                f'pipeline/quote_audition.py {book.dir}; if folded sounds better, set "fold_short_quotes": 3 in book.json (or on one unit) and plan again.')

def load_script(book, unit):
    """scripts/<unit>.json (who speaks each quote) plus the delivery-tag pass. tag_prompt.md writes the tags to a file of
    their own, scripts/<unit>.tags.json; they are used unless the script already has that key (hand-edited tags win)."""
    p = book.scripts / f"{unit}.json"; sp = jload(p) if p.exists() else {}
    tp = book.scripts / f"{unit}.tags.json"
    if tp.exists():
        t = jload(tp)
        for k in ("tags", "para_tags"):
            if k in t and k not in sp: sp[k] = t[k]
    return sp

def plan_unit(book, unit):
    doc = jload(book.text / f"{unit}.json"); cast = book.cast; ucfg = book.unit_cfg[unit]
    sp_path = book.scripts / f"{unit}.json"
    sp = load_script(book, unit)
    speakers = sp.get("speakers", {}); tags = sp.get("tags", {})          # tags are applied only to chunks whose backend is in TAGGED
    ptags = sp.get("para_tags", {})      # narration delivery tags keyed by paragraph index (diaries, essays): every chunk of that paragraph carries it
    if not sp_path.exists() and book.cfg.get("dialogue") and any(s[0] == "d" for p in doc["paras"] for s in p.get("spans", [])):
        log.warning(f"{unit}: no scripts/{unit}.json; all dialogue -> narrator")
    nar = resolve(book, ucfg.get("narrator", "narrator"), cast)   # book.json unit "narrator": a cast label (e.g. per narrative strand)
    chunks = []
    say = book.cfg.get("say", {})          # book-level spoken substitutions (hashtags, odd numbers, names the model can't read)
    def add(text, voice, pause):
        for k, v in say.items(): text = text.replace(k, v)
        if book.cfg.get("bracket_glosses") == "parens":     # editorial [gloss] / [attribution] -> (…): misaki turns bare brackets into unknown tokens; a/b -> "a or b"
            text = re.sub(r"\[([^\]]+)\](?!\(/)", lambda m: "(" + re.sub(r"(?<=\w)/(?=\w)", " or ", m.group(1)) + ")", text)
        text = speech_normalize(text, book.cfg.get("date_order") == "dmy")
        if not re.search(r"\w", text): return      # nothing pronounceable (a lone '.' or dash) - never send to TTS
        chunks.append({"text": text, "voice": voice["voice"], "speed": voice.get("speed", 1.0), "pause": pause, "speaker": voice.get("_name", ""), "backend": voice["backend"]})
    if unit == book.units[0]:
        fm = book.cfg.get("front_matter", [])
        for i, line in enumerate(fm): add(line, nar, P_TITLE if i == len(fm) - 1 else P_NUM)
    for line in doc.get("spoken_before", []): add(line, nar, P_TITLE)      # e.g. "Part One: The Voyage."
    if doc["number"]:
        n = int(re.sub(r"\D", "", doc["number"]))
        add(f"Chapter {numword(n)}.", nar, P_NUM); add(title_case(doc["title"]) + ".", nar, P_TITLE)
    else:
        add(title_case(doc["title"]) + ("." if not doc["title"].endswith(".") else ""), nar, P_TITLE)
    for line in ucfg.get("spoken_after_title", []): add(line, nar, P_TITLE)
    qn = 0
    fold_n = int(os.environ.get("AUDIOBOOK_FOLD_SHORT_QUOTES", ucfg.get("fold_short_quotes", book.cfg.get("fold_short_quotes", 0))))   # env > unit > book
    for pi, p in enumerate(doc["paras"]):
        ptag = ptags.get(str(pi), "").strip()
        if p["kind"] == "break":
            if chunks: chunks[-1]["pause"] = P_BREAK
            continue
        if p["kind"] == "clip":          # a real recording spliced in (e.g. an archive interview the book quotes)
            src = book.dir / p["file"]; cid = "clip-" + hashlib.sha1(src.read_bytes()).hexdigest()[:12]
            if chunks: chunks[-1]["pause"] = max(chunks[-1]["pause"], P_CHANGE)
            chunks.append({"text": f"[recording: {p.get('label', src.name)}]", "voice": "clip", "speed": 1.0, "pause": P_PARA, "speaker": "clip",
                           "backend": book.backend_name, "clip": p["file"], "fixed_id": cid})
            continue
        if p["kind"] == "subhead":
            if chunks: chunks[-1]["pause"] = max(chunks[-1]["pause"], P_BREAK)
            t = p["text"].rstrip(); add(t + ("" if t[-1] in ".!?:" else "."), dict(nar, _name="narrator"), P_NUM); continue
        spans, qn_end = fold_short_quotes(merge_bare_punct(p["spans"]), qn, speakers, book, fold_n)
        for si, (k, t, q) in enumerate(spans):
            if k == "d":
                qn = q; spk = speakers.get(str(qn), "unknown" if speakers else "-")
                v = resolve(book, spk, cast); v["_name"] = spk
            elif k == "e":          # endnote read after its sentence, in the cast's "Notes" voice (a per-book script adds these spans to text/<unit>.json; docs/ENDNOTES.md has the rules)
                v = resolve(book, "Notes", cast); v["_name"] = "Notes"
            elif p.get("block") and "Block" in cast["voices"]:
                v = resolve(book, "Block", cast); v["_name"] = "Block"       # block quotation read in the "record" voice
            else:
                v = dict(nar); v["_name"] = "narrator"
            pieces = chunk_text(t, book.chunk_sizes(v["backend"]))
            if k == "d" and tags.get(str(qn)) and v["backend"] in TAGGED: pieces[0] = tags[str(qn)].strip() + " " + pieces[0]
            elif ptag and v["backend"] in TAGGED: pieces = [ptag + " " + x for x in pieces]
            for ci, piece in enumerate(pieces):
                if ci < len(pieces) - 1: pause = P_WITHIN
                elif si == len(spans) - 1: pause = P_PARA
                else:
                    nk = spans[si + 1][0]
                    nspk = speakers.get(str(spans[si + 1][2]), "unknown" if speakers else "-") if nk == "d" else "narrator"
                    nv = resolve(book, nspk, cast)["voice"] if nk == "d" else resolve(book, "Notes", cast)["voice"] if nk == "e" else nar["voice"]
                    pause = P_SAME if nv == v["voice"] else P_CHANGE
                add(piece, v, pause)
        qn = qn_end
    if chunks: chunks[-1]["pause"] = P_END
    for i, c in enumerate(chunks):
        said = book.apply_lexicon(c["text"]) if c["backend"] in IPA_LINKS else c["text"]     # hash what the model is given: a lexicon edit then re-renders the chunks that contain the word, and no others
        c["i"] = i; c["id"] = c.pop("fixed_id", None) or hashlib.sha1(f"{said}|{c['voice']}|{c['speed']}".encode()).hexdigest()[:12]   # content-addressed: inserting/removing a chunk never invalidates the others
        if c.get("clip"):                # materialise the recording as this chunk's wav: mono, backend rate, speech loudness, so synth skips it
            dst = chunk_wav(book, unit, c); dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(book.dir / c["clip"]), "-af", "highpass=f=70,loudnorm=I=-19:TP=-2:LRA=9",
                                "-ar", "24000", "-ac", "1", "-c:a", "pcm_s16le", str(dst)], check=True)   # every backend outputs 24 kHz
    (book.out / unit).mkdir(parents=True, exist_ok=True)
    jsave(book.out / unit / "plan.json", {"unit": unit, "title": doc["title"], "number": doc["number"], "chapter_label": doc.get("chapter_label"), "chunks": chunks})
    per = {b: sum(len(c["text"]) for c in chunks if c["backend"] == b) for b in sorted({c["backend"] for c in chunks})}
    log.info(f"{unit}: {len(chunks)} chunks, {sum(len(c['text']) for c in chunks)} chars, max {max(len(c['text']) for c in chunks)}, "
             f"per backend {per}, voices={sorted({c['voice'] for c in chunks})}")
    return chunks

def chunk_wav(book, unit, c): return book.cache_dir(c.get("backend", book.backend_name)) / unit / f"{c['id']}.wav"

def cost_summary(book, units):
    """What a synth of these units would render per backend, and what the paid ones would cost (uncached chunks only)."""
    tot = {}; seen = set()
    for u in units:
        for c in jload(book.out / u / "plan.json")["chunks"]:
            b = c.get("backend", book.backend_name); t = tot.setdefault(b, [0, 0, 0]); p = chunk_wav(book, u, c)
            t[0] += 1; t[1] += len(c["text"])
            if p not in seen and not valid_wav(p): t[2] += len(c["text"]); seen.add(p)     # a repeated line is rendered (and billed) once per unit
    for b, (n, chars, todo) in sorted(tot.items()):
        cost = f", ~{int(todo * CREDITS_PER_CHAR[b]):,} credits to render" if b in CREDITS_PER_CHAR else ""
        log.info(f"plan: {b}: {n} chunks, {chars:,} chars, {todo:,} chars not yet rendered{cost}")
    return tot

# ----------------------------------------------------------------- synth
def trim(a, sr, thresh_db=-50.0, pad=0.03):
    if len(a) == 0: return a
    idx = np.where(np.abs(a) > 10 ** (thresh_db / 20))[0]
    if len(idx) == 0: return a
    return a[max(0, idx[0] - int(pad * sr)):min(len(a), idx[-1] + int(pad * sr))]

def fade_edges(a, sr, ms=8):
    """Short linear fade in/out so chunk joins never click (mp3 decode and hard trims both leave steps)."""
    n = min(int(sr * ms / 1000), len(a) // 2)
    if n > 0:
        a = a.copy(); r = np.linspace(0.0, 1.0, n, dtype=a.dtype); a[:n] *= r; a[-n:] *= r[::-1]
    return a

def normalize(a):
    rms = float(np.sqrt(np.mean(a ** 2))) if len(a) else 0
    if rms <= 0: return a
    a = a * min(max(10 ** (TARGET_RMS_DB / 20) / rms, 0.5), 4.0)
    pk = float(np.abs(a).max())
    if pk > PEAK_MAX: a = a * (PEAK_MAX / pk)
    return a.astype(np.float32)

def check(a, sr, text):
    dur = len(a) / sr; n = len(re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text))
    if dur < 0.15: return f"too short {dur:.2f}s"
    if n > 20 and (dur < n / 40 or dur > n / 5.5): return f"duration {dur:.1f}s off for {n} chars"
    if float(np.abs(a).max()) < 0.01: return "near silent"
    return None

def rss_mb(): return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1e6
def valid_wav(p):
    try:
        import soundfile as sf; return p.exists() and sf.info(p).frames > 0
    except Exception: return False

_fallback_be = None
def render_with_fallback(book, be, c, kw):
    """Render chunk c with backend be; if its moderation blocks the text, retry sentence by sentence and
    hand the refused sentences to Kokoro in the speaker's Kokoro voice. Logged to <book>/blocked.log."""
    global _fallback_be
    from backends.elevenlabs import ContentBlocked
    try:
        return be.tts(c["text"], c["voice"], c["speed"], **kw)
    except ContentBlocked:
        pass
    if _fallback_be is None: _fallback_be = backends.load("kokoro")
    spk = c.get("speaker") or "narrator"
    kv = book.cast_kokoro["voices"].get(spk, book.cast_kokoro["narrator"]) if spk not in NARRATOR_KEYS | {"narrator"} else book.cast_kokoro["narrator"]
    bare = re.sub(r"^\[[^\]]+\]\s*", "", c["text"]); parts = []; fell = []
    for s in split_sentences(bare):
        try: parts.append(be.tts(s, c["voice"], c["speed"]))
        except ContentBlocked:
            parts.append(_fallback_be.tts(book.apply_lexicon(s), kv["voice"], kv.get("speed", 1.0))); fell.append(s)
        parts.append(np.zeros(int(0.15 * be.sr), np.float32))
    with open(book.dir / "blocked.log", "a") as f:
        f.write(f"{c.get('unit','')} #{c['i']} {spk}: {len(fell)} of {len(parts)//2} sentences via Kokoro {kv['voice']}: " + " | ".join(s[:70] for s in fell) + "\n")
    log.warning(f"moderation: #{c['i']} ({spk}) {len(fell)} sentence(s) rendered by Kokoro fallback")
    return np.concatenate(parts)

def synth_unit(book, unit, bes, push_every=100):
    """bes: dict of loaded backends by name, filled lazily (a mixed cast loads two; the dict persists across units)."""
    plan = jload(book.out / unit / "plan.json")
    todo = {}
    for c in plan["chunks"]:        # identical lines ("No," twice) share one wav: render it once. Two workers writing the same
        p = chunk_wav(book, unit, c)    # file used to collide, and a paid backend billed every repeat
        if p not in todo and not valid_wav(p): todo[p] = c
    todo = list(todo.values())[:int(os.environ.get("AUDIOBOOK_MAX_CHUNKS", 10**9))]
    log.info(f"{unit}: {len(todo)} of {len(plan['chunks'])} chunks to synthesize")
    by_i = {c["i"]: c for c in plan["chunks"]}
    for bname in sorted({c.get("backend", book.backend_name) for c in todo}):
        if bname not in bes: bes[bname] = backends.load(bname)
        (book.cache_dir(bname) / unit).mkdir(parents=True, exist_ok=True)
        _synth_group(book, unit, bes[bname], [c for c in todo if c.get("backend", book.backend_name) == bname], by_i, push_every)

def _synth_group(book, unit, be, todo, by_i, push_every):
    import soundfile as sf
    t0, done, audio_s = time.time(), 0, 0.0
    def render(c):
        prev = by_i.get(c["i"] - 1); nxt = by_i.get(c["i"] + 1)
        kw = {}
        if getattr(be, "continuity", False):       # same-voice neighbours improve prosody across chunk boundaries
            if prev and prev["voice"] == c["voice"]: kw["previous_text"] = prev["text"]
            if nxt and nxt["voice"] == c["voice"]: kw["next_text"] = nxt["text"]
        for attempt in (1, 2):
            text = book.apply_lexicon(c["text"]) if getattr(be, "ipa_links", True) else c["text"]
            a = normalize(fade_edges(trim(render_with_fallback(book, be, dict(c, text=text, unit=unit), kw), be.sr, pad=0.05), be.sr))
            prob = check(a, be.sr, re.sub(r"^\[[^\]]+\]\s*", "", c["text"]))
            if not prob: break
            log.warning(f"{unit} #{c['i']} attempt {attempt}: {prob} :: {c['text'][:60]!r}")
        dst = chunk_wav(book, unit, c); tmp = dst.with_suffix(".tmp.wav")
        sf.write(tmp, a, be.sr, subtype="PCM_16"); tmp.rename(dst)
        return len(a) / be.sr
    workers = int(os.environ.get("AUDIOBOOK_WORKERS", getattr(be, "workers", 1)))
    if workers > 1:
        from concurrent.futures import ThreadPoolExecutor
        it = ThreadPoolExecutor(workers).map(render, todo)
    else:
        it = map(render, todo)
    for dur in it:
        done += 1; audio_s += dur
        limit = getattr(be, "rss_limit_mb", RSS_LIMIT_MB)       # a 1.7B model sits at ~2.8 GB before the first chunk; Kokoro's 2.5 GB cap would restart it forever
        if done % 25 == 0 and rss_mb() > limit:
            log.warning(f"{unit}: RSS {rss_mb():.0f} MB > {limit}; exiting 75 so the runner restarts me"); sys.exit(75)
        if done % push_every == 0 or done == len(todo):
            el = time.time() - t0
            log.info(f"{unit} [{be.name}]: {done}/{len(todo)}  {audio_s/60:.1f} min audio in {el/60:.1f} min  ({audio_s/el:.1f}x realtime)  ETA {(len(todo)-done)*el/done/60:.0f} min  RSS {rss_mb():.0f} MB")

# ----------------------------------------------------------------- assemble / book
def assemble_unit(book, unit):
    import soundfile as sf
    plan = jload(book.out / unit / "plan.json"); parts = []; sr = None
    for c in plan["chunks"]:
        a, csr = sf.read(chunk_wav(book, unit, c), dtype="float32")
        if sr and csr != sr: raise RuntimeError(f"{unit} #{c['i']}: {c.get('backend')} chunk is {csr} Hz, unit is {sr} Hz; every backend must output the same rate")
        sr = csr; parts.append(a); parts.append(np.zeros(int(c["pause"] * sr), np.float32))
    full = np.concatenate(parts); raw = book.out / f"{unit}.raw.wav"; final = book.out / f"{unit}.wav"
    sf.write(raw, full, sr, subtype="PCM_16")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(raw), "-af", "loudnorm=I=-18:TP=-1.5:LRA=11", "-ar", str(sr), "-ac", "1", "-c:a", "pcm_s16le", str(final)], check=True)
    raw.unlink(); log.info(f"{unit}: assembled {len(full)/sr/60:.1f} min -> {final.name}")

def duration(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)]).strip())

def build_book(book, units=None, out=None):
    cfg = book.cfg
    units = [u for u in (units or book.units) if (book.out / f"{u}.wav").exists()]
    out = out or book.dir / (re.sub(r"[/:]", "-", cfg["title"]) + ".m4b")     # "No. 91/92" must not become a directory
    lst = book.out / "concat.txt"; lst.write_text("".join(f"file '{(book.out / f'{u}.wav').as_posix()}'\n" for u in units))
    album = cfg.get("album", cfg["title"])
    plans = {u: jload(book.out / u / "plan.json") for u in units}
    used = sorted({c.get("backend", book.backend_name) for p in plans.values() for c in p["chunks"]}, key=lambda b: b != book.backend_name)
    engine = " + ".join({"kokoro": "Kokoro", "elevenlabs": "ElevenLabs v4"}.get(b, b) for b in used)
    meta = [";FFMETADATA1", f"title={album}", f"artist={cfg['author']}", f"album_artist={cfg['author']}", f"album={album}",
            f"composer={cfg.get('narrator_credit', engine + ' (AI)')}",
            f"comment={cfg.get('comment', '').replace('Kokoro TTS', engine) if used != ['kokoro'] else cfg.get('comment', '')}",
            f"date={cfg.get('year', '')}", f"genre={cfg.get('genre', 'Fiction')}", "media_type=2", ""]
    t = 0.0
    for u in units:
        plan = plans[u]; d = duration(book.out / f"{u}.wav")
        title = plan.get("chapter_label") or ((f"{plan['number']}: " if plan["number"] else "") + title_case(plan["title"]))
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(t*1000)}", f"END={int((t+d)*1000)}", f"title={title}", ""]; t += d
    (book.out / "chapters.txt").write_text("\n".join(meta))
    cover = book.out / "cover.jpg"
    if not cover.exists():
        import zipfile
        with zipfile.ZipFile(book.dir / cfg["epub"]) as zf: cover.write_bytes(zf.read(cfg["cover"]))
    sr = int(subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", str(book.out / f"{units[0]}.wav")]).strip())
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(book.out / "chapters.txt"), "-i", str(cover),
                    "-map", "0:a", "-map", "2:v", "-map_metadata", "1", "-c:a", "aac", "-b:a", "64k", "-ac", "1", "-ar", str(sr),
                    "-c:v", "copy", "-disposition:v", "attached_pic", "-movflags", "+faststart", "-f", "ipod", str(out)], check=True)   # -f ipod => m4af brand; rename .m4a to open in QuickTime
    log.info(f"book: {out} ({t/3600:.2f} h, {len(units)} chapters, {out.stat().st_size/1e6:.0f} MB)")
    if used != ["kokoro"]: log.info(f"(built with backends {', '.join(used)})")
    return out

# ----------------------------------------------------------------- cast
def build_cast(book):
    cast = book.cast_kokoro          # always the full cast.json (keeps the per-backend "backends" section intact)
    cast.setdefault("narrator", {"voice": "am_michael", "speed": 1.0}); cast.setdefault("voices", {})
    cast.setdefault("pools", {"m": ["am_santa", "bm_daniel", "am_echo", "bm_lewis", "bm_fable", "am_puck", "am_liam", "am_fenrir", "am_eric"],
                              "f": ["af_bella", "bf_emma", "af_sarah", "bf_alice", "af_sky", "af_jessica", "bf_isabella", "af_kore", "af_nova"]})
    counts, info = {}, {}
    for f in sorted(book.scripts.glob("*.json")):
        d = jload(f)                      # scripts/<unit>.tags.json files sit in the same folder and have no speakers
        for q, s in d.get("speakers", {}).items(): counts[s] = counts.get(s, 0) + 1
        for s, meta in d.get("cast", {}).items(): info.setdefault(s, meta)
    cast["line_counts"] = dict(sorted(counts.items(), key=lambda x: -x[1])); cast["cast_info"] = info
    used = {v["voice"] for v in cast["voices"].values()} | {cast["narrator"]["voice"]}; idx = {"m": 0, "f": 0}
    for s, n in cast["line_counts"].items():
        if s in NARRATOR_KEYS or s in cast["voices"]: continue
        g = info.get(s, {}).get("gender", "?"); g = g if g in ("m", "f") else "m"
        pool = cast["pools"][g]; free = [v for v in pool if v not in used]
        if free: v = free[0]                                # pools are in order of preference: take the best voice nobody has yet
        else: v = pool[idx[g] % len(pool)]; idx[g] += 1     # more speakers than voices: go round the pool again
        used.add(v)
        cast["voices"][s] = {"voice": v, "speed": 1.0, "auto": True}
    cast["voices"].setdefault("unknown", {"voice": cast["narrator"]["voice"], "speed": 1.0})   # speakers with no voice of their own read in the narrator's
    jsave(book.dir / "cast.json", cast)
    log.info("cast: " + ", ".join(f"{s}={cast['voices'][s]['voice']}({n})" for s, n in list(cast["line_counts"].items())[:14] if s in cast["voices"]))

# ----------------------------------------------------------------- notify
def push(msg, title="Audiobook"):
    """Optional phone notification when a build finishes or fails. Configure ONE of (env vars):
      NTFY_URL=https://ntfy.sh/<your-topic>                      plain ntfy push
      HA_URL=http://homeassistant.local:8123  HA_TOKEN=<long-lived token>  HA_NOTIFY=notify.mobile_app_<phone>
    With neither set, the message is only logged."""
    try:
        if os.environ.get("NTFY_URL"):
            r = subprocess.run(["curl", "-s", "-m", "15", "-o", "/dev/null", "-w", "%{http_code}", "-H", f"Title: {title}", "-d", msg, os.environ["NTFY_URL"]],
                               capture_output=True, text=True)
        elif os.environ.get("HA_URL") and os.environ.get("HA_TOKEN") and os.environ.get("HA_NOTIFY"):
            svc = os.environ["HA_NOTIFY"].replace(".", "/", 1)
            r = subprocess.run(["curl", "-s", "-m", "15", "-o", "/dev/null", "-w", "%{http_code}", "-X", "POST", "-H", f"Authorization: Bearer {os.environ['HA_TOKEN']}",
                                "-H", "Content-Type: application/json", f"{os.environ['HA_URL'].rstrip('/')}/api/services/{svc}",
                                "-d", json.dumps({"title": title, "message": msg})], capture_output=True, text=True)
        else:
            log.info(f"push (not configured): {msg}"); return
        log.info(f"push ({r.stdout}): {msg}")
    except Exception as e:
        log.warning(f"push failed: {e}")

# ----------------------------------------------------------------- main
EXEMPT_SPEAKERS = NARRATOR_KEYS | {"Document", "Scripture", "unknown"}
def preflight(book):
    """A paid backend gets 'the full treatment' or nothing: quotes split, a speaker+tag script
    for every unit that has quotes, an explicit per-backend voice for every speaker with 3+ lines (or a reasoned
    narrator_reads entry), and a user-approved narrator audition recorded in cast.json."""
    paid = sorted(b for b in book.backends_used() if b in PAID)
    if not paid: return
    probs, counts = [], {}
    if not book.cfg.get("dialogue"): probs.append("book.json: dialogue is null, so quotes are never split and nothing can be cast or tagged")
    for u in book.units:
        f = book.text / f"{u}.json"
        if not f.exists(): probs.append(f"text/{u}.json missing (run extract.py)"); continue
        nq = sum(1 for p in jload(f)["paras"] for sp in p.get("spans", []) if sp[0] == "d")
        if nq == 0: continue
        sf = book.scripts / f"{u}.json"
        if not sf.exists(): probs.append(f"scripts/{u}.json missing: {nq} quotes unattributed and untagged"); continue
        d = load_script(book, u); sp = d.get("speakers", {})
        missing = [i for i in range(1, nq + 1) if str(i) not in sp]
        if missing: probs.append(f"scripts/{u}.json: {len(missing)} of {nq} quotes have no speaker")
        if "tags" not in d: probs.append(f"scripts/{u}.json has no 'tags' key and there is no scripts/{u}.tags.json: the tag pass was not run")
        for v in sp.values(): counts[v] = counts.get(v, 0) + 1
    aud = {}
    for b in paid:
        alt = book.cast_kokoro.get("backends", {}).get(b) or {}
        if not alt.get("narrator"): probs.append(f"cast.json: no backends.{b}.narrator")
        nar_on_b = b == book.backend_name or book.cast["narrator"].get("backend") == b
        aud = alt.get("audition") or {}
        if nar_on_b and not aud.get("approved"): probs.append(f"cast.json: backends.{b}.audition.approved is missing; audition narrators and record the user's pick")
        reads = alt.get("narrator_reads") or {}
        if b == book.backend_name:      # paid default: every 3+-line speaker needs a voice there (or a reason); a mixed cast routes the rest on purpose
            for spk, n in sorted(counts.items(), key=lambda x: -x[1]):
                if n >= 3 and spk not in EXEMPT_SPEAKERS and spk not in alt.get("voices", {}) and spk not in reads:
                    probs.append(f"cast.json: {spk!r} has {n} lines but no {b} voice; cast one or add a narrator_reads reason")
        else:
            for spk, v in book.cast["voices"].items():
                if v.get("backend") == b and "voice" not in v and spk not in alt.get("voices", {}):
                    probs.append(f"cast.json: {spk!r} is routed to {b} but has no voice there")
    if probs:
        for pr in probs: log.error("preflight: " + pr)
        if os.environ.get("AUDIOBOOK_SKIP_PREFLIGHT") != "1":
            raise SystemExit(f"{'/'.join(paid)} preflight failed with {len(probs)} problem(s): paid voices get the full treatment first (README: Paid backends)")
    big = [s for s, n in counts.items() if n >= 3 and s not in EXEMPT_SPEAKERS]
    routed = sorted(s for s, v in book.cast["voices"].items() if v.get("backend"))
    log.info(f"preflight ok: {len(counts)} speakers, {len(big)} with 3+ lines, paid backend(s) {paid}" + (f", routed voices {routed}" if routed else "")
             + (f", narrator {aud.get('narrator')} approved {aud.get('approved')}" if aud else ""))

if __name__ == "__main__":
    if len(sys.argv) < 3: print(__doc__); sys.exit(1)
    book = Book(sys.argv[1]); cmd, args = sys.argv[2], sys.argv[3:]; units = args or book.units
    if cmd in ("plan", "synth", "all", "preflight"): preflight(book)
    if cmd == "preflight": sys.exit(0)
    if cmd == "plan":
        for u in units: plan_unit(book, u)
        cost_summary(book, units); short_quote_hint(book)
    elif cmd == "synth":
        bes = {}
        for u in units: synth_unit(book, u, bes)
    elif cmd == "assemble":
        for u in units: assemble_unit(book, u)
    elif cmd == "book": build_book(book, args or None)
    elif cmd == "cast": build_cast(book)
    elif cmd == "all":
        t0 = time.time()
        try:
            for u in units: plan_unit(book, u)
            cost_summary(book, units); short_quote_hint(book)
            for u in units:
                for attempt in range(6):
                    r = subprocess.run([sys.executable, __file__, str(book.dir), "synth", u])
                    if r.returncode == 0: break
                    if r.returncode != 75: raise RuntimeError(f"synth {u} exited {r.returncode}")
                else: raise RuntimeError(f"synth {u} kept exceeding memory")
                assemble_unit(book, u)
            out = build_book(book)
            push(f"{book.cfg['title']} audiobook done: {len(units)} units in {(time.time()-t0)/3600:.1f} h -> {out}")
            post = os.environ.get("AUDIOBOOK_POST_BUILD")      # optional hook, e.g. back up the chunk cache
            if post: r = subprocess.run(post, shell=True); log.info(f"post-build hook rc={r.returncode}")
        except Exception as e:
            log.exception("build failed"); push(f"{book.cfg['title']} audiobook build FAILED: {e}"); raise
    else: print(__doc__)
