# Rendering on a Colab GPU (Breeze TTS 2)

Some open TTS models are too big for a Mac but fit a mid-range cloud GPU. This page covers one of them, Breeze TTS 2,
rendered on Google Colab and assembled locally by the normal pipeline. Many Google AI plans include Colab compute units,
so for some people this costs nothing extra.

Status: tested once, in December 2026, on one 12-minute chapter (62 chunks) of a non-fiction book. Every chunk passed
`verify.py`. The notebook's cells are the commands from that run, but the notebook has not yet been run start to finish by
hand. Treat the numbers below as one measurement, not a benchmark.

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
| Fast mode (`render_breeze.py` default) | 1.0–1.1× realtime | 13 GB | 1–2.5 min warm-up per run |

Add about 4 minutes to install the code and download the 7 GB model each time a runtime starts. At those rates a
10-hour book needs roughly 10 hours of GPU time, about 27 units. Colab bills for the time the runtime is connected, whether
or not it is rendering, so release it as soon as the download finishes.

Plans without background execution need the browser tab left open for the whole render. A 10-hour render is a long time
to keep a tab alive; rendering a few units per job (`export_jobs.py <book-dir> ch01 ch02 ...`) keeps each sitting short.

## Rules that protect your Google account

A Google account matters more than an audiobook. Colab restricts accounts for the following, so do none of them:

- No ngrok, cloudflared or SSH tunnels. No Gradio or other web UIs. No serving files from the runtime.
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
   take you like as a file in the book folder.
3. Point the entry at it. `ref_text` must be exactly the words spoken in the clip:

   ```json
   {"narrator": {"ref_audio": "voices/narrator.flac", "ref_text": "About ten seconds of plain prose, written by you, in the register of the book."}}
   ```

4. Before rendering a book, clone a few consecutive chunks from each candidate and listen across the joins. In the test,
   one reference clip cloned cleanly for a whole chapter and another introduced garbled words, pitch jumps and noise within
   a minute. Pick the voice first; render the book second.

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

## Driving it from a coding agent

Google publishes an MCP server, [`googlecolab/colab-mcp`](https://github.com/googlecolab/colab-mcp), that lets an agent
such as Claude Code add and run cells in a notebook open in your browser. It cannot pick the GPU; you do that yourself.
Pin a commit instead of tracking `main`, and install only from the `googlecolab` organisation: lookalike repositories
exist.

```bash
claude mcp add --scope user colab-mcp -- uvx "git+https://github.com/googlecolab/colab-mcp@<commit-sha>"
```

Long renders should be started in the background on the runtime (`nohup ... &`) and polled with short cells, because a
cell that runs for an hour will outlast the tool call that started it.

## Known limits

- English and Chinese only.
- Delivery tags (`[whispers]`, per-paragraph moods) are not passed to Breeze yet. Its "voice direction" mode takes a
  written instruction alongside the reference clip, so the mapping is possible; it has not been tested.
- Text in parentheses can be read as a vocal event: Breeze treats `(sigh)` and `(laugh)` as sounds. Ordinary
  parenthetical asides were read correctly in the test, but check them with `verify.py`.
- No model card measures how well accents hold. A regional accent that survives ten seconds may still soften over an hour.
- Other models that need more than an L4 (for example a 35B model that wants an 80 GB GPU) would follow the same
  export, render, import pattern with their own render script. None has been tried.

## License

The pipeline code is MIT. Breeze TTS 2's weights, and the audio made with them, are covered by the BreezeBlue Research
and Non-Commercial License: private listening copies are fine, anything commercial is not. Read it at
<https://huggingface.co/BreezeBlue/Breeze-TTS-2/blob/main/LICENSE>.
