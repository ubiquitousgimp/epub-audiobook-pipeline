# epub-audiobook-pipeline

Turn a DRM-free EPUB into a multi-voice audiobook (`.m4b` with chapters) on your own Mac, and make it align cleanly as a
[Storyteller](https://storyteller-platform.dev/) read-along.

It was built for personal listening, to make audiobooks of small-press books that will never get a commercial recording,
and it has been used on about twenty of them: novels, translated fiction, history and philosophy. It also contains a toolkit for getting stubborn
books to align in Storyteller (see [docs/STORYTELLER-ALIGNMENT.md](docs/STORYTELLER-ALIGNMENT.md)), and a way to add a
book's endnotes to an audiobook that skipped them (see [docs/ENDNOTES.md](docs/ENDNOTES.md)).

**For personal use.** This is for making a private listening copy of a book you own, much like having your computer read
it aloud to you. The repo contains no book text and no audio, and nothing in it removes DRM. An audiobook made with it is
not yours to share, upload or sell unless you hold the rights to the book. Copyright law differs between countries, and
TTS providers set their own terms for the audio they generate. Following both is up to you, and nothing here is legal
advice.

**New here?** Read the [walkthrough](docs/WALKTHROUGH.md): every step in order, which ones a script does and which need
you or an AI agent, and why the pipeline is built the way it is.

## About

One reader and an AI coding agent (Claude Code) built this, a book at a time, and it is published as it is used: a
working toolkit with its notes, not a product. Nothing here is a benchmark. Every number in the docs is something
that happened on one Mac (an M3 Pro with 18 GB) or one rented GPU, and the docs say which.

Where it stands in December 2026:

- **Kokoro** is the default and the workhorse: about twenty books, from single-narrator essays to novels with casts of
  thirty or more. A ten-hour book renders in under an hour.
- **ElevenLabs v4** has re-rendered several of those books with full casts, including a 29-hour novel. It is the best
  and the only one that costs money, and the build refuses to spend any until a book is fully prepared.
- **Qwen3-TTS** made one short book and is otherwise used for single expressive characters.
- **Breeze TTS 2** is the newest: an open model that makes each voice from a written description. One seven-hour book
  with 36 voices is finished, its narrator rendered on a Colab GPU and its cast on the Mac. A long novel with about 100
  voices is rendering at home. See [docs/BREEZE-MAC.md](docs/BREEZE-MAC.md) and [docs/COLAB.md](docs/COLAB.md).
- **Read-alongs:** about eighty books are aligned in Storyteller, bought audiobooks and home-made ones, and the hard
  cases are what the `storyteller/` scripts came from. The Breeze book aligned as well as its Kokoro build (99.8% of the
  audio). All of that is on Storyteller v2. Thirteen of the hardest books were re-run on the v3 beta's new aligner in
  December 2026: roughly ten times faster, as good or better on eleven, worse on one and unable to align one
  ([docs/STORYTELLER-V3.md](docs/STORYTELLER-V3.md)).
- **Not done yet:** a whole-book render through Google's Colab CLI, more than one voice in a Colab job, and any language
  other than English.

The docs include the failures, because those are the useful part: the overnight Colab run that could not get its audio
out of a browser tab, the voice that changed accent between lines, and the check that left fifty passages flagged,
nearly all of them false alarms.

## What it does

- **Reads the EPUB properly.** You give each book a small config file, `book.json`, saying which spine files are chapters, how
  headings and section breaks are marked, and which quote marks open dialogue. `extract.py` turns that into ordered paragraphs
  split into narration and dialogue. Everything inside a chapter is read, including sidebars, lists and wordy tables; only
  whole sections like notes and the index are skipped. `coverage.py` lists anything that would be left unspoken.
- **Multiple voices (optional).** Every quote is numbered. A language model (any agent, with the prompt in
  `pipeline/attrib_prompt.md`) only says *who* speaks quote *n*, never repeats the text, so no words can be dropped or
  invented. `build.py cast` assigns voices by gender, and you hand-pick the main characters. `audition.py` renders one line in
  every candidate Kokoro voice so you can choose by ear (run `export_script.py` first: `audition.py` reads the master script it writes).
  With Breeze TTS 2 there is no list to choose from: you describe each voice in a sentence or two, `breeze_design.py`
  makes a few takes, and every line is then cloned from the take you keep. For the main voices, `casting.py` tries
  several descriptions per role, reads a passage of the book in each take, and builds one page to listen and pick on.
- **Pronunciation.** Per-book `lexicon.json`: word → IPA, passed inline to Kokoro's phonemizer (misaki) as `[Word](/ipa/)`.
  Changing an entry re-renders only the chunks that contain that word.
- **Text cleanup for speech.** Dates, spaced ellipses, `&`, epigraph dashes and Spanish honorifics (misaki reads "Sr" as
  "ess-ar"); sentence splitting that breaks overlong sentences at `; : ,` or dashes nearest the middle.
- **Audio that sounds finished.** Silence trimmed at −50 dB with 50 ms kept at each edge, 8 ms fades so joins never click,
  every chunk levelled to −20 dB RMS. Pause lengths were tuned by ear for listening at 2–2.5×: between pieces of one long line 0.25 s,
  same speaker 0.30 s, speaker change 0.40 s, paragraph 0.80 s, section break 1.4 s, heading 1.5 s, end of chapter 2.0 s.
- **Catches bad chunks automatically.** Each chunk's length is checked against its character count (1/40 to 1/5.5 seconds per
  character), so truncated, runaway and silent chunks get re-rendered. `verify.py` transcribes chunks with whisper and flags
  ones that skip, repeat or wander, which matters for autoregressive models. It narrows a book down to a few passages
  worth hearing; on very short lines and foreign names most of its flags are false alarms.
