# Walkthrough: how a book becomes an audiobook here, and why it works this way

This page goes through the whole process in order, says who does each step (a script, you, or an AI agent), and then
explains the decisions behind the design. The [README](../README.md) is the short reference. This is the long version.

## What this project is, honestly

It is a toolkit, not an app. It was built by one reader working with an AI coding agent (Claude Code) over about twenty
books, for personal listening: private audiobooks of small-press titles that will never get a commercial recording.

**It is for personal use.** Make a listening copy of a book you own, for yourself. Do not share, upload or sell what you
make unless you hold the rights to the book. The same goes for the read-along and endnote tools. The
[README](../README.md) has the full note.

The scripts do everything mechanical. **No script here understands a book.** Anything that needs reading comprehension or
taste is done by you or by an AI agent that can read and write files:

| Step | Who does it |
|---|---|
| Describe the book's layout (`book.json`) | You or an agent, by looking at the EPUB's HTML |
| Pull the text out in reading order | Script (`extract.py`, checked by `coverage.py`) |
| Decide who speaks each quote | An agent, from a prompt template (`attrib_prompt.md`) |
| Add delivery directions like `[whispers]` | An agent (`tag_prompt.md`). Only some voices use them |
| Pronunciations for odd names | You or an agent (`lexicon.json`) |
| Give every speaker a voice | Script (`build.py cast`), then you choose the main ones by ear (`audition.py` for Kokoro, `breeze_design.py` for voices made from a description) |
| Render, level, add pauses, join, write the `.m4b` | Script (`build.py all`) |
| Catch bad audio | Script (length checks in the build, `verify.py` with whisper) |

So there are three ways in:

- **A single-voice book** needs no AI at all: write one config file and run three commands (Part 1).
- **A multi-voice book** needs an agent for the speaker labels, or many hours of labelling by hand (Part 2). The prompts
  are plain text, so any capable agent works.
- **A paid or expressive voice** adds a few required steps so money, or days of rendering, are never spent on a
  half-prepared book (Part 3). That covers ElevenLabs, Qwen3-TTS and Breeze TTS 2, the open model that makes voices
  from a written description.

You need macOS on Apple Silicon for the local voices, Python 3.11 or 3.12, `ffmpeg`, and to be comfortable in a terminal.
Use it on books you own, without DRM. Nothing here removes DRM.

---

## Part 1: a single-voice book

### 1. Describe the book: `book.json`

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt     # 3.11 or 3.12; a bare python3 is often newer
mkdir -p books/my-book && cp ~/Books/my-book.epub books/my-book/
cp examples/book.json books/my-book/book.json
unzip -l books/my-book/my-book.epub        # which files are chapters?
```

Open one chapter's HTML and look at three things: which files are the chapters, how headings are marked, and how scene
breaks are marked. Put that into `book.json`:

- `units`: the chapter files in reading order, each with an `id` and `href`. Leave out whole sections you don't want read
  (notes, index, copyright page).
- `heading` and `section`: the tags or classes for chapter titles and scene breaks. Scene breaks are marked in many
  ways (a class, a run of empty paragraphs, only a style on the next paragraph); the README lists the setting for each.
- A book that is one long file with no chapters is one unit. Give it a `title`, or use the unit's `split` option (it needs the class that
  marks each piece's title) to make chapters from its headings.
- `dialogue`: `null` for a single-voice book.
- `backend`: `kokoro` unless you have a reason.

*Why a config file per book:* every publisher marks up EPUBs differently. A script that guessed would be wrong on a good
share of books, and wrong silently. A small file that states the layout makes each book's quirks visible and repeatable.

### 2. Extract and check

```bash
.venv/bin/python pipeline/extract.py books/my-book
.venv/bin/python pipeline/coverage.py books/my-book
```

`extract.py` prints one line per chapter with its paragraph, character, quote and scene-break counts. Check that the list of
chapters is what you expect, that no chapter is suspiciously short, and that `breaks=` is not 0 for a book that has scene
breaks: a break the config does not describe is dropped without an error. `coverage.py` then lists every block of text inside a chapter that would
*not* be read. Fix `book.json` until nothing of substance is left in the middle of a chapter.

*Why:* the rule is that everything inside a chapter is read (sidebars, lists, wordy tables), and only whole sections are
skipped. A silently skipped sidebar is a hole in the book, and it also breaks a read-along later, because the text and the
audio stop matching.

### 3. Build

```bash
pipeline/run.sh books/my-book all
tail -f books/my-book/build.log
```

This runs detached, keeps the Mac awake, and can be stopped and restarted at any point. The finished book is
`books/my-book/<Title>.m4b`, with chapters, cover and tags. Kokoro renders at roughly 15 times real time, so a ten-hour
book takes well under an hour. The very first build also downloads the Kokoro weights (about 340 MB) and a small
spaCy language model.

Listen to the start of a couple of chapters. If a name is said wrong, see step 6 below, then run the same command again:
only the changed lines are re-rendered.

---

## Part 2: a multi-voice book

Do steps 1 and 2 as above, but set `dialogue` to the book's quote marks, for example `{"open": "“", "close": "”"}`.
`extract.py` now splits every paragraph into narration and quotes, and writes `books/my-book/attrib/<unit>.txt`: the
chapter text with every quote numbered, like `[12]‘…’` (always single quotes there, whatever marks the book uses).

### 4. Speaker attribution (agent step)

Fill in the template `pipeline/attrib_prompt.md` once for the book (title, who the narrator is, the quote style, the main
characters with their exact spellings) and save your copy in the book's folder. Give one copy per chapter to an agent,
with `UNIT` replaced by the chapter's id. Each agent reads `attrib/<unit>.txt` and
writes `scripts/<unit>.json`:

```json
{"unit": "ch01",
 "speakers": {"1": "Porter", "2": "Porter", "3": "Marek", "4": "-"},
 "cast": {"Porter": {"gender": "m", "age": "old", "desc": "tired night porter"}}}
