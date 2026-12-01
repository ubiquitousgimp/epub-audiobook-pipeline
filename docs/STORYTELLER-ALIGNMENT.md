# Making read-alongs align in Storyteller

[Storyteller](https://storyteller-platform.dev/) aligns an EPUB with its audiobook and writes EPUB 3 media overlays. Most books
align at 96–100% with no help. This page covers the books that don't, and why. It's based on fixing about a dozen such books
(57-hour histories, one-sentence novels, footnote-heavy nonfiction), all of which ended up at 98.4–100%.

The tools are in [`storyteller/`](../storyteller). Everything below was checked against Storyteller's source
(`libraries/align/src/align/{align,search,slugify}.ts`, tag `web-v2.14.23`, MIT-licensed).

## How Storyteller finds a chapter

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

## Failure causes and fixes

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

## Workflow for a difficult book

1. Queue it once and **copy `assets/<Book>/transcriptions/*.json` while it processes**. Storyteller deletes them when it's done.
2. `audit.py <assets>` lists every read-along by aligned-audio % and `not-found` chapters (from `.storyteller/report.json`).
3. `tcheck.py <epub> <transcripts>` shows whether each chapter's start and end anchors appear in the transcript, and how well
   its body matches.
4. `findboundaries.py <epub> <transcripts>` shows whether Storyteller's vote would accept each chapter.
5. Fix the EPUB, run steps 3–4 again until every chapter passes, then **upload the result to your Storyteller server under a new file name**, attach it and
   re-create the read-along.

`report.json` also gives each chapter's `transcriptionOffset` and `transcriptionContext`. That's how you spot a chapter placed
in the wrong spot that never shows up as `not-found`.

`footnotes_inline.py` and the `jobs` in `alignment_edition.py` are written for specific publishers' markup (calibre classes,
Penguin `div.fmtx`). Treat them as worked examples and adapt the selectors to your EPUB.
