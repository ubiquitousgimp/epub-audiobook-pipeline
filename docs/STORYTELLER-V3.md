# Storyteller v3 beta and the CTC aligner: what we tested

Storyteller v3 replaces the Whisper transcript with CTC forced alignment. This page records one day of testing it
(10 December 2026, `web-v3.0.0-beta.66`) against the books that were hardest to align on v2, how the test was set up so
you can repeat it, and what did not work. What it means for preparing an EPUB is in
[STORYTELLER-ALIGNMENT.md](STORYTELLER-ALIGNMENT.md#storyteller-v3-beta-the-ctc-aligner).

Everything here is from one setup and one beta. v3 has no documentation yet and changes often, so treat the details as
a snapshot.

**Before you upgrade:** the maintainers describe moving a v2 server to v3 as one-way. We tested on a second, separate
v3 instance with its own data folder, with the library mounted read-only and books added as copies, and left the v2
server alone. Two of the thirteen books align worse on v3 or not at all, so we are keeping v2 for now, although v3
also repaired five books that turned out to be partly unsynced on v2.

## Setup

| | v2 (the baseline) | v3 (the test) |
|---|---|---|
| Version | `web-v2.14.23` | `web-v3.0.0-beta.66`, fresh data folder |
| Aligner | whisper.cpp large-v3-turbo, then text matching | CTC, QuartzNet 15x5, sentence granularity, auto-exclude on |
| Heavy step runs on | an M3 Pro Mac (Whisper server) | the same Mac (`ghost-story serve`, MLX on the GPU) |
| Everything else runs on | a small Intel NAS, in Docker | the same NAS; container limited to 4 CPUs and 8 GB |
| Files | | the same EPUB and audio files as the v2 run |

## Results

Books are described, not named. "Edited EPUB" means the alignment edition that fixed the book on v2. Sentence counts
are over the spine items that were located; v3 also times some sentences by interpolation, shown after the plus sign.

| Book | Audio | v2 sentences | v3 sentences | v2 audio placed | v3 audio placed | v3 time |
|---|---|---|---|---|---|---|
| A. TTS audiobook, nonfiction | 12.2 h | 5,772 / 5,989 | 5,861 + 99 | 99.2% | 99.8% | 3.2 min |
| B. Number-dense history, edited EPUB | 30.3 h | 11,901 / 12,157 | 11,926 + 130 | 99.9% | 99.8% | 6.4 min |
| B. Publisher's EPUB | 30.3 h | no chapter located | 10,353 + 167 / 10,630 | 0% | 99.8% | 6.0 min |
| C. 57-hour history, footnotes moved inline | 56.9 h | 23,858 / 24,861 | 24,200 + 259 | 98.4% | 99.2% | 14.3 min |
| C. Publisher's EPUB | 56.9 h | 12 of 51 tracks | 21,949 + 1,015 / 24,330 | | 96.1% | 16.0 min |
| D. TTS audiobook, edited EPUB (endnotes stripped) | 6.9 h | 2,888 / 2,922 | 2,901 + 9 | 100% | 100% | 1.4 min |
| D. Publisher's EPUB (endnotes inside each chapter) | 6.9 h | introduction and chapters not aligned | 2,825 + 116 / 3,519 | | 99% | 1.8 min |
| E. Number-dense history, edited EPUB | 22.0 h | 9,271 / 9,456 | 9,309 + 118 | 99.8% | 99.8% | 4.7 min |
| E. Publisher's EPUB | 22.0 h | half the tracks unaligned | 8,436 + 253 / 8,891 | | 99.7% | 4.8 min |
| F. Novel in one 879,000-character file, hidden breaks | 15.6 h | 4,126 / 4,156 | 4,152 + 4 | 99.8% | 99.9% | 3.8 min |
| F. Publisher's EPUB (735 "sentences") | 15.6 h | 146 / 735 | 734 + 1 / 735 | | 96% | 3.5 min |
| I. Novel with page-long sentences, hidden breaks | 12.0 h | 2,373 / 2,551 in 9 chapters; one chapter of 507 sentences not found | 2,849 + 163 / 3,018 | 82% | 99.9% | 2.4 min |
| I. Publisher's EPUB | 12.0 h | 434 / 663 | 454 + 160 / 620 | | 99.7% | 2.4 min |
| **G. Biography, edited EPUB** | 26.5 h | 13,543 / 13,605 | **12,182 + 42** | 99.9% | **89.4%** | 5.9 min |
| **G. Publisher's EPUB** | 26.5 h | about 10 hours unaligned | 12,351 + 39 / 13,175 | | 90% | 5.6 min |
| **H. Novel that is mostly one sentence** | 45.6 h | 20,878 / 21,064 (edited EPUB) | **out of memory** | 99.7% | | |

- On the same EPUB, v3 matched or beat v2 on seven of these nine books, and was worse on two (G and H).
- v3 times are for the whole job. For book C: splitting the audio 64 s, the acoustic pass on the Mac 246 s (upload
  included), matching on the NAS 546 s. The Mac got through roughly 100 minutes of audio every 8 to 12 seconds.
- For comparison, v2's Whisper pass on book A took 28 minutes on the same Mac. We could not separate the bigger books'
  Whisper times from the batches they ran in; at the same rate they would be about 70 and 130 minutes for B and C.
- Blank v2 cells for audio are runs we recorded only as counts at the time.

### Four more: books that were quietly broken on v2

A re-check of the v2 library against each audiobook's real length (see the note on `audit.py` in the guide) turned up
books with whole chapters unplaced that nobody had edited, because they had looked fine. The four worst were run on v3
with the publisher's EPUB, untouched. Book I in the table above was the fifth.

| Book | Audio | v2 sentences, in the chapters it located | v2 audio aligned | v3 sentences | v3 audio placed | v3 time |
|---|---|---|---|---|---|---|
| J. History told in short dated entries | 14.2 h | 3,861 / 3,885 in 3 items; 9 of 21 tracks unaligned | 52.2% | 7,469 + 35 / 7,513 in 5 items | 99.9% | 2.8 min |
| K. TTS audiobook, history | 9.7 h | 2,257 / 3,134; 3 of 21 tracks unaligned | 58.4% | 3,461 + 66 / 3,539 | 99.9% | 2.1 min |
| L. 19th-century novel in translation | 22.5 h | 13,981 / 15,619; 4 of 43 tracks unaligned | 91.6% | 15,372 + 625 / 16,031 | 99.9% | 5.4 min |
| M. Novel in long unbroken paragraphs | 10.7 h | 5,372 / 5,711; 3 of 15 tracks unaligned | 91.7% | 5,557 + 147 / 5,715 | 97.2% | 2.2 min |

- v3 placed chapters that v2 never located: two in book J (3,628 sentences, 406 minutes of audio), one in K (405
  sentences, 74 minutes) and one in L (461 sentences, 33 minutes).
- Book M's remaining 18 minutes are spread thinly: no track has more than 2 minutes unplaced.
- We did not find out why v2 lost those chapters. On v3 there was nothing to fix.

Across all thirteen books: eleven as good or better on v3, two worse.

## Running the acoustic pass on a Mac

The acoustic pass is the only heavy step, and the v3 server can send it to another machine. On our NAS's own CPU (an
older laptop-class chip that runs hot) it held four cores at the thermal limit for the whole job; on the Mac's GPU it is quiet and takes a minute or two per book.

