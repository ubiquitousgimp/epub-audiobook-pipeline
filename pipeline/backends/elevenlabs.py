"""ElevenLabs backend (pay-as-you-go API). Voices are ElevenLabs voice_ids. The API key is read from the
ELEVENLABS_API_KEY environment variable (inject it from your secret manager; never commit it). Audio arrives as MP3
and is decoded to 24 kHz float32 with ffmpeg so the rest of the pipeline is unchanged.
Cost: 'character-cost' header per request is summed and logged. Audio tags like [sighs] pass through."""
import http.client, json, logging, os, ssl, subprocess, time, urllib.request, urllib.error
import numpy as np
import certifi
SSL = ssl.create_default_context(cafile=certifi.where())   # python.org Python has no system CA bundle
log = logging.getLogger("build")

class ContentBlocked(RuntimeError):
    """ElevenLabs moderation refused the text (status content_against_policy)."""
MODEL = os.environ.get("ELEVENLABS_MODEL", "eleven_v4")

def _key():
    k = os.environ.get("ELEVENLABS_API_KEY", "").strip()
    if not k: raise RuntimeError("set ELEVENLABS_API_KEY in the environment to use the ElevenLabs backend")
    return k

class Backend:
    sr = 24000
    name = "elevenlabs"
    ipa_links = False          # misaki [word](/ipa/) overrides are Kokoro-only
    continuity = True          # accepts previous_text / next_text
    workers = 4                # concurrent requests (Creator tier allows 5)
    def __init__(self):
        self.key = _key(); self.chars = 0; self.calls = 0; self.prev_text = None
        log.info(f"elevenlabs backend, model {MODEL}")
    def tts(self, text, voice, speed=1.0, previous_text=None, next_text=None):
        body = {"text": text, "model_id": MODEL}
        if previous_text: body["previous_text"] = previous_text[-600:]
        if next_text: body["next_text"] = next_text[:600]
        req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=mp3_44100_128",
                                     data=json.dumps(body).encode(), method="POST",
                                     headers={"xi-api-key": self.key, "Content-Type": "application/json", "Accept": "audio/mpeg"})
        for attempt in range(8):
            try:
                with urllib.request.urlopen(req, timeout=120, context=SSL) as resp:
                    mp3 = resp.read(); cost = resp.headers.get("character-cost")
                break
            except urllib.error.HTTPError as e:
                msg = e.read()[:300]
                if e.code in (429, 500, 502, 503) and attempt < 7: time.sleep((8 if e.code == 429 else 3) * (attempt + 1)); continue   # 429 = concurrency cap (5): back off hard
                if b"content_against_policy" in msg: raise ContentBlocked(text[:120])
                raise RuntimeError(f"elevenlabs {e.code}: {msg!r}")
            except (OSError, http.client.HTTPException) as e:      # timeout or dropped connection: wait and ask again
                if attempt == 7: raise RuntimeError(f"elevenlabs network error after 8 tries: {e}")
                time.sleep(3 * (attempt + 1))
        self.calls += 1; self.chars += int(cost) if cost and cost.isdigit() else len(text)
        if self.calls % 50 == 0: log.info(f"elevenlabs: {self.calls} calls, {self.chars} characters billed so far")
        pcm = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-f", "f32le", "-ac", "1", "-ar", str(self.sr), "pipe:1"],
                             input=mp3, capture_output=True, check=True).stdout
        return np.frombuffer(pcm, dtype=np.float32).copy()