- **Resumable and re-renderable.** One WAV per chunk, cached by content hash, so a crash or a changed line re-renders only
  what changed. `export_script.py` writes a model-independent record of the whole reading (text, speakers, pauses, lexicon),
  so when a better TTS model comes out the book can be re-rendered without redoing any of the reading work.

## Backends

| Backend | Runs on | Notes |
|---|---|---|
| `kokoro` | Apple Silicon (mlx-audio) | Default. Kokoro-82M, about 15× realtime on an M-series Mac. Voice blends like `am_onyx:0.7,bm_george:0.3` |
| `qwen3tts` | Apple Silicon (mlx-audio) | Qwen3-TTS CustomVoice. Slow (0.3–1× realtime) but takes a per-line delivery style |
| `elevenlabs` | API (paid) | `eleven_v4`. Needs `ELEVENLABS_API_KEY`. Moderation refusals fall back to Kokoro sentence by sentence |
| `breeze` | Apple Silicon (mlx-audio), or a cloud GPU | Breeze TTS 2, 3B. Voices designed from a description, then cloned; takes a per-line delivery style. About 0.5× realtime on a Mac, with a runner that renders, checks and re-renders a whole book unattended and can be paused ([docs/BREEZE-MAC.md](docs/BREEZE-MAC.md)); about 1× as a batch job on a Colab L4 ([docs/COLAB.md](docs/COLAB.md)). Non-commercial license |

Any speaker can be routed to a different backend (for example, a Kokoro book with one character on ElevenLabs). A new model
is one file in `pipeline/backends/` exposing `Backend.sr` and `Backend.tts(text, voice, speed)`.

A model that is too big or too slow for the Mac does not need a live backend. `breeze` shows the pattern: export the
uncached chunks, render them wherever there is a GPU, and import the audio into the cache. One finished book was made
both ways at once, its narrator on a Colab GPU and its other 35 voices on the Mac.

A second build of a book in another model is written under its own name (`"<Title> (Breeze).m4b"`), so it never
replaces the first.

Hard-won notes:
- mlx-audio leaks memory unless `mx.clear_cache()` runs after every generate (13 GB after 900 chunks). The backend does it,
  and `build.py` also restarts the synth process if it passes 2.5 GB.
- Mux with `-f ipod`, not `-f mp4`. macOS treats every `.m4b` as DRM-protected, so rename a copy to `.m4a` to play it in
  QuickTime.

### Paid backends

A paid backend gets the full treatment or nothing. `build.py` runs a preflight check before `plan`, `synth` and `all`, and
refuses to render with a paid backend unless:

- `book.json` sets `dialogue`, so quotes are split out;
- every unit with quotes has `scripts/<unit>.json` with a speaker for every quote, and the delivery-tag pass has been run
  (`pipeline/tag_prompt.md` writes `scripts/<unit>.tags.json`; a `tags` key inside `scripts/<unit>.json` overrides it);
- `cast.json` has a `backends.<name>` section with a `narrator`, and a voice for every speaker with three or more lines (or
  a reason under `narrator_reads` for leaving one to the narrator);
- `backends.<name>.audition.approved` records the narrator you picked after listening to candidates.

`build.py <book-dir> preflight` runs the check on its own and lists what is missing. `build.py plan` prints the credits a
render would cost before anything is spent.

## Quick start

