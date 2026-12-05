"""Breeze TTS 2 (BreezeBlue, 3B). An offline backend: the model needs a CUDA GPU, so chunks are rendered in a batch on a
rented or free GPU (docs/COLAB.md) and copied into the chunk cache; build.py then assembles them like any other backend.
  build.py <book> plan                      (AUDIOBOOK_BACKEND=breeze, or "backend": "breeze" in book.json / a cast entry)
  colab/export_jobs.py <book>               -> <book>/breeze_job.zip: every chunk that is not in the cache yet
  ...render on the GPU (colab/breeze_colab.ipynb)...
  colab/import_chunks.py <book> breeze_out.zip
  build.py <book> assemble && build.py <book> book
Voice spec in cast.json: a name from <book>/breeze_voices.json, which maps it to one reference clip and its exact transcript.
Every chunk is cloned from that clip: a voice made from a description alone comes out different on every chunk.
Delivery tags are not used yet (Breeze's "voice direction" takes them; untested here), and speed is ignored.
Model weights and the audio they produce are non-commercial only (BreezeBlue Research and Non-Commercial License)."""

class Backend:
    sr = 24000
    name = "breeze"
    ipa_links = False          # misaki [word](/ipa/) overrides are Kokoro-only
    def tts(self, text, voice, speed=1.0, **_):
        raise SystemExit("breeze chunks are rendered on a GPU, not on this machine: run pipeline/colab/export_jobs.py, render "
                         "breeze_job.zip (docs/COLAB.md), then pipeline/colab/import_chunks.py and build.py assemble")