On the Mac (Apple Silicon; needs Node):

```bash
# make a key once, keep it in a secret manager, and export it only for this command
GHOST_STORY_API_KEY="$YOUR_KEY" npx -y @storyteller/ghost-story@0.3.5 serve --host <the Mac's private address> --port 8766
```

- The package was renamed: it is now `@storyteller/ghost-story` (it was `@storyteller-platform/ghost-story`).
- The log should say `Services: emissions` and `Device: mlx`. A request without the key should get a 401.
- Bind it to a private address (a VPN or LAN address that only the server can reach), not `0.0.0.0`, and do not expose
  the port to the internet. Do not put the key in a script or a file in this repo.
- Wrap it in `caffeinate -i` if the Mac should stay awake while a queue runs.

On the server, set the aligner to CTC with a remote engine. The settings keys are `aligner: "ctc"`,
`ctcEngine: "ctc-server"`, `ctcServerUrl` and `ctcServerApiKey` (settings page, or `PUT /api/v2/settings`).
`POST /api/v2/server/ctc-server` with `{"url": …, "apiKey": …}` tests the connection and lists the devices the Mac
offers; ours answered `mlx, webgpu, cpu`. We passed `ctcDevice: "mlx"` with every run (`v3.py align --device mlx`) and
did not test what the server picks when left to itself.