Requirements: macOS on Apple Silicon for the local backends, Python 3.11 or 3.12 (the misaki phonemizer does not install
on 3.13 or later), `ffmpeg` on `PATH`. Name the Python version when you make the environment: a bare `python3` is often
a newer one. The first render downloads the Kokoro weights (about 340 MB) and a small spaCy language model.

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt
mkdir -p books/my-book && cp ~/Books/my-book.epub books/my-book/
cp examples/book.json books/my-book/book.json      # then edit it (see below)
.venv/bin/python pipeline/extract.py books/my-book   # check the per-chapter counts it prints
.venv/bin/python pipeline/coverage.py books/my-book  # anything left unspoken?
pipeline/run.sh books/my-book all                     # detached, resumable; log in books/my-book/build.log
```

The finished book lands in `books/my-book/<Title>.m4b`. `books/` is ignored by git.

**Writing `book.json`:** `unzip -l` the EPUB and look at one chapter's HTML. List the chapter files as `units` (each with an
`id` and `href`), set `dialogue` to the book's quote marks (or `null` for a single-voice book), and say how headings
(`heading.tags`, `number_class`) and section breaks (`section.break_classes`) are marked. `examples/book.json` is a filled-in
example. Numeric dates are read month first (`09/22/14` is September 22nd, 2014); set `"date_order": "dmy"` for a book
that writes the day first (`2/5/92` is then May 2nd, 1992).

**Check the `breaks=` count** that `extract.py` prints for each chapter. Publishers mark scene breaks in many ways, and a
break the config does not describe is dropped without an error: the book still reads, but scenes run together with no
pause. A line of asterisks is always a break. The other ways, all under `section`:

| Setting | A break is |
|---|---|
| `break_classes` | an element with one of these classes (an ornament, a spacer paragraph) |
| `break_empty_classes`, `break_empty_run` | a run of empty paragraphs with one of these classes (three in a row unless you set the run length) |
| `first_para_class` | the gap before a paragraph with this class, for books that only style the first paragraph after a break |
| `break_text_regex` | a paragraph whose whole text matches (`"§"`, `"\\d+"`) |
| `numbered_paras` | a paragraph that is only a number and a full stop |

Other options for unusual books:

- Leaving things out: `skip_classes` (whole elements), `strip_selectors` (CSS selectors, for example `sup` for note
  markers), `strip_text` and `strip_regex` (pieces of text), `section.stop_text_regex` (drop the rest of a chapter from
  a matching paragraph on).
- Fixing how text is read: `lowercase_selectors` (small-caps openings stored in capitals), `dropcap_selectors` (a drop
  cap split from the rest of its word), `say` (plain-text replacements, applied by the build).
- Kinds of paragraph: `section.subhead_classes` (headings inside a chapter), `dialogue_classes` (a paragraph that is
  speech without quote marks), `block_classes` and `block_ancestors` (block quotations, which can have a `Block` voice
  of their own in `cast.json`), `section.table_cells` (read every table cell, not only wordy tables).
- Headings: `heading.title_class`, `subtitle_class`, `number_class`, `split_regex`.
- Per unit: `split` (several pieces in one file), `prepend`/`append` (extra pages such as an epigraph), `spoken_before`,
  `title`, `number`, `chapter_label`, `narrator`.

`extract.py` also prints `unclosed-quotes=` when a paragraph opens a quote and never closes it. That is normal for a
quotation that runs over several paragraphs, and worth a look otherwise.

**Terms in quotation marks.** Anything inside the book's quote marks is treated as a line of speech and rendered as a clip
of its own, with a short pause before and after. That is right for dialogue and wrong for an author who puts single words
and terms in quotation marks mid-sentence: the term comes out as a small stutter, on every backend. `build.py plan` warns
when it finds them, and you choose by ear:

```bash
python pipeline/quote_audition.py books/my-book        # or name units; --n examples, --words longest quote to fold
```

It picks a few such sentences from across the book and writes two files to `books/my-book/audition/`: A, as the book reads
them now, and B, with each short quote folded back into its sentence. If B sounds better, set `"fold_short_quotes": 3` in
`book.json` for the whole book, or on one entry in `units` for that chapter only, and plan again. The number is the longest
quote, in words, to fold. It is off by default, the audition touches nothing in the cache, and turning the setting on
re-renders only the chunks around each folded quote.

Only a quote that the narration runs straight into is folded (`he called it the "gap" between them`). Dialogue is never
touched, however short: not a line a character speaks, not a quote that opens its paragraph, and not one introduced by a
comma or colon (`She said, "No."`). Quick-fire exchanges in fiction stay as separate lines.

Optional settings (environment variables):
- `AUDIOBOOK_CACHE`: chunk cache folder (default `~/AudiobookCache`)
- `NTFY_URL`, or `HA_URL` + `HA_TOKEN` + `HA_NOTIFY`: phone notification when a build finishes
- `AUDIOBOOK_POST_BUILD`: a command to run after each build
- `WHISPER_URL`: an OpenAI-compatible transcription endpoint for `verify.py` (default `http://127.0.0.1:8765/audio/transcriptions`). whisper.cpp's server is one: `whisper-server -m <model.bin> --port 8765 --inference-path /audio/transcriptions`
- `AUDIOBOOK_BACKEND`: render with a different backend than the one in `book.json`
- `AUDIOBOOK_WORKERS`, `AUDIOBOOK_MAX_CHUNKS`: parallel requests, and a cap on chunks per run (useful for a cheap test)
- `ELEVENLABS_MODEL`, `QWEN3_TTS_MODEL`, `BREEZE_MLX_MODEL`: override a backend's model
- `BREEZE_SEED`: seed for Breeze chunks (re-render a bad chunk with another one); `BREEZE_LOCAL=0`: never render Breeze on this machine

