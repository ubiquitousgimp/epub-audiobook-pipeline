"""Kokoro-82M via mlx-audio (Apple Silicon). Voices: Kokoro ids ('am_michael') or weighted blends
('am_onyx:0.7,bm_george:0.3'). Inline phoneme overrides as [Word](/ipa/) are passed through to misaki."""
import time, logging, warnings
import numpy as np
log = logging.getLogger("build")
MODEL_ID = "mlx-community/Kokoro-82M-bf16"

class Backend:
    sr = 24000
    name = "kokoro"
    def __init__(self):
        warnings.filterwarnings("ignore")
        from mlx_audio.tts.utils import load_model
        t0 = time.time(); self.model = load_model(MODEL_ID); self.pipes = {}
        log.info(f"kokoro loaded in {time.time()-t0:.1f}s")
    def _pipe(self, lang):
        if lang not in self.pipes: self.pipes[lang] = self.model._get_pipeline(lang)
        return self.pipes[lang]
    def _resolve(self, voice):
        lang = "b" if voice.split(":")[0].startswith("b") else "a"
        p = self._pipe(lang)
        if voice not in p.voices:
            if "," in voice or ":" in voice:
                parts = [(s.split(":")[0], float(s.split(":")[1]) if ":" in s else 1.0) for s in voice.split(",")]
                tot = sum(w for _, w in parts)
                p.voices[voice] = sum((w / tot) * p.load_single_voice(n) for n, w in parts)
            else:
                p.load_voice(voice)
        return p, voice
    def tts(self, text, voice, speed=1.0, **_):
        import mlx.core as mx
        p, key = self._resolve(voice)
        outs = [np.array(r.audio, dtype=np.float32).reshape(-1) for r in p(text, voice=key, speed=speed) if r.audio is not None]
        mx.clear_cache()   # without this RSS grows ~14 MB per chunk and reached 13 GB (2026-10-05)
        return np.concatenate(outs) if outs else np.zeros(0, np.float32)