```

`"-"` marks a quote that is not speech (a title, a scare quote), which the narrator reads. Chapters are independent, so
the agents can run in parallel.

Check before moving on:

- Every numbered quote has a speaker. (`build.py preflight` reports missing ones on a paid backend. On Kokoro a missing
  quote is read in the narrator's voice, with a warning in the log.)
- If the book has a first-person narrator and the agents labelled their spoken lines with their name, either give that
  name a voice in `cast.json` or add it to `NARRATOR_KEYS` near the top of `build.py`, so the narrator's own speech
  stays in the narrator's voice.
- One character has one spelling across chapters.
- **Generic labels are not shared by different people.** "Neighbour" in chapter 3 and "Neighbour" in chapter 13 may be a
  man and an old woman. If so, rename one, or they will share a voice.

*Why the agent only returns numbers:* it never repeats or rewrites the text. The words that get spoken come only from
`extract.py`, so the model cannot drop, add or "improve" a single one. Its only possible mistake is a wrong speaker, which
is easy to hear and cheap to fix.

### 5. Cast and auditions

```bash
.venv/bin/python pipeline/build.py books/my-book cast
```

This merges the agents' character notes into `cast.json`, counts each speaker's lines, and gives everyone a voice by
gender from a pool. Then pick the main characters yourself:

```bash
.venv/bin/python pipeline/export_script.py books/my-book     # audition.py reads the file this writes
.venv/bin/python pipeline/audition.py books/my-book --top 8
```

For each of the eight biggest speaking parts, `audition.py` takes one typical line of theirs and renders it in every
candidate Kokoro voice of the right gender. Each take is introduced by a spoken label, and they are joined into
`books/my-book/audition/<speaker>.m4a`. Listen, choose, and write the choice into `cast.json`:

```json
{"narrator": {"voice": "bm_lewis", "speed": 1.0},
 "voices": {"Marek": {"voice": "am_onyx:0.7,bm_george:0.3"}, "Ilse": {"voice": "af_heart"}}}
