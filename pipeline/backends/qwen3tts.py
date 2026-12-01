"""Qwen3-TTS (CustomVoice) via mlx-audio on Apple Silicon. Local, free, slow (~0.3-1x realtime on an M3 Pro) and
expressive: every line's delivery tag from scripts/<unit>.json ("[scolding]", "[drunk, flirty]") becomes the model's
`instruct`, so the same tag scripts drive it as drive ElevenLabs v4 (build.py prefixes the tag because this backend is
in TAGGED; we strip it off the text here). Voice spec in cast.json: "<Speaker>" or "<Speaker>|<standing style>", e.g.
"Ryan|calm, dry, unhurried narration" - the standing style is joined with the per-line tag. Preset speakers come from
the model (Ryan, Aiden, Vivian, Serena, Dylan, Eric, ...); logged at load. Speed is ignored (no such control).
QWEN3_TTS_MODEL overrides the checkpoint (default 8-bit for speed; -bf16 for the best quality)."""
import os, re, time, logging, warnings
import numpy as np
log = logging.getLogger("build")
MODEL_ID = os.environ.get("QWEN3_TTS_MODEL", "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit")
TAG = re.compile(r"^\[([^\]]+)\]\s*")

class Backend:
    sr = 24000
    name = "qwen3tts"
    ipa_links = False          # misaki [word](/ipa/) overrides are Kokoro-only
    rss_limit_mb = 7000        # model alone is ~2.8 GB RSS; leak guard trips above this (18 GB Mac)
    def __init__(self):
        warnings.filterwarnings("ignore")
        from mlx_audio.tts.utils import load_model
        t0 = time.time(); self.model = load_model(MODEL_ID)
        log.info(f"qwen3tts loaded {MODEL_ID} in {time.time()-t0:.1f}s; speakers {self.model.get_supported_speakers()}")
    def tts(self, text, voice, speed=1.0, **_):
        import mlx.core as mx
        speaker, _, style = voice.partition("|")
        m = TAG.match(text); tag = m.group(1).strip() if m else ""; text = TAG.sub("", text, count=1)
        instruct = ", ".join(x for x in (style.strip(), tag) if x) or None
        outs = [np.array(r.audio, dtype=np.float32).reshape(-1)
                for r in self.model.generate_custom_voice(text=text, speaker=speaker.strip(), language="English", instruct=instruct) if r.audio is not None]
        mx.clear_cache()
        return squeeze_pauses(np.concatenate(outs), self.sr) if outs else np.zeros(0, np.float32)

def squeeze_pauses(a, sr, thresh_db=-45.0, max_s=0.32, min_run_s=0.45):
    """Qwen leaves long dead air between sentences inside one chunk (user: 'disjointed', 2026-10-15). Any internal run
    of near-silence longer than min_run_s is shortened to max_s; build.py's own pause table then rules the spacing."""
    if len(a) < sr: return a
    quiet = np.abs(a) < 10 ** (thresh_db / 20); out = []; i = 0; n = len(a); keep = int(max_s * sr); min_run = int(min_run_s * sr)
    while i < n:
        if quiet[i]:
            j = i
            while j < n and quiet[j]: j += 1
            if j - i > min_run and i > 0 and j < n: out.append(a[i:i + keep])    # internal long gap: keep its head only
            else: out.append(a[i:j])
            i = j
        else:
            j = i
            while j < n and not quiet[j]: j += 1
            out.append(a[i:j]); i = j
    return np.concatenate(out)