Keep API keys in your environment or secret manager, never in this folder.

Two more helpers live in `pipeline/`: `mp3s_to_m4b.py` joins a folder of per-chapter audio files into one chaptered `.m4b`,
and `pdf2epub.py` turns a text-layer PDF of an essay collection into a clean EPUB (needs poppler; written for one layout,
so expect to adjust its patterns).

## Storyteller toolkit (`storyteller/`)

| Script | For | What it does |
|---|---|---|
| `audit.py` | v2 | Lists every read-along by aligned-audio %, unaligned tracks and `not-found` chapters, from Storyteller's `report.json` files |
| `findboundaries.py` | v2 | Offline reimplementation of Storyteller v2's chapter-placement test (5-word n-gram votes, 1,000-word bins, 50% / 20% cut-offs). Predicts which chapters will fail before you queue |
| `tcheck.py` | v2 | Compares each chapter's start and end anchors and body with a captured transcript |
| `zwsp.py`, `zwsp_phrase.py` | v2 | Insert invisible U+200B into numbers or an over-repeated phrase, so they stop spreading v2's votes. v3 does not need them |
| `alignment_edition.py` | v2 and v3 | Builds an "alignment edition" of an EPUB: strips endnote markers, hidden page numbers and unread figures, and adds hidden sentence breaks to run-on prose. On v3 the hidden breaks still help; the stripping is optional |
| `footnotes_inline.py` | v2 and v3 | Turns end-of-section footnotes into same-file `noteref`/`aside` pairs, so Storyteller reads them where the narrator does |
| `v3.py` | v3 beta | Adds a book, starts an alignment, lists jobs and prints a book's alignment report through the v3 API |

The *why* behind each one is in [docs/STORYTELLER-ALIGNMENT.md](docs/STORYTELLER-ALIGNMENT.md), and the v3 test and setup
are in [docs/STORYTELLER-V3.md](docs/STORYTELLER-V3.md).

## Also: articles as a private podcast

We use three of the backends above (Kokoro, Breeze and ElevenLabs) in a separate, private project that turns articles into
podcast episodes. It watches RSS feeds and accepts links by hand, cleans up each article, and has a Mac turn it into audio.
A small home server then publishes it to a private podcast feed that a normal podcast app can play.

That code isn't published, because it's built around one household's setup. If you'd like to build something similar,
[open an issue](https://github.com/ubiquitousgimp/epub-audiobook-pipeline/issues/new) and ask. We're happy to explain how
the pieces fit together. As with the audiobooks, it's for private listening: please don't republish other people's articles.

## Feedback

Found a bug, or want something added? [Open an issue](https://github.com/ubiquitousgimp/epub-audiobook-pipeline/issues/new/choose).
There is a form for bug reports and one for feature requests. Say what kind of book it was and which backend you used,
and please do not attach book text or audio from a copyrighted book.

## Credits

- [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M) (Apache-2.0) and its [misaki](https://github.com/hexgrad/misaki) phonemizer
- [mlx-audio](https://github.com/Blaizzy/mlx-audio) for running Kokoro, Qwen3-TTS and Breeze TTS 2 on Apple Silicon
- [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2) (BreezeBlue Research and Non-Commercial License, which
  also covers the audio made with it)
- [Storyteller](https://gitlab.com/storyteller-platform/storyteller) (MIT). The scripts in `storyteller/` reimplement its
  published v2 alignment logic in Python to predict its results; no Storyteller code is included.

## License

MIT. See [LICENSE](LICENSE).