```

A voice can be a weighted blend of two Kokoro voices, which is a cheap way to get more distinct characters. Running
`build.py cast` again keeps your manual picks.

*Why auditions are on real lines:* a voice that sounds fine reading a test sentence can be wrong for a character. Hearing
the character's own line in ten voices back to back makes the choice quick.

### 6. Pronunciation: `lexicon.json`

```json
{"Camus": "kæmˈu", "Kierkegaard": "kˈɪɹkəɡɑɹd", "_note": "keys starting with _ are ignored"}
```

Word to phonemes, in the spelling used by Kokoro's phonemizer (misaki), which is close to IPA with a few letters of its
own (`O` for the vowel in "go", `I` for the one in "my"; the [misaki](https://github.com/hexgrad/misaki) repo lists them all). The build passes each entry inline, so it applies
everywhere the word appears, including possessives and plurals. Changing an entry re-renders only the lines containing
that word. For things that are not single words (hashtags, odd numbers), `book.json` has a `say` map of plain text
replacements.

### 7. Build, listen, fix

Same command as Part 1: `pipeline/run.sh books/my-book all`. What it does, in order:

1. **plan**: turns text, speaker labels, cast and lexicon into a list of chunks per chapter, each with its voice and the
   pause that follows it.
2. **synth**: renders each chunk to its own WAV file. Chunks that already exist are skipped.
3. **assemble**: trims and fades each chunk, levels it, inserts the pauses and joins the chapter.
4. **book**: joins the chapters into one `.m4b` with chapter marks, cover and tags.

Fixing something is always the same loop: change the text config, the speaker file, the cast or the lexicon, and run the
build again. Only what changed is rendered.

### 8. Archive the reading

`export_script.py` writes `master/<id>.script.json`: every line in order with its speaker, the cast descriptions, the
lexicon and the pauses. Nothing in it depends on a TTS model. Keep it. When a better model comes out, the book can be
re-rendered from this file without redoing any of the reading work.

---

## Part 3: paid and expressive voices (ElevenLabs, Qwen3-TTS, Breeze TTS 2)

Any book can be rendered with another backend by setting `backend` in `book.json`, or for one run with
`AUDIOBOOK_BACKEND=elevenlabs`. Single characters can also be sent elsewhere: add `"backend": "elevenlabs"` to one
entry in `cast.json` and only that character's lines go there.

These backends accept delivery directions, so there is one more agent step:

- **Tag pass.** `pipeline/tag_prompt.md`, one agent per chapter, writes `scripts/<unit>.tags.json`, for example
  `{"tags": {"7": "[sleepy]", "40": "[whispers]"}}`. Only lines where the text signals a delivery get a tag, about one in
  five. ElevenLabs v4 reads them as audio tags; Qwen3-TTS and Breeze take them as a style instruction. Kokoro ignores
  them.
- **Voices for that backend** go in `cast.json` under `backends.<name>`, in that provider's own voice ids.

For a paid backend, the build refuses to start until the book is fully prepared. Run the check on its own with:

```bash
.venv/bin/python pipeline/build.py books/my-book preflight
.venv/bin/python pipeline/build.py books/my-book plan        # prints the characters and credits a render would cost
```

It wants quotes split, a speaker for every quote, the tag pass done, a voice for every speaker with three or more lines
(or a written reason to leave them to the narrator), and a narrator audition you approved, recorded under
`backends.<name>.audition.approved`. Use `AUDIOBOOK_MAX_CHUNKS` to render a small, cheap sample first.

### Breeze TTS 2: a full cast at home

Breeze costs no money, but it is slow (about half realtime on a Mac), so the same care applies: a ten-hour book is
about twenty hours of rendering, and nobody wants to find out on day two that the narrator was the wrong choice.

It has no fixed list of voices. You write a description of each one, and the model makes it:

1. **Describe** each voice in `<book-dir>/breeze_voices.json`: a sentence or two on age, origin and manner, plus about
   ten seconds of your own words for it to speak.
2. **Design** a few takes of each with `breeze_design.py` and listen. Each seed gives a different voice. For the
   narrator and the main characters, `casting.py` goes further: several descriptions per role, a passage of the book
   read in every take, and one page to listen and pick on ([BREEZE-MAC.md](BREEZE-MAC.md#a-casting-page-several-candidates-per-role)).
3. **Keep one clip per voice** and point the entry at it. From then on every line is cloned from that clip. This
   matters: a description alone gives a slightly different voice on every line.
4. **Clone a short stretch** from the narrator's clip and listen across the joins before committing to it.
5. **Render** with `breeze_run.py`, which works through the book unattended, checks every passage with Whisper,
   re-renders the doubtful ones once, and can be paused whenever you need the Mac's memory back.

A book with a narrator and 35 quoted voices was made this way, and a novel with about 100 voices is in progress. The
narrator of the first one was rendered on a rented GPU and the rest at home; the two mix freely, because a chunk's
name does not depend on where it was rendered. [BREEZE-MAC.md](BREEZE-MAC.md) covers the Mac, including what the check
does and does not catch, and [COLAB.md](COLAB.md) covers Google Colab, including what went wrong on a whole-book run.

Breeze's license is non-commercial, for the audio as well as the weights. Private listening copies are fine.

Things learned the expensive way:

- **Content rules apply to fiction.** ElevenLabs refuses some violent or sexual passages, and not consistently. The
  backend retries a refused chunk sentence by sentence, then reads what is still refused with the speaker's Kokoro voice
  and logs it. Read the provider's policy before sending a book with mature scenes, above all scenes involving minors.
  Such a book is better kept on local models from the start.
- **Autoregressive models wander.** Qwen3-TTS and Breeze sometimes skip, repeat or invent a few words. After a render,
  run `verify.py`, which transcribes every chunk with whisper and compares it with the text. `--reroll` deletes the
  flagged chunks so the next build renders them again. Kokoro does not have this problem.
- **The check is a filter, not a verdict.** Whisper is unreliable on lines of four words or fewer, and it spells names
  and foreign words its own way. On a 2,759-passage book, 50 passages were still flagged after a re-render; 43 of them
  were lines of four words or fewer, and of the other seven, heard by a person, one was really wrong. Listen to the
  longer flagged passages and leave the short ones unless you hear a problem.
- **Where each voice is good.** In our use Kokoro is a steady narrator, costs nothing and is fast. Qwen3-TTS was
  better for emotional secondary characters than for narration, where it stressed the wrong words. Breeze TTS 2 is
  also free and gives as many distinct voices as you can describe, but it renders about thirty times slower than Kokoro
  on the same Mac. ElevenLabs v4 was the best and the only one that costs money. A mixed cast, local narrator plus a
  few paid voices, gets most of the benefit.

---

## Part 4: read-alongs and endnotes

- **Storyteller read-alongs.** An audiobook built here reads exactly the text in the EPUB, so it usually aligns cleanly.
  For the books that do not, and for bought audiobooks, see [STORYTELLER-ALIGNMENT.md](STORYTELLER-ALIGNMENT.md) and the
  scripts in `storyteller/`. That page covers both Storyteller v2 and the v3 beta's new aligner, which need different
  fixes; [STORYTELLER-V3.md](STORYTELLER-V3.md) has the v3 test and how to run its heavy step on a Mac.
- **Endnotes in a bought audiobook.** Many commercial recordings skip the notes. [ENDNOTES.md](ENDNOTES.md) describes
  how to read them in a second voice and splice each one in after its sentence.

---

## Why it is built this way

Each of these came from a specific failure.

**The language model only labels, it never writes.** The first design question was how to use a model for dialogue
without letting it touch the text. Numbering the quotes in a script and asking only for "number → speaker" removes the
whole class of dropped and invented words.

**One WAV per chunk, named by a hash of its content.** The file name comes from the spoken text, the voice and the speed.
A crash loses nothing. A changed line re-renders one chunk. A paid voice rendered once can be reused in any later build of
the same book. Lexicon edits are part of the hash too, so a pronunciation fix always takes effect.

**Chunks are cached outside `~/Library/Caches`.** Some backup tools skip that folder, and paid renders are worth backing
up. The default is `~/AudiobookCache`.

**Memory is watched.** mlx-audio keeps memory unless its cache is cleared after every generation. One early build reached
13 GB after about 900 chunks and froze an 18 GB Mac. The backend now clears the cache each time, the build restarts the
render process when it passes a limit, and each chapter renders in a fresh process at low priority.

**Chunk size depends on the model.** Kokoro gets short chunks (about 320 characters) because long ones degrade. ElevenLabs
gets long ones (about 1,400) because every join inside a long sentence is a chance for a change of tone. Overlong sentences
are split at the `;`, `:`, comma or dash nearest the middle.

**Every join is treated.** Silence is trimmed at each end with 50 ms kept, and an 8 ms fade is applied, after clicks were
heard where a quote met its narration. Every chunk is levelled to the same loudness, so a quiet voice next to a loud one
does not make you reach for the volume.

**Pauses are fixed numbers, tuned by ear at 2 to 2.5 times speed.** That is how these books are listened to. Between
pieces of one line 0.25 s, same speaker 0.30 s, change of speaker 0.40 s, paragraph 0.80 s, scene break 1.4 s, heading
1.5 s, end of chapter 2.0 s. They are constants near the top of `build.py` if you listen at normal speed and want more air.

**Bad chunks are caught by arithmetic first.** A chunk whose length does not fit its character count (between 1/40 and
1/5.5 seconds per character) is rendered again. That catches silent, truncated and runaway audio without any model.

**The ebook is the source of truth.** When audio and text disagree, the audio is changed to match the book, not the other
way round. That is what `coverage.py` enforces, and it is why read-alongs of these books align.

**Paid renders need the full treatment.** An early single-voice config was nearly sent to a paid backend as narrator-only,
which would have spent the money on the weakest possible version of the book. The preflight check exists so that cannot
happen by accident.

**The narrator keeps the one-liners.** Giving every two-line character their own voice sounds busy, and in essays a quote
in the middle of a sentence should not change voice. The rule that worked: cast speakers with three or more lines, and let
the narrator do the rest with a delivery tag. The paid-backend preflight enforces it. On Kokoro, `build.py cast` gives
every speaker a pool voice instead; to hand one back to the narrator, give that speaker the narrator's voice in `cast.json`.

**Essay collections get one narrator per author.** A unit in `book.json` can name its own `narrator` from the cast, so a
book of essays by different people does not sound like one person wrote it all.

**A big model does not need a live backend.** Breeze was first run on a rented GPU, and a Colab GPU cannot be called
from your own machine without a tunnel, which Colab forbids. Because every chunk is a file named by its content, the
uncached chunks can be exported as a job, rendered anywhere, and dropped into the cache. The build never knows the
difference, and one book can mix machines.

**A designed voice is made once, then cloned.** The first Breeze chapter changed accent between one line and the next,
with the same description and the same seed. Keeping one ten-second clip per voice and cloning every line from it
fixed that, and it held for a whole book.

**A second build never takes the first one's file name.** A re-render of a book in another model is written as
`"<Title> (Breeze).m4b"`, so the older audiobook stays there to compare with and to fall back on.

**The `.m4b` is written with ffmpeg's `ipod` muxer, not `mp4`.** That gives the file Apple's audio-file brand. macOS
also labels every `.m4b` as protected, so to play one in QuickTime, rename a copy to `.m4a`.

---

## What is not automated

- Writing `book.json`. It takes ten minutes for a clean EPUB and an hour for a strange one.
- Judging the `coverage.py` and `extract.py` output.
- Speaker attribution and the tag pass. The repo ships the prompts, not a program that calls a model.
- Choosing voices and writing pronunciations.
- Auditions for paid backends. `audition.py` covers Kokoro only. `breeze_design.py` and `casting.py` make the takes for Breeze, but
  writing the descriptions and choosing between takes is yours.
- Listening. The checks narrow a book down to a handful of passages worth hearing; they do not replace hearing them.
- Anything book-specific in `storyteller/` and `pipeline/augment/`: those scripts are worked examples for particular
  publishers' markup and say so at the top.

## If you are an AI agent asked to make a book with this

1. Read this page, then `examples/book.json` and the docstring at the top of each script you are about to run.
2. Write `book.json` from the EPUB's real HTML. Do not guess class names.
3. Run `extract.py` and `coverage.py`, and resolve every mid-chapter gap before going on.
4. For dialogue, run one sub-agent per chapter with the filled-in `attrib_prompt.md`. Never have a model output book text.
5. Check label collisions and spelling across chapters, then run `build.py cast`.
6. Stop and let the person choose the narrator and main voices from `audition.py` output, or for Breeze from a
   `casting.py` page. Do not choose for them.
7. Before any paid render: run `preflight` and `plan`, tell the person the cost, and wait for a yes.
8. Before any slow or metered render (Breeze on a Mac, a rented GPU): send short samples and wait for the person to
   choose a voice. Do not render a chapter to audition a voice. Say what the run will cost in hours or compute units.
9. On a rented GPU, follow the account rules in [COLAB.md](COLAB.md) to the letter: the person's Google account is
   worth more than the book. Release the machine when the job ends, and never while you wait for an answer.
10. Report check results as counts, and ask the person to listen to the few passages that stay flagged. Do not paste
    book text into the conversation to show what was flagged.
11. Never commit, upload or share anything under `books/`, or any audiobook built from it. It is copyrighted text and
    audio, made for the person's own use.
