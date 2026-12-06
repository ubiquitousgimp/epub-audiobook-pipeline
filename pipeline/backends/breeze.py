"""Breeze TTS 2 (BreezeBlue, 3B). Two ways to render, one chunk cache:
  - on an Apple Silicon Mac, through mlx-audio (mlx-community/Breeze-TTS-2-mlx, the full weights): about 0.5x realtime on an M3 Pro,
    11 GB peak (docs/BREEZE-MAC.md). `build.py <book> synth` just works. BREEZE_MLX_MODEL picks another build (e.g. ...-mlx-8bit).
  - on a rented GPU as a batch job (docs/COLAB.md): colab/export_jobs.py -> notebook -> colab/import_chunks.py. About 1x
    realtime on a Colab L4. Used automatically when mlx-audio is not there; BREEZE_LOCAL=0 forces it.
Chunk ids do not depend on where a chunk was rendered, so the two can be mixed within one book.
Voice spec in cast.json: a name from <book>/breeze_voices.json, which maps it to one reference clip and its exact transcript.
Every chunk is cloned from that clip: a voice made from a description alone comes out different on every chunk
(breeze_design.py makes the clips). A line's delivery tag ("[stern]") is passed as an instruction in Breeze's "voice direction"
mode (same clip, cfg 4): tested by ear on three lines 2026-12-05. Speed is ignored. Model weights and the audio they produce are non-commercial only (BreezeBlue license)."""
import json, logging, os, re, warnings
from pathlib import Path
import numpy as np
log = logging.getLogger("build")
MODEL_ID = os.environ.get("BREEZE_MLX_MODEL", "mlx-community/Breeze-TTS-2-mlx")
SEED = int(os.environ.get("BREEZE_SEED", "42"))      # a re-roll of flagged chunks (verify.py --reroll) needs another seed, or they come out the same
OFFLINE = ("breeze chunks cannot be rendered on this machine (no mlx-audio Breeze model, or BREEZE_LOCAL=0): run "
           "pipeline/colab/export_jobs.py, render breeze_job.zip (docs/COLAB.md), then pipeline/colab/import_chunks.py and build.py assemble")

TAG = re.compile(r"^\[([a-z][a-z ,;'\-]*)\]\s+(?=\S)")      # a delivery tag: lowercase words, then a space and the line itself
NOT_TAG = set("the a an and of to he she it they we you i his her their its my our your is was are were as at on for but or not that this sic who which them him me us had has have".split())
BRACKETS = re.compile(r"\[([^\]]*)\]")                    # an editor's bracket in the text ("[W]hen", "[his]"): speak the words, drop the brackets
GERUND = {"shouts": "shouting", "whispers": "whispering", "laughs": "laughing", "yells": "yelling", "screams": "screaming", "mutters": "muttering", "sighs": "sighing",
          "cries": "crying", "sobs": "sobbing", "sings": "singing", "chants": "chanting", "hisses": "hissing", "groans": "groaning", "growls": "growling", "gasps": "gasping"}
def direction(tag):
    """'[shouts, angry]' -> 'Say this shouting, in an angry tone.' (the instruction for Breeze's voice-direction mode)."""
    ws = [w.strip().lower() for w in re.split(r"[,;]", tag) if w.strip()]; g = [GERUND[w] for w in ws if w in GERUND]; adj = [w for w in ws if w not in GERUND]
    parts = ([" and ".join(g)] if g else []) + ([f"in {'an' if adj[0][:1] in 'aeiou' else 'a'} {' and '.join(adj)} tone"] if adj else [])
    return "Say this " + ", ".join(parts) + "." if parts else None
def split_tag(text):
    """(text to speak, instruction or None). build.py prefixes a delivery tag because this backend is in TAGGED. A bracket the
    book itself opens a line with ("[W]hen", "[his] friend") is not a tag: its words are spoken and only the brackets go."""
    m = TAG.match(text)
    if m and (len(m.group(1)) < 3 or any(w in NOT_TAG for w in re.split(r"[ ,;]+", m.group(1)))): m = None      # "[his] friend": the book's own bracket, not a tag
    ins = direction(m.group(1)) if m else None
    return BRACKETS.sub(r"\1", TAG.sub("", text, count=1) if ins else text), ins

class Backend:
    sr = 24000
    name = "breeze"
    ipa_links = False          # misaki [word](/ipa/) overrides are Kokoro-only
    rss_limit_mb = 9000        # the weights live in MLX memory, not RSS (about 2.3 GB RSS at an 11 GB MLX peak)
    def __init__(self):
        self.model = None; self.voices = None; self.calls = {}
        if os.environ.get("BREEZE_LOCAL", "1") == "0": return
        try:
            warnings.filterwarnings("ignore")
            cached = Path.home() / ".cache/huggingface/hub" / ("models--" + MODEL_ID.replace("/", "--")) / "snapshots"
            if cached.is_dir() and any(cached.iterdir()): os.environ.setdefault("HF_HUB_OFFLINE", "1")   # weights are on disk: load them without contacting Hugging Face
            from mlx_audio.tts.utils import load_model
            import time; t0 = time.time(); self.model = load_model(MODEL_ID); log.info(f"breeze loaded {MODEL_ID} in {time.time()-t0:.1f}s")
        except Exception as e:
            log.warning(f"breeze: no local model ({type(e).__name__}: {str(e)[:120]}); chunks must come from a GPU job")
    def _voice(self, name):
        if self.voices is None:
            p = Path(os.environ.get("AUDIOBOOK_BOOK_DIR", ".")) / "breeze_voices.json"
            if not p.exists(): raise SystemExit(f"{p} is missing: it maps each breeze voice name to a reference clip and its transcript")
            self.voices = json.loads(p.read_text()); self.dir = p.parent
        v = self.voices.get(name)
        if not v or not v.get("ref_audio"): raise SystemExit(f"breeze_voices.json has no reference clip for voice {name!r}")
        ref = self.dir / v["ref_audio"]
        if not ref.is_file(): raise SystemExit(f"reference clip not found: {ref}")
        return str(ref), v["ref_text"].strip()
    def tts(self, text, voice, speed=1.0, **_):
        if self.model is None: raise SystemExit(OFFLINE)
        import mlx.core as mx
        ref, ref_text = self._voice(voice)
        n = self.calls[(text, voice)] = self.calls.get((text, voice), 0) + 1      # a retry of the same chunk gets a new seed, or it would come out identical
        text, ins = split_tag(text)
        kw = dict(instruct=ins, cfg_scale=4.0) if ins else dict(cfg_scale=1.0)      # a tagged line: same reference clip, plus the delivery as an instruction
        outs = [np.array(r.audio, dtype=np.float32).reshape(-1)
                for r in self.model.generate(text=text, ref_audio=ref, ref_text=ref_text, seed=SEED - 1 + n, max_tokens=1500,
                                             repetition_penalty=1.1, split_pattern=None, **kw) if r.audio is not None]
        mx.clear_cache()
        return np.concatenate(outs) if outs else np.zeros(0, np.float32)
