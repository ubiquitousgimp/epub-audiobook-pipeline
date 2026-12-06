# Checkpoint cell for a long render that runs in the background on the runtime (nohup render_breeze.py ... &).
# Paste this into a notebook cell and run it every so often (every half hour, or every few compute units of work).
# Each run zips the chunks finished since the last run (lossless FLAC) into /content/breeze_ckpt_NNN.zip and hands
# that zip to the browser to download. On your computer, watch_downloads.py imports each zip as it lands.
#
# The first few downloads from a notebook go through silently; after that the browser asks "Download multiple files:
# Allow / Block" at the top of the tab, and nothing more is saved until someone clicks Allow. The files it has already
# fetched are saved the moment that happens, even if the runtime is gone by then. See docs/COLAB.md.
#
# A zip is asked for once. If one does not arrive, do not queue it again in a loop: look at the tab first.
import pathlib, subprocess, zipfile
job = pathlib.Path("/content/job"); sp = job / "shipped.txt"
shipped = set(sp.read_text().split("\n")) if sp.exists() else set()
new = [p for p in sorted(job.glob("out/*/*.wav")) if not p.name.endswith(".part.wav") and str(p.relative_to(job)) not in shipped]
if not new:
    print("ckpt: nothing new")
else:
    n = len(list(pathlib.Path("/content").glob("breeze_ckpt_*.zip"))) + 1
    z = pathlib.Path(f"/content/breeze_ckpt_{n:03d}.zip")
    for p in new:
        f = p.with_suffix(".flac")
        if not f.exists(): subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(p), "-c:a", "flac", str(f)], check=True)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_STORED) as zf:
        for p in new: zf.write(p.with_suffix(".flac"), str(p.relative_to(job).with_suffix(".flac")))
    sp.write_text("\n".join(sorted(shipped | {str(p.relative_to(job)) for p in new})))
    print("ckpt:", z.name, len(new), "files", z.stat().st_size, "bytes")      # one short line: keep cell output small
    from google.colab import files
    files.download(str(z))
