# Making read-alongs align in Storyteller

[Storyteller](https://storyteller-platform.dev/) aligns an EPUB with its audiobook and writes EPUB 3 media overlays. Most books
align at 96–100% with no help. This page covers the books that don't, and why.

Storyteller now has two aligners, and they fail in different ways. Read the part for the version you run:

| | Storyteller v2 (stable, `web-v2.x`) | Storyteller v3 (beta) |
|---|---|---|
| How it aligns | Whisper transcribes the audio, then each chapter's text is located in the transcript | CTC forced alignment: an acoustic model scores the audio against the book's own text. No transcript is kept |
| Where chapters get lost | The vote that places a chapter in the transcript | Mostly content: text the narrator does not read, or reads somewhere else |
| On this page | [Storyteller v2](#storyteller-v2-the-whisper-aligner) | [Storyteller v3](#storyteller-v3-beta-the-ctc-aligner), with the test behind it in [STORYTELLER-V3.md](STORYTELLER-V3.md) |

The tools are in [`storyteller/`](../storyteller).

## Storyteller v2 (the Whisper aligner)

This part is based on fixing about a dozen difficult books (57-hour histories, one-sentence novels, footnote-heavy
nonfiction). All but one ended up at 98.4–100% of the audio. The exception looked just as good and was not: one chapter
of about two hours was never placed, and our own audit hid it (see the note on `audit.py` under the workflow below).
Everything in this part was checked against Storyteller's source
(`libraries/align/src/align/{align,search,slugify}.ts`, tag `web-v2.14.23`, MIT-licensed).

### How v2 finds a chapter

1. Both the chapter text and the whole book's transcript are *slugified*: lowercased, reduced to ASCII letters and digits, and
   **every number is spelled out** ("1938" → "one thousand nine hundred thirty eight").
2. Every run of 5 words (an n-gram) in the **whole chapter** is looked up in the **whole transcript**. Each hit casts a vote
   for where the chapter starts and ends, and votes are grouped in bins of 1,000 words.
3. The chapter is rejected as `not-found` if **more than half of its n-grams are missing** from the transcript, or if the
   **best bin holds under 20% of the votes**.
4. Spine items are placed in order. A later chapter is narrowed to the largest gap left by the chapters already placed, so
   **one false match can quietly split the next chapter**, and that chapter is *not* listed as `not-found`.
5. Matching sentences inside a placed chapter is forgiving. Almost every bad read-along is a *placement* failure.

`storyteller/findboundaries.py` reproduces steps 1–3 offline. It's been checked against four real books and its predictions
held. Run it on an EPUB plus a transcript before queuing a difficult book.

### Failure causes and fixes (v2)

| Symptom | Cause | Fix (tool) |
|---|---|---|
| Number-dense nonfiction: every chapter `not-found` even though the words match | Spelled-out numbers make thousands of identical phrases, so the votes spread everywhere and the best bin gets 2–6% | Put U+200B after the first digit of each number (`zwsp.py`). The reader doesn't see it, and those n-grams count as missing instead of voting everywhere |
| One phrase repeated thousands of times ("the fact that" ×18,800 in *Ducks, Newburyport*) | Same vote spreading, caused by a phrase | Break the phrase's key word with U+200B (`zwsp_phrase.py`) |
| Chapters that are one 40,000-character sentence | Sentence matching needs sentence-sized pieces | Hidden breaks: `,<span style="display:none">.</span> ` every ~220 characters (`alignment_edition.py split=True`). Storyteller's splitter accepts a period followed by a lowercase word, and its reader shows the page unchanged. A reader app that ignores `display:none` shows `,.` at each break: for those, `split="visible"` writes real periods instead |
| Endnote markers glued to sentence ends (`life.<sup>1</sup> The…`), hidden page-number spans | Sentence ends and n-grams broken | Strip the markers and hidden spans (`alignment_edition.py`) |
| Per-chapter endnotes appended *inside* the chapter file | The chapter's end anchor is never narrated, so the chapter is cut short or dropped | Strip the `<aside>` notes, or read them in the audio (see [ENDNOTES.md](ENDNOTES.md)) |
| Body text in `<div>`s rather than `<p>`s | Storyteller only takes paragraphs, so the chapter becomes one sentence | Convert leaf text divs to `<p>` |
| A running title or title block at the top of every chapter that the narrator doesn't read | The chapter start never matches, and later chapters cascade | Strip it |
| Tiny spine pages (part titles, dedications, 4–20 words) or a title page whose text appears again mid-book | They false-match later and claim part of the next chapter's range | Blank them, or make their text match only the spoken opening (e.g. "BY *Author*") |
| The narrator reads footnotes inline but the EPUB puts them at the end of the section | The audio runs ahead of the text, so the first sentence batch misses | Make them same-file `noteref` → `aside epub:type="footnote"` pairs. Storyteller's `inlineFootnotes` then places each one at its marker (`footnotes_inline.py`) |
| A random chapter loses thousands of words | Whisper repetition loop (one phrase ×351) | Run whisper.cpp with `-mc 0` |

Rule for generated audiobooks: **whatever the TTS skips must also be stripped from the EPUB you align against**, and the reverse.
If you generated the audio yourself, the exact spoken text is already on disk (each chunk's text in `plan.json`). Use it as the
transcript for `findboundaries.py`. Better still, write the media overlay directly from chunk durations and skip
re-transcription altogether.

### Workflow for a difficult book (v2)

1. Queue it once and **copy `assets/<Book>/transcriptions/*.json` while it processes**. Storyteller deletes them when it's done.
2. `audit.py <assets>` lists every read-along by aligned-audio % and `not-found` chapters (from `.storyteller/report.json`).
   **Read the unaligned-tracks column too.** The report gives no length for a track that was not aligned at all, and
   Storyteller removes its transcoded audio when a book is done, so the percentage (marked `*`) covers only the tracks
   that were placed. A few short unaligned tracks are usually credits. To be sure nothing bigger is missing, compare the
   `audio_h` column with the audiobook's real length. A book showed 99.6% here for weeks with a two-hour chapter missing.
3. `tcheck.py <epub> <transcripts>` shows whether each chapter's start and end anchors appear in the transcript, and how well
   its body matches.
4. `findboundaries.py <epub> <transcripts>` shows whether Storyteller's vote would accept each chapter.
5. Fix the EPUB, run steps 3–4 again until every chapter passes, then **upload the result to your Storyteller server under a new file name**, attach it and
   re-create the read-along.

`report.json` also gives each chapter's `transcriptionOffset` and `transcriptionContext`. That's how you spot a chapter placed
in the wrong spot that never shows up as `not-found`.

`footnotes_inline.py` and the `jobs` in `alignment_edition.py` are written for specific publishers' markup (calibre classes,
Penguin `div.fmtx`). Treat them as worked examples and adapt the selectors to your EPUB.

## Storyteller v3 beta (the CTC aligner)

This part is provisional. It comes from one day of testing in December 2026: nine of the difficult books above, 22
runs, on `web-v3.0.0-beta.66`, each book once as its publisher's EPUB and once as the edited EPUB that fixed it on v2,
plus four books that had chapters missing on v2 and aligned on v3 from the publisher's EPUB with no editing at all.
The numbers, the setup and the open problems are in [STORYTELLER-V3.md](STORYTELLER-V3.md). v3 is still changing, so
check anything here against the version you run.

### How v3 finds a chapter

As we read the beta's source (`libraries/align`, same tag) and the maintainers' description:

1. An acoustic model turns the audio into per-frame character probabilities ("emissions"). English uses QuartzNet
   15x5; other languages fall back to MMS. This is the slow step, and it can run on another machine.
2. A rough decode of those emissions is used only to *locate* each chapter: short character n-grams shared by the
   chapter and the decode give anchor points, and outliers are thrown away.
3. Between anchors, the book's own text is aligned to the audio directly. There is no transcript to be wrong, so
   numbers, names and Whisper's repetition loops stop mattering.

The language comes from the EPUB's `dc:language`. Pages v3 recognises as front or back matter can be excluded automatically, and every book
gets an alignment report: per spine item, sentences matched, interpolated and unmatched, and how much audio was placed.

### Which v2 fixes v3 still needs

| Fix from the v2 table | Needed on v3? | What we saw |
|---|---|---|
| U+200B in numbers (`zwsp.py`) | No | Two number-dense histories aligned from the publisher's EPUB at 99.7–99.8% of the audio. v2 located no chapters in one and half the tracks in the other |
| Footnotes moved to where the narrator reads them (`footnotes_inline.py`) | **Yes** | A 57-hour history: 96.1% of the audio and 2.2 hours unplaced without it, 99.2% with it. No aligner can guess that the text is in another place |
| Strip what the narrator or the TTS skips; read what it adds | **Yes** | Same reasoning as before. This is content, not a trick |
| Hidden sentence breaks in page-long sentences (`alignment_edition.py split=True`) | Recommended | Without them the audio is mostly placed (96% and 99.7% on two novels), but a "sentence" that runs for pages is highlighted as one block, and one book left 38 minutes unplaced. With them: 99.9% on both |
| Strip endnote markers, hidden page numbers, endnotes inside the chapter file | Optional | With them left in, 99% of the audio was still placed. The unread note sentences just sit unmatched in the text (597 of them in one book) |
| U+200B in a repeated phrase (`zwsp_phrase.py`) | Does not help | The one book that needed it on v2 cannot be aligned on beta.66 at all (see below) |
| Whisper `-mc 0` | Not applicable | There is no transcript |
| `<div>` body text, running titles, tiny pages, title-page trap | Not known | Our edited EPUBs already had these fixed, and we did not test them one at a time |

An edited EPUB made for v2 still aligns on v3, so there is no need to swap files back. Every edition did as well as
or better than its publisher's original, except on the one book that aligns badly either way, where it was half a
point behind.

### New ways to fail on v3 (beta.66)

| Symptom | Cause | Fix |
|---|---|---|
| 0 sentences, every track unaligned, grade F, no warning, and the matching step is over in seconds | The EPUB's `dc:language` is wrong (ours said `fr` on an English translation), so the wrong acoustic model was used | Pass the language for that run (`v3.py align <uuid> --language en --restart full`), or fix the tag in the EPUB |
| A book that is mostly one sentence, with one short phrase repeated about 18,800 times: out of memory during sync, or almost nothing located | Not established. It is not file size alone: another novel aligned as a single 879,000-character file. Splitting the chapters into 60,000-character files stopped the crash, but only 9 of 83 tracks were placed | None found. Keep such a book on v2 |
| Several long chapters come out half matched (the first or second half of each `unmatched`), and one is `not-found` | Not established. The four half-matched chapters were on four of the book's five longest tracks (56–67 minutes), but other books with tracks that long aligned normally. v2 placed 99.9% of this book | None found. Keep such a book on v2 |
| The headline sentence percentage and the grade look poor on a book that aligned well | They count every page in the EPUB, including notes and index nobody narrates (one history: 65% and grade B with 98% of the narrated chapters' sentences matched) | Read the audio figure and the per-chapter rows instead (`v3.py report <uuid>` prints both) |

### Workflow for a difficult book (v3)

1. Align the publisher's EPUB first. It takes minutes, and on v3 most of the old tricks are not needed.
2. Read the alignment report (the book's page on the server, or `v3.py report <uuid>`). Look at three things: how much
   audio was placed, which body chapters are `not-found` or have a large part `unmatched`, and which tracks of more
   than a few minutes have nothing matched.
3. For each one, decide whether the narrator really does not read that text (fine), reads it somewhere else (move it:
   footnotes), or it should have matched (a chapter of page-long sentences: add hidden breaks).
4. Fix the EPUB, add it under a new file name and align again.

There is no transcript to capture on this path, so `tcheck.py` and `findboundaries.py` have nothing to work on, and
`audit.py` reads a file v3 does not write. They remain the tools for v2.
