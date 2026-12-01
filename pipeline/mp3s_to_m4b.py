#!/usr/bin/env python3
"""Join a folder of per-chapter audio files (MP3/M4A/FLAC…) into one chaptered .m4b.
Order = ID3 track number, else filename. Chapter titles = ID3 title, else filename. Tags and cover
come from the files (or --cover / --title / --author overrides).  AAC 96k, Apple m4af brand.
Usage: mp3s_to_m4b.py <folder> <out.m4b> [--cover img] [--title T] [--author A] [--bitrate 96k] [--year Y]"""
import argparse, json, re, subprocess, sys, tempfile
from pathlib import Path

def probe(p):
    j = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration:format_tags", "-of", "json", str(p)]))
    tags = {k.lower(): v for k, v in j["format"].get("tags", {}).items()}
    return float(j["format"]["duration"]), tags

ap = argparse.ArgumentParser(); ap.add_argument("folder"); ap.add_argument("out"); ap.add_argument("--cover"); ap.add_argument("--title"); ap.add_argument("--author")
ap.add_argument("--bitrate", default="96k"); ap.add_argument("--year"); ap.add_argument("--genre", default="Nonfiction"); ap.add_argument("--comment", default="")
a = ap.parse_args()
folder, out = Path(a.folder), Path(a.out)
files = [f for f in folder.iterdir() if f.suffix.lower() in (".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus")]
items = []
for f in files:
    d, t = probe(f)
    tn = re.match(r"\d+", t.get("track", "") or "") or re.match(r"\d+", f.name)
    items.append((int(tn.group()) if tn else 10**6, f.name, f, d, t))
items.sort(key=lambda x: (x[0], x[1]))
first_tags = items[0][4]
title = a.title or first_tags.get("album") or folder.name
author = a.author or first_tags.get("album_artist") or first_tags.get("artist") or ""
year = a.year or (first_tags.get("date") or "")[:4]
with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    (td / "list.txt").write_text("".join("file '" + str(f).replace("'", "'\\''") + "'\n" for _, _, f, _, _ in items))
    meta = [";FFMETADATA1", f"title={title}", f"artist={author}", f"album_artist={author}", f"album={title}", f"date={year}", f"genre={a.genre}", f"comment={a.comment}", "media_type=2", ""]
    t = 0.0
    for _, name, f, d, tags in items:
        ch = tags.get("title") or re.sub(r"^\d+[_ -]*", "", f.stem).replace("_", " ")
        meta += ["[CHAPTER]", "TIMEBASE=1/1000", f"START={int(t*1000)}", f"END={int((t+d)*1000)}", f"title={ch}", ""]; t += d
    (td / "chapters.txt").write_text("\n".join(meta))
    cover = a.cover
    if not cover:   # try the embedded picture of the first file, else any jpg/png in the folder
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(items[0][2]), "-an", "-c:v", "copy", str(td / "cover.jpg")], check=True); cover = str(td / "cover.jpg")
        except subprocess.CalledProcessError:
            imgs = [f for f in folder.iterdir() if f.suffix.lower() in (".jpg", ".jpeg", ".png")]; cover = str(imgs[0]) if imgs else None
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(td / "list.txt"), "-i", str(td / "chapters.txt")]
    if cover: cmd += ["-i", cover]
    cmd += ["-map", "0:a", "-map_metadata", "1", "-c:a", "aac", "-b:a", a.bitrate]
    if cover: cmd += ["-map", "2:v", "-c:v", "copy", "-disposition:v", "attached_pic"]
    cmd += ["-movflags", "+faststart", "-f", "ipod", str(out)]
    subprocess.run(cmd, check=True)
print(f"{out}: {t/3600:.2f} h, {len(items)} chapters, {out.stat().st_size/1e6:.0f} MB, title={title!r}, author={author!r}")
for i, (_, _, f, d, tags) in enumerate(items[:4]): print(f"  {i+1:2d}. {tags.get('title')}  ({d/60:.1f} min)")
