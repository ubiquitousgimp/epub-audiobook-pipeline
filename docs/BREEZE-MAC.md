# Breeze TTS 2 on a Mac

Breeze TTS 2 is a 3B open-weight model that can make a voice from a written description, clone it, and take a delivery
instruction per line. It runs on an Apple Silicon Mac through [mlx-audio](https://github.com/Blaizzy/mlx-audio), so a
whole book with a full cast can be rendered at home, with nothing sent anywhere. It is slow: plan for days, not hours.

The same backend also renders on a rented GPU ([COLAB.md](COLAB.md)). Chunk ids do not depend on where a chunk was
rendered, so one book can mix the two.

Status: December 2026, one machine (M3 Pro, 18 GB). One 15-minute chapter was rendered, checked and listened to; a
long novel with about 100 voices is rendering as this is written. Treat the numbers as one measurement.

## What to expect

| | Measured on an M3 Pro, 18 GB |
|---|---|
| Model | `mlx-community/Breeze-TTS-2-mlx`, the full weights, a 7.1 GB download |
| Speed | about 0.5× realtime: 15.1 minutes of audio took 28.9 minutes |
| Memory | about 11 GB at the peak, flat over a chapter. Close other heavy apps on an 18 GB machine |
| A 10-hour book | about 20 hours of rendering |
| Network | none after the download. The backend sets `HF_HUB_OFFLINE` once the weights are on disk |

Only one copy of the model fits in 18 GB, so render one thing at a time.

## Set up

```bash
pip install -r requirements.txt        # mlx-audio 0.5.8 or newer
# cast.json needs a breeze section; every voice name must be a key in <book-dir>/breeze_voices.json
#   "backends": {"breeze": {"narrator": {"voice": "narrator"}, "voices": {"Anna": {"voice": "anna"}}}}
```

The first run downloads the weights from Hugging Face. `BREEZE_MLX_MODEL` picks another build.

## Voices: design once, then clone

A voice made from a description comes out different on every chunk, so a description alone cannot narrate a book
([COLAB.md](COLAB.md#voices-design-once-then-clone) has the details). Design each voice once, keep one clip, and clone
every chunk from it.

1. Describe each voice in `<book-dir>/breeze_voices.json`, with about ten seconds of **your own words** as the sample:

   ```json
   {"narrator": {"design": "A middle-aged man with a warm, clear voice. Thoughtful audiobook narration at an unhurried pace.",
                 "sample": "About ten seconds of plain prose, written by you, in the register of the book."}}
   ```

2. Make the takes. Each seed gives a different voice:

   ```bash
   python pipeline/breeze_design.py <book-dir>                       # every entry without a clip, seeds 42, 7 and 1234
   python pipeline/breeze_design.py <book-dir> narrator --seeds 3,5  # more takes of one voice
   ```

   They land in `<book-dir>/audition/breeze/` as `.wav` and `.m4a`. A take is about ten seconds and takes under a minute.

3. Keep the take you like: copy its `.wav` to `<book-dir>/voices/` and point the entry at it. `ref_text` must be exactly
   the words spoken in the clip:

   ```json
   {"narrator": {"ref_audio": "voices/narrator-s7.wav", "ref_text": "About ten seconds of plain prose, written by you, in the register of the book."}}
   ```

4. Clone a few consecutive chunks from it before trusting it with a book (`AUDIOBOOK_MAX_CHUNKS=20 build.py <book-dir>
   synth <unit>`, then `assemble`). Some takes sound right for ten seconds and fall apart when cloned.

Things that helped when casting a large book:

- **Describe what the book describes.** Age, where the character is from, how they talk. A description taken from the
  book's own picture of a character gave more distinct voices than a generic one.
- **Give bit parts a small pool.** A dozen plain voices (two or three boys, girls, men, women, an old man, an old woman)
  shared by everyone with a line or two. Keep individual voices for characters the book describes.
- **Check each clip by cloning one sentence from it and transcribing the result.** A clip that fails goes back for
  another seed, or the character takes a pooled voice.
- **Whole sections read by someone else** (a foreword, a translator's note) need their own voice in `book.json`
  (`"narrator": "<cast label>"` on the unit), or they fall back to the narrator.

Only clone voices you have the right to use: a designed voice like the above, or your own. Do not clone a real person, a
narrator or a voice from another service without their consent. Breeze's license forbids it, and so may the law.

## Delivery tags

If a unit's script has delivery tags (`scripts/<unit>.json`, `"tags": {"12": "[whispers]"}`, the same ones the
ElevenLabs and Qwen3-TTS backends use), a tagged line is rendered in Breeze's "voice direction" mode: the same reference
clip, plus the tag as an instruction. `[shouts, angry]` becomes "Say this shouting, in an angry tone." Untagged lines are
plain clones.

By ear, on a handful of lines, the tagged versions were better acted and the voice stayed the same. It has not been
measured beyond that.

## Render a book

A single unit works like any other backend:

```bash
AUDIOBOOK_BACKEND=breeze python pipeline/build.py <book-dir> plan
AUDIOBOOK_BACKEND=breeze python pipeline/build.py <book-dir> synth ch01
AUDIOBOOK_BACKEND=breeze python pipeline/build.py <book-dir> assemble ch01
```

For a whole book, `breeze_run.py` does the long haul unattended:

```bash
export WHISPER_URL=http://127.0.0.1:8765/audio/transcriptions   # any OpenAI-compatible endpoint, e.g. whisper.cpp server
nohup python pipeline/breeze_run.py <book-dir> --always &        # or --window 21-7 to render only at night
```

For each unit it renders, assembles, checks every chunk with `verify.py`, re-renders what the check flags once with
another seed, and checks again. Then it builds `"<Title> (Breeze).m4b"`, never the default file name, so it cannot
overwrite another build of the same book.

- **Pause:** `touch <book-dir>/breeze-run.pause`. The render process exits within about 20 seconds and frees its memory.
  Delete the file to resume. Finished chunks are kept either way.
- **Progress:** `<book-dir>/build-breeze.log`, and `breeze-run.json` with minutes and flagged chunks per unit.
- **Order:** `--first ch08` renders that unit first, so there is a chapter to listen to early.
- **Notifications:** with `NTFY_URL` or the Home Assistant variables set (see the README), it sends one when the first
  unit is ready and one at the end.
- After a restart of the Mac, start it again. It skips what is done.

## Known limits

- English and Chinese only.
- The Whisper check catches wrong or missing words. It does not catch a stray noise between words: in the test chapter
  one passage had a short mouth noise that no measurement picked out. Re-render that chunk with another seed
  (`BREEZE_SEED=7`) when you hear one.
- Whisper flags names and words from other languages that were in fact spoken correctly. Listen before re-rendering.
- Text in parentheses can be read as a vocal event: Breeze treats `(sigh)` and `(laugh)` as sounds.
- Speed in `cast.json` is ignored.

## License

Breeze TTS 2's weights, and the audio made with them, are covered by the BreezeBlue Research and Non-Commercial
License: private listening copies are fine, anything commercial is not. Read it at
<https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE>.