## Driving v3 from a script

[`storyteller/v3.py`](../storyteller/v3.py) wraps the calls we used. It needs the server's address and an API token in
the environment (`STORYTELLER_URL`, `STORYTELLER_TOKEN`). Tokens are made under Settings, then the gear icon
("Preferences"), then "Devices & tokens"; we used a full-access token.

```bash
python storyteller/v3.py add "/audiobooks/My Book/My Book.m4b" "/ebooks/My Book.epub"   # paths as the server sees them
python storyteller/v3.py align <uuid> --device mlx
python storyteller/v3.py jobs
python storyteller/v3.py report <uuid>
```

The endpoints behind it, all under `/api/v2` with `Authorization: Bearer <token>`:

| Call | What it does |
|---|---|
| `POST /books` `{"paths": [...], "importMode": "copy"}` | Add a book from files the server can read. `importMode` is `reference`, `copy`, `move` or `hardlink` |
| `POST /books/<uuid>/replace-asset` `{"format": "ebook", "path": ..., "importMode": "copy"}` | Attach or replace the ebook |
| `POST /books/<uuid>/process` `{"config": {...}}` | Queue an alignment. `?restart=full` starts over. `config` overrides settings for this run, for example `language` or `ctcDevice` |
| `DELETE /books/<uuid>/process` | Cancel |
| `GET /jobs` | Status, stage, time per stage, grade, sentence and audio coverage |
| `GET /books/<uuid>/alignment-report` | Per spine item and per track: what matched, what was interpolated, what was left over |
| `GET`/`PUT /settings`, `GET /server/capabilities` | Server settings; which CTC devices the server itself has |

## Problems on beta.66

These are what we saw, with enough detail to check whether your version still does it. None of the causes is
established.

**1. A book that aligns well on v2 aligns worse on v3 (book G).** 26.5 hours in 51 tracks, one spine item per chapter.
v3 placed 89.4% of the audio (169 minutes unplaced, grade D); v2 placed 99.9%. Four chapters are about half
`unmatched`, and in each the unmatched half belongs to the same track as the matched half, so it is not a chapter
crossing a track boundary. A fifth chapter (287 sentences) is `not-found`, and its 34-minute track is left wholly
unplaced. The four half-matched chapters sit on four of the book's five longest tracks (56 to 67 minutes), but book C
has tracks that long and aligned normally. The matched spans in those chapters score 97 to 98. The publisher's EPUB
gives the same picture.

**2. Out of memory, then no alignment (book H).** 430,000 words, most of them one continuous sentence in which one
three-word phrase recurs about 18,800 times, with short sections of ordinary prose between; 45.6 hours in 83 tracks.
The acoustic pass completes. Matching then stops at the first body chapter (244,000 characters) with
`Worker terminated due to reaching memory limit: JS heap out of memory`, after 28 seconds by default and 76 seconds
with `NODE_OPTIONS=--max-old-space-size=3900`. The publisher's EPUB and an edited one fail the same way. Size alone is
not the trigger, since book F is a single file more than three times that size. With every spine file split to at most 60,000
characters (text unchanged) there is no crash, but only the ordinary-prose sections are located: 9 items aligned, 58
`not-found`, 8 or 9 of 83 tracks placed, about 3% of the audio.

**3. Adding the ebook and the audio in one request drops the ebook.** `POST /books` with both paths returned 200 and
a book with its audio and `"ebook": null`. The server log shows `UNIQUE constraint failed: book.uuid`, then
`Failed to create book for <the EPUB>`. The EPUB was EPUB 2. We saw it on the only request we sent that way; adding the
audio first and attaching the ebook with `replace-asset` then worked for every book.

Smaller things:

- A wrong `dc:language` gives a silent 0% (see the guide). The run's config in the alignment report shows which language
  was used.
- The headline sentence percentage and the grade count unnarrated back matter.
- A file copied from macOS to a Linux server keeps accented letters in decomposed form, and a path typed with the
  composed form is "not found". `v3.py add` retries with the other form.
- The test instance grew by roughly the size of every audiobook added, because we imported as copies.

## Not tested

A full-cast dramatisation, `linear="no"` spine items, word-level granularity, the MMS model and languages other than
English, v3's own Whisper-based aligner, and whether the mobile apps and third-party readers work against a v3 server.
