# Breeze TTS 2 on a Mac

Breeze TTS 2 is a 3B open-weight model that can make a voice from a written description, clone it, and take a delivery
instruction per line. It runs on an Apple Silicon Mac through [mlx-audio](https://github.com/Blaizzy/mlx-audio), so a
whole book with a full cast can be rendered at home, with nothing sent anywhere. It is slow: plan for days, not hours.

The same backend also renders on a rented GPU ([COLAB.md](COLAB.md)). Chunk ids do not depend on where a chunk was
rendered, so one book can mix the two.

Status: December 2026, one machine (M3 Pro, 18 GB), two books.

- **A seven-hour non-fiction book, finished.** 2,759 passages in 36 voices: a narrator and 35 people the book quotes.
  The narrator was rendered on Colab; the 35 voices were designed, checked and rendered on the Mac. The book was then
  checked with Whisper, the doubtful passages were listened to, and it was aligned as a Storyteller read-along.
- **A long novel, in progress.** 26 units, about 22,000 passages, about 100 voices. The first six units (about 3,000
  passages, twelve hours of rendering) are done as this is written.

Treat the numbers as one machine's measurements.

## What to expect

| | Measured on an M3 Pro, 18 GB |
|---|---|
| Model | `mlx-community/Breeze-TTS-2-mlx`, the full weights, a 7.1 GB download |
| Speed | about 0.5× realtime, and it stayed there chapter after chapter: a 98-minute chapter took about three hours |
| Memory | about 11 GB at the peak, flat over a chapter. Close other heavy apps on an 18 GB machine |
| A 10-hour book | about 20 hours of rendering, plus the time it is paused |
| Network | none after the download. The backend sets `HF_HUB_OFFLINE` once the weights are on disk |
| Reading pace | slower than Kokoro: the same book is 5.7 hours in Kokoro and 7.0 hours in Breeze |

Only one copy of the model fits in 18 GB, so render one thing at a time. That includes a single passage you want to
redo while a book is rendering: pause the book first.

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

### A casting page: several candidates per role

Choosing between takes from a folder of files gets confusing past a handful of voices. `casting.py` does steps 1 to 4 in
one go for the voices that matter (the narrator, the main characters) and gives you a single page to listen on.

1. Write `<book-dir>/audition/spec.json` ([examples/audition-spec.json](../examples/audition-spec.json)). Each role
   gets a line on who the voice is speaking for (the character as the book gives them, shown under the role's name on
   the page), a sample in your own words, two or three different descriptions, and a passage of the book to be tried on:
   narration, or one speaker's quoted lines once the book has been attributed.
2. Plan, render and build the page:

   ```bash
   python pipeline/casting.py plan   books/my-book            # counts the candidates; free
   python pipeline/casting.py render books/my-book            # on the Mac; can be stopped and started
   python pipeline/casting.py page   books/casting.html books/my-book
   ```

   For every description and seed, `render` makes the ten-second clip and then reads three consecutive chunks of the
   book cloned from it. The clip tells you whether you like the voice. The passage tells you whether it survives
   cloning, which is what the book will be made of. Budget about two minutes per candidate: 78 candidates
   across three books took about two and a half hours.
3. Open the page in a browser. Each role lists its descriptions, each with its takes, and each take has a Clip and a
   Passage player. Tick one take per role; the picks collect as text at the bottom (and are remembered if you close the
   page). `--embed all` writes the audio into the HTML so the one file can be sent to a phone.
4. Save the picks box to a file and apply it:

   ```bash
   python pipeline/casting.py pick picks.txt books/my-book
   ```

   That copies each chosen clip to `<book-dir>/voices/` and writes the voice to `breeze_voices.json` under the role's
   name with `ref_audio` and `ref_text` set, as in step 3 above. Point `cast.json` at those names.

A role can also borrow a take that already exists, such as another book's narrator by the same author: add a
`"borrow"` entry to the role (the header of `casting.py` shows the form) and copy the clip in, and it joins the page
with its own passage. Designing it again from the same description would give a different voice.

Several books can share one page: name all their folders in each command. The page links audio by relative path, so
write it into the folder that holds the book folders. It holds no book text, but the embedded version holds audio of
the book, so treat it like the book.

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
  Delete the file to resume. Finished chunks are kept either way. On a Mac that is also used for work this gets used
  several times a day, and it has not lost a passage yet.
- **Progress:** `<book-dir>/build-breeze.log`, and `breeze-run.json` with minutes and flagged chunks per unit.
- **Order:** `--first ch08` renders that unit first, so there is a chapter to listen to early.
- **Quiet days:** `--checks-window 23-7` renders every unit first and holds the Whisper checks, re-renders and the book
  build for those hours, because the checks run the fans hard. `touch <book-dir>/breeze-run.checknow` starts them at once.
  The total work is the same.
- **Notifications:** with `NTFY_URL` or the Home Assistant variables set (see the README), it sends one when the first
  unit is ready and one at the end.
- After a restart of the Mac, start it again. It skips what is done.

## What the check finds

`breeze_run.py` checks every passage with Whisper, re-renders the flagged ones once with another seed, and records what
is still flagged in `breeze-run.json`. On the two books so far:

| | Non-fiction, whole book | Novel, first six units |
|---|---|---|
| Passages | 2,759 | 2,955 |
| Flagged on the first pass | 75 (2.7%) | 242 (8.2%) |
| Still flagged after one re-render | 50 | 177 |
| Of those, four words or fewer | 43 | 154 |

Most of what stays flagged is not a fault. A third of the novel's passages are lines of four words or fewer, and
Whisper has little to go on with a line that short. It also spells a name, or a word from another language, differently
from the book, which counts as a mismatch.

So do not re-render everything on the list. Listen to the flagged passages longer than four words. In the finished
book there were seven: six were names from other languages, read correctly, and one was cut short (seven words in about
a second). That one was re-rendered with a third seed and passed. Listening to all seven took a few minutes.

To redo one passage, find its id in `plan.json` in the unit's cache folder
(`~/AudiobookCache/<book-id>/breeze/out/<unit>/`), move that `.wav` out of the folder, and render the unit again. Only
the missing passage is rendered:

```bash
touch <other-book-dir>/breeze-run.pause       # if another book is rendering: one model at a time
AUDIOBOOK_BACKEND=breeze BREEZE_SEED=11 python pipeline/build.py <book-dir> synth ch08
AUDIOBOOK_BACKEND=breeze python pipeline/build.py <book-dir> assemble ch08
AUDIOBOOK_BACKEND=breeze python pipeline/verify.py <book-dir> ch08
python pipeline/breeze_run.py <book-dir> --always    # skips the finished units and rebuilds "<Title> (Breeze).m4b"
```

Do not use `build.py <book-dir> book` for the last step: it writes the default file name, which another build of the
same book may own.

## Mixing Colab and the Mac in one book

The finished book's narrator (2,227 passages) came from a Colab GPU and the other 532 passages from the Mac. A chunk's
id depends on its text and voice, not on where it was rendered, so the build cannot tell them apart and nothing was
rendered twice. Splitting a book this way works well: one voice with most of the lines goes to the faster machine, and
the cast, the re-renders and the single-passage fixes stay at home, where they cost nothing and no session can end
under them.

## As a read-along

The finished book was aligned in [Storyteller](https://storyteller-platform.dev/) against the same EPUB as an earlier
Kokoro build of it. Both aligned 99.8% of their audio. Breeze matched 2,531 of 2,621 sentences and Kokoro 2,506 of
2,613, so a slower, more acted reading did not make alignment harder.

## Known limits

- English and Chinese only.
- The Whisper check catches wrong or missing words. It does not catch a stray noise between words: in the first chapter
  rendered, one passage had a short mouth noise that no measurement picked out. Re-render that chunk with another seed
  when you hear one.
- Whisper flags names and words from other languages that were in fact spoken correctly, and it is unreliable on very
  short lines (see above). Listen before re-rendering.
- Text in parentheses can be read as a vocal event: Breeze treats `(sigh)` and `(laugh)` as sounds.
- Speed in `cast.json` is ignored.

## License

Breeze TTS 2's weights, and the audio made with them, are covered by the BreezeBlue Research and Non-Commercial
License: private listening copies are fine, anything commercial is not. Read it at
<https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE>.
