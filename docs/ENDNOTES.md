# Adding a book's endnotes to an existing audiobook

Many commercial audiobooks skip the endnotes. This splices them into your own copy, for your own listening, each read
right after the sentence it belongs to, and builds a matching read-along EPUB. Scripts are in `pipeline/augment/`.

Rules used: every note is read right after the sentence it belongs to. News/web sources and papers: authors + title
(3+ authors = first author et al.); asides: the prose in full; bare URLs with no title: skipped. Notes voice: Kokoro af_heart.

1. Align the purchased audiobook against the ebook first (Storyteller). The read-along EPUB Storyteller exports
   holds every sentence as `<span id="chapterN-sK">` + SMIL clipBegin/clipEnd on tracks 00001-000NN, and track NN =
   m4b chapter NN, so absolute time = m4b chapter NN start + clipEnd.
2. Parse the Notes section (lead phrase in <b>, or "phrase: " when the bold is missing; strip print page numbers).
3. Classify + write spoken text: three agents in parallel (rules above) -> {i: {kind, spoken}}.
4. `locate.py` finds each lead phrase's sentence (punctuation-free word match, first-words fallback);
   `refine.py` snaps each insertion to the quietest 60 ms within ±0.45 s.
5. `render.py` renders notes with Kokoro; `splice.py` streams the original m4b, inserts loudness-matched clips
   (narrator active RMS) with 0.35 s / 0.45 s pads; chapters shifted by inserted time; muxed with cover + tags.
6. `notes_epub.py` adds `<a epub:type="noteref">` at each sentence end + same-file `<aside epub:type="footnote">`
   whose text is EXACTLY the spoken text (Storyteller inlines it for alignment; readers show it as a pop-up).
7. Spot-check random insertions with whisper; put the m4b and the EPUB side by side in your own library.

Steps 2 and 3 and the final mux in step 5 depend on the book and have no script here. The scripts share one work folder:
`locate.py` reads `notes.json` (a list of notes, each with `chap`, the chapter heading, and `lead`, the lead phrase) and
writes `locations.json`; `refine.py` adds a `cut` time to each entry. `render.py`, `splice.py` and `notes_epub.py` read
`plan.json`: the located entries keyed by note number, each with the `spoken` text from step 3 added. `splice.py` writes
`augmented_audio.m4a` plus `added.json` (each cut time and the seconds inserted there), which is what you need to shift the
chapter marks.

## Variant: the EPUB already has same-file footnotes
When the EPUB already has `<a epub:type="noteref">` + same-file `<div epub:type="footnote">`, skip steps 2 and 4:
take the read-along span before each noteref as the anchor (SMIL clipEnd = cut time).
**Check which footnotes the narrator already reads**: Storyteller inlines footnote text and gives every span a clip, so
timing alone proves nothing. Score each note's word 4-grams against the whisper transcripts captured while Storyteller processes the book:
in one test the narrator read 14 asides (score ≥0.5) and skipped the citations and some short asides. Voice only the skipped ones, then rewrite just those footnote texts to the spoken text. Mux note: mapping the
original's mjpeg stream with `-map_chapters` corrupts the first chapters — mux audio+chapters first, then add `cover.jpg`.
