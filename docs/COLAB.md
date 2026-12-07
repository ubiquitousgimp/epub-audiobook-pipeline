# Rendering on a Colab GPU (Breeze TTS 2)

Some open TTS models are too big or too slow for a Mac but fit a mid-range cloud GPU. This page covers one of them,
Breeze TTS 2, rendered on Google Colab and assembled locally by the normal pipeline. Breeze also runs on an Apple
Silicon Mac at about half the speed, with nothing leaving the machine: see [BREEZE-MAC.md](BREEZE-MAC.md). Many Google AI plans include Colab compute units,
so for some people this costs nothing extra.

Status: December 2026, two runs.

- **One chapter, as a first test.** 62 chunks of a non-fiction book; every chunk passed `verify.py`.
- **The narrator of a whole book, in one overnight session.** 2,227 chunks, 5.7 hours of audio, driven by a coding
  agent through a browser tab. All the audio came home, but not smoothly:
  [A whole book in one session](#a-whole-book-in-one-session-what-went-wrong) is the honest account.

That book is now finished. Its other 35 voices were designed and rendered on a Mac, both sets of audio went into one
cache, and the result passed its checks and aligned as a read-along: [BREEZE-MAC.md](BREEZE-MAC.md#what-the-check-finds)
has the numbers. So the render side is proven on a whole book. What is not proven is the notebook run by hand from
start to finish (its cells are the commands from the first run), and a job with more than one voice on Colab. Treat
the numbers below as two measurements, not a benchmark.

**Which route to use.** This page is the browser route: a notebook in a Colab tab, run by hand or by an agent through
Google's MCP server. It suits a chapter, a test, or a few units per sitting. For a whole book left to run unattended,
Google's [Colab CLI](https://github.com/googlecolab/google-colab-cli) looks like the better tool: it starts and stops the
machine from a terminal and moves files without a browser. So far it has only been used here to read the unit balance
(`colab usage`); no render has been run through it yet.

## How it works

Colab cannot be used as a live backend: the only way to reach its GPU from your machine is a tunnel, and tunnels are
against Colab's rules. So the GPU does one batch job and the Mac does everything else.

1. `build.py plan` splits the book into chunks as usual, with `breeze` as the backend.
2. `colab/export_jobs.py` packs the chunks that are not in the cache yet into `breeze_job.zip`.
3. The notebook renders them on the GPU and gives you `breeze_out.zip`.
4. `colab/import_chunks.py` puts the audio in the chunk cache, named by the same content hash as any other chunk.
5. `build.py assemble`, `verify.py` and `build.py book` work exactly as they do for a local backend.

Because chunks are cached by hash, a flagged chunk or an edited line means a small second job, not a new render.

## What it costs

Measured on a Colab L4 (22.5 GB), which Colab's resource panel billed at about 2.7 compute units an hour:

| | Speed | GPU memory | Start-up |
|---|---|---|---|
| Default mode | 0.25× realtime | 8 GB | none |
| Fast mode (`render_breeze.py` default) | 1.0–1.1× realtime | 13–17 GB | 1–3 min warm-up per run |

Add about 4 minutes to install the code and download the 7 GB model each time a runtime starts. At those rates a
10-hour book needs roughly 10 hours of GPU time, about 27 units. Colab bills for the time the runtime is connected, whether
or not it is rendering, so release it as soon as the download finishes.

The whole-book run matched that estimate: 5.7 hours of audio took 5.6 hours on the L4. Fast mode cannot take a chunk whose
prompt runs past about 256 tokens (14 of the 2,227 chunks, each a long passage with a long reference transcript). Those
fail with an error in `log.jsonl` and nothing else is affected; run `render_breeze.py` once more with `BREEZE_FAST=0` and it
renders only what is missing, at the slower speed.

How many units you have depends on your plan and changes over time: Google's plans page listed 200 a month for Google AI
Pro in December 2026. Colab's **Resources** panel shows your balance and the rate the current runtime is using, and that
panel is the number to trust. Rates other people reported in late 2026, for comparison:

| GPU | Units per hour (reported) |
|---|---|
| T4 (16 GB) | about 1.2 |
| L4 (22.5 GB) | about 1.9 (2.7 on the test run above) |
| A100 40 GB | about 5.4 |
| A100 80 GB | about 7.5 |
| G4 | about 10 |

The larger GPUs are not always available: a request can fail with "no capacity", and some are limited to higher plans.
If one is refused, try again later by hand. Do not script retries.

Plans without background execution need the browser tab left open for the whole render. A 10-hour render is a long time
to keep a tab alive; rendering a few units per job (`export_jobs.py <book-dir> ch01 ch02 ...`) keeps each sitting short.

## Rules that protect your Google account

A Google account matters more than an audiobook. Colab restricts accounts for the following, so do none of them:

- No ngrok, cloudflared or SSH tunnels. No Gradio or other web UIs. No serving files from the runtime.
  A model server bound to `127.0.0.1` on the runtime and called only from the same notebook is fine; some models need one.
- One runtime at a time. No scripts that retry GPU allocation in a loop.
- Text and audio only. Never put image datasets on the runtime.
- Move files by upload and download in the notebook. Do not share Drive files that hold book text or audio.
- Do not buy compute units by accident: when the month's units run out, stop.

Read Colab's own list of disallowed uses before a long job: <https://research.google.com/colaboratory/faq.html>.

## Voices: design once, then clone

Breeze can make a voice from a written description ("voice design") or copy one from a short reference clip and its exact
transcript ("voice clone"). The important finding from testing:

**A voice made from a description comes out different on every chunk.** With the same description and the same seed, two
chunks played back to back changed accent at the join. A description alone cannot narrate a book.

What works is to design a voice once and clone every chunk from that one clip:

1. Describe each voice in `<book-dir>/breeze_voices.json`, with about ten seconds of your own words as the sample:

   ```json
   {"narrator": {"design": "A middle-aged man with a warm, clear voice. Thoughtful audiobook narration at an unhurried pace.",
                 "sample": "About ten seconds of plain prose, written by you, in the register of the book."}}
   ```

2. `export_jobs.py <book-dir> --design` packs three takes of each. Render them with the notebook, listen, and keep the
   take you like as a file in the book folder. On a Mac, `breeze_design.py` makes the same takes locally and costs
   nothing. That is the better place for it: the 35 voices of the whole-book run were first designed on Colab, and
   those takes were lost when the runtime was reclaimed before they were downloaded. They were made again on the Mac.
3. Point the entry at it. `ref_text` must be exactly the words spoken in the clip:

   ```json
   {"narrator": {"ref_audio": "voices/narrator.flac", "ref_text": "About ten seconds of plain prose, written by you, in the register of the book."}}
   ```

4. Before rendering a book, clone a few consecutive chunks from each candidate and listen across the joins. In the first
   test, one reference clip cloned cleanly for a whole chapter and another introduced garbled words, pitch jumps and noise
   within a minute. Pick the voice first; render the book second. A clip that passes this holds up: the narrator chosen
   this way stayed the same voice across 2,227 chunks.

Only clone voices you have the right to use: a designed voice like the above, or your own. Do not clone a real person, a
narrator or a voice from another service without their consent. Breeze's license forbids it, and so may the law.

## Steps

```bash
# cast.json needs a breeze section; every voice name must be a key in breeze_voices.json
#   "backends": {"breeze": {"narrator": {"voice": "narrator"}, "voices": {}}}
export AUDIOBOOK_BACKEND=breeze
python pipeline/build.py books/my-book plan
python pipeline/colab/export_jobs.py books/my-book            # or name the units to render in this sitting
```

Open `pipeline/colab/breeze_colab.ipynb` in Colab (File → Upload notebook), choose **Runtime → Change runtime type → L4
GPU**, and run the cells in order: install, upload `breeze_job.zip`, render, pack, download, release.

```bash
python pipeline/colab/import_chunks.py books/my-book ~/Downloads/breeze_out.zip
python pipeline/build.py books/my-book assemble
python pipeline/verify.py books/my-book --reroll              # drops any chunk Whisper says was misread
python pipeline/colab/export_jobs.py books/my-book            # packs only what is missing; "nothing to render" means done
python pipeline/build.py books/my-book book
```

`breeze_job.zip` holds the book's text, and the notebook's copy of it lives on the runtime until you release it. Keep both
private, and delete the zip files when the book is built.

## What is worth saving

A Colab runtime is disposable: when it is released, its disk goes with it. That raises the question of what to keep.

**The notebook: nothing to gain.** Saving a notebook keeps its cells, not the machine. The cells are already in this repo,
so there is nothing to rebuild next time. If an agent drove a scratch notebook and uploaded the job through cells, those
cells hold the book's text; leave that notebook unsaved and close the tab when you are done.

**The installed model: not worth it.** Each new runtime spends about 4 minutes installing the code and downloading the
7 GB model, then 1 to 2.5 minutes warming up: roughly 0.3 compute units. Keeping the model in Google Drive does not beat
that. The download took about a minute in the test, and copying 7 GB out of Drive is usually slower.

**The finished audio: this is the part to protect.** A runtime that dies eight hours into a ten-hour render, before
anything was downloaded, takes about 22 units of work with it. Three ways to guard against that:

1. Render a few units per sitting and download each batch (`export_jobs.py <book-dir> ch01 ch02 ...`). This is how the
   scripts already work. It needs no Drive access, and the most you can lose is one sitting.
2. Download checkpoints while a background render runs. `colab/checkpoint_cell.py` is a cell that zips the chunks finished
   since its last run and hands the zip to the browser; `colab/watch_downloads.py <book-dir>` on your computer imports each
   zip as it lands. Run the cell every half hour, or better, every few compute units of work: on a faster, dearer GPU half
   an hour is a lot to lose. It needs no Drive access, but it depends on the browser: see the next section.
3. Mount Google Drive and write the audio there as it renders. Nothing is lost if the runtime dies, but the notebook must
   be granted access to your whole Drive, and the book's audio sits in Drive until you delete it. The notebook here does
   not do this.

Start with the first. The others only earn their trade-offs for whole books rendered in one go.

**Habits save more than storage does.**

- Pick the voice before a long render. Audition with short clips, not chapters.
- Queue everything for one session. Every release and reconnect costs the 0.3 units again.
- Do not leave a runtime connected while you decide something or step away: idle time is billed like rendering time.
  If the wait will be longer than the five or six minutes a fresh start takes, release it.
- Release the runtime as soon as the download has finished.

## A whole book in one session: what went wrong

The second test rendered a whole book's narrator overnight: an agent started `render_breeze.py` in the background on an
L4, polled it every five minutes, and ran the checkpoint cell every half hour. The render itself never faltered. Everything
that went wrong was in getting the audio out through a browser tab nobody was watching.

- **The browser stopped saving downloads after the fourth zip.** Chrome let four through, then showed "Download multiple
  files: Allow / Block" at the top of the tab and waited. The downloads come from the notebook's output frame, an address
  ending in `colab.googleusercontent.com` that is different in every session, so allowing automatic downloads for
  `colab.research.google.com` beforehand does not cover it. Only a person can click that prompt. Seven checkpoints queued
  up behind it for eight hours.
- **Asking again made it worse.** Each retry queued another copy of the same zip: 29 downloads for 7 files.
- **One large cell output cut the agent off.** The MCP server closes its link to the notebook if a cell prints more than
  1 MiB, and the notebook did not reconnect on its own. Keep every cell's output short. A few hundred kilobytes is fine.
- **Colab reclaimed the machine as idle.** With no cells being run from the browser, a `nohup` job does not count as
  activity. The runtime was gone a few hours after the last cell ran, along with a second small job that had not been
  checkpointed.
- **Nothing that had been checkpointed was lost.** Chrome had already fetched every queued zip. When the prompt was
  answered in the morning, all of them were saved, after the runtime was gone. The loss was about half an hour of GPU work.

What to do differently, if you run a long job this way:

- Be at the computer for the first several checkpoints, and click Allow when the prompt appears. Or add `[*.]googleusercontent.com` under Chrome's
  Settings → Privacy and security → Site settings → Automatic downloads before you start; that pattern is what the prompt
  asks about, but it was not tried on this run.
- Keep the computer awake and the screen unlocked, so you can see the tab.
- Ask for each zip once. If one does not arrive, look at the tab before doing anything else.
- Take the last checkpoint and release the runtime as soon as the render ends. Do not leave it for the morning.
- Note your unit balance before and after. Units also expire 90 days after purchase, so a drop is not always usage.

Or do not run long jobs this way: render a few units per sitting, or use the CLI. Splitting the book also worked well:
the narrator, who has most of the lines, on Colab, and the cast and every later fix on a Mac
([BREEZE-MAC.md](BREEZE-MAC.md#mixing-colab-and-the-mac-in-one-book)).

## Driving it from a coding agent

Google publishes an MCP server, [`googlecolab/colab-mcp`](https://github.com/googlecolab/colab-mcp), that lets an agent
such as Claude Code add and run cells in a notebook open in your browser. It cannot pick the GPU; you do that yourself.
Pin a commit instead of tracking `main`, and install only from the `googlecolab` organisation: lookalike repositories
exist.

```bash
claude mcp add --scope user colab-mcp -- uvx "git+https://github.com/googlecolab/colab-mcp@<commit-sha>"
```

Long renders should be started in the background on the runtime (`nohup ... &`) and polled with short cells, because a
cell that runs for an hour will outlast the tool call that started it. Keep each cell's output well under 1 MiB, or the
server drops the notebook (see above). An agent cannot answer the browser's own prompts, such as the one for multiple
downloads.

Google also publishes the [Colab CLI](https://github.com/googlecolab/google-colab-cli) (`pip install google-colab-cli`),
which can start a GPU runtime (`colab new --gpu L4`), run a script on it, download files and stop it, all from a terminal.
For an agent, or for any unattended job, that removes the browser from the picture. It signs in to your Google account
once, in a browser, with a code you paste into the terminal. `colab usage` (balance and current rate) and
`colab sessions` have been used here; a render has not been run through it yet. Do not use its `colab ssh` command:
the rule against SSH into a runtime applies whichever tool opens the connection.

## Known limits

- English and Chinese only.
- Delivery tags (`[whispers]`, per-paragraph moods) are exported as Breeze "voice direction" instructions (the same
  reference clip, plus the tag as an instruction, cfg 4). That works on the Mac route; a tagged job has not been rendered
  on Colab yet, and neither has a job with more than one voice. `export_jobs.py <book-dir> --skip-uncast` packs the
  chunks whose voice already has a reference clip and leaves the rest for a later job, so a narrator can be rendered
  before the rest of the cast is chosen. The whole-book run was done that way.
- Text in parentheses can be read as a vocal event: Breeze treats `(sigh)` and `(laugh)` as sounds. Ordinary
  parenthetical asides were read correctly in the test, but check them with `verify.py`.
- No model card measures how well accents hold. A regional accent that survives ten seconds may still soften over an hour.

## Other models

Breeze was the first to be tried because it fits an L4 and runs from a plain script. These were researched in December
2026 and **have not been run in this pipeline**. Each would follow the same export, render, import pattern with its own
render script. Arena scores are Elo from the Artificial Analysis text-to-speech arena, which rates short clips; nothing
published measures how a voice holds up over hours.

| Model | Arena Elo | Size and memory | Needs | Notes | License |
|---|---|---|---|---|---|
| ElevenLabs v4 (paid, for reference) | 1339 | | | | |
| [Fish Audio Drama 3](https://huggingface.co/fishaudio/drama-3) | 1281 | 35B mixture of experts, about 3B active. A 4-bit build was reported to peak near 58 GB | A100 80 GB or G4 | Built for long multi-speaker work: speaker tags, inline tags such as `[sighs]`, cloning from a clip plus transcript. Runs as a server on `127.0.0.1` inside the runtime | Fish Audio's own licenses (the full and 4-bit builds carry different ones): read them before use |
| [Breeze TTS 2](https://huggingface.co/BreezeBlue/Breeze-TTS-2) | 1229 | 3B, 8–13 GB | L4 | This page. Also runs on a Mac through MLX: [BREEZE-MAC.md](BREEZE-MAC.md) | Non-commercial, including the audio |
| Kokoro (this pipeline's default) | 1060 | | a Mac | | Apache-2.0 |
| Qwen3-TTS (this pipeline) | 932 | | a Mac | | Apache-2.0 |

Smaller fallbacks: [VoxCPM2](https://huggingface.co/openbmb/VoxCPM2) (2B, Apache-2.0, a pip API; its card warns about very
long input), [Ming-3.0-tts](https://huggingface.co/inclusionAI/Ming-3.0-tts-tiny) (0.5B, MIT, weaker English) and
[Higgs TTS 3](https://huggingface.co/bosonai/higgs-tts-3-4b) (4B, emotion tags, mixed reports).

## Sources

- Arena: <https://artificialanalysis.ai/text-to-speech/leaderboard> (also `/open-weights` and `/controlled-voice`)
- Colab in Google AI plans: <https://developers.googleblog.com/en/colab-is-now-part-of-your-google-ai-plan/>
- Colab MCP server: <https://developers.googleblog.com/en/announcing-the-colab-mcp-server-connect-any-ai-agent-to-google-colab/>
- Colab CLI: <https://github.com/googlecolab/google-colab-cli>
- Colab's disallowed uses: <https://research.google.com/colaboratory/faq.html>
- Colab GPU capacity reports: <https://github.com/googlecolab/colabtools/issues/6014>

## License

The pipeline code is MIT. Breeze TTS 2's weights, and the audio made with them, are covered by the BreezeBlue Research
and Non-Commercial License: private listening copies are fine, anything commercial is not. Read it at
<https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE>.
