#!/usr/bin/env python3
"""PDF (text layer, academic/trade layout) -> clean EPUB 3 for Storyteller and the audiobook pipeline.
Built for one publisher's essay-collection layout, and driven by regexes you can adjust at the top:
leaves out the page furniture that should not be read aloud on every page (running heads and feet, per-page download
notices, the edition/editor/copyright line under each chapter opening), parses the table of contents for
parts/chapters/authors, re-flows lines into paragraphs (dictionary-checked de-hyphenation), keeps subheads
and epigraphs, drops endnotes, footnote markers and the index.
Usage: pdf2epub.py <pdf> <out.epub> --title T --author A [--subtitle S] [--year Y] [--toc-pages 6-9] [--body-start 15] [--intro-page 16]
The three page options are PDF page numbers; their defaults suit the book this was written for, so check them against yours.
Needs poppler (pdftotext, pdftoppm)."""
import argparse, re, subprocess, zipfile, html, uuid
from pathlib import Path

PAGE_NOTICE = re.compile(r"Downloaded from https?://")    # a notice line repeated on every page; not part of the text to narrate
RUNHEAD = re.compile(r"^\s*(\d{1,3}|[ivxl]{1,6})\s{2,}\S|^\s*\S.*\s{2,}(\d{1,3}|[ivxl]{1,6})\s*$|^\s*(\d{1,3}|[ivxl]{1,6})\s*$")
FIRSTPAGE_FOOT = re.compile(r"^(.{3,120}, \w+ Edition\.|Edited by .*\.|© \d{4} .*)$")   # "<Title>: <Subtitle>, First Edition." / editor / copyright line under each chapter opening
NOTES = re.compile(r"^\s*Notes\s*$")
TOC_PART = re.compile(r"^\s*Part\s+([IVX]+)\s+(.+?)\s{2,}(\d+)\s*$")
TOC_CH = re.compile(r"^\s*(\d{1,2})\s+(.+?)(?:\s{2,}(\d+))?\s*$")
TOC_CONT = re.compile(r"^\s{3,}(.+?)(?:\s{2,}(\d+))?\s*$")
FOOTNOTE_MARK = re.compile(r"(?<=[A-Za-z.,;:!?”’)])(\d{1,2})(?=[\s,.;:”’)]|$)")
WORDS = set(w.strip().lower() for w in open("/usr/share/dict/words")) if Path("/usr/share/dict/words").exists() else set()

def page_lines(page):
    out = [re.sub(r"-\u00ad\s*", "-", l).rstrip() for l in page.split("\n") if not PAGE_NOTICE.search(l)]   # "post-\xad     human" -> "post-human"
    while out and not out[0].strip(): out.pop(0)
    while out and not out[-1].strip(): out.pop()
    # running head / foot: first or last non-empty line that is a page number with or without a title
    for idx in (0, -1):
        if out and (RUNHEAD.match(out[idx]) or (idx == 0 and re.fullmatch(r"[A-Z0-9’'?,:;.\- ]{8,}", out[idx].strip()) and len(out[idx].split()) >= 3)): out.pop(idx)   # "24  Author Name", "CHAPTER TITLE IN CAPITALS  109"
    out = [l for l in out if not FIRSTPAGE_FOOT.match(l.strip())]
    return out

def parse_toc(pages, first, last):
    """Returns [(kind, number, title, author, page)] kind in part/chapter/front."""
    entries, cur = [], None
    for p in pages[first - 1:last]:
        for l in page_lines(p):
            if not l.strip() or re.match(r"^\s*Contents\s*$", l): continue
            m = TOC_PART.match(l)
            if m: cur = None; entries.append(["part", m.group(1), m.group(2).strip(), "", int(m.group(3))]); continue
            m = TOC_CH.match(l)
            if m and (not cur or cur[4]):
                cur = ["chapter", m.group(1), m.group(2).strip(), "", int(m.group(3)) if m.group(3) else 0]; entries.append(cur); continue
            m = TOC_CONT.match(l)
            if m and cur:
                if cur[4] == 0: cur[2] += " " + m.group(1).strip(); cur[4] = int(m.group(2)) if m.group(2) else 0
                elif not cur[3]: cur[3] = m.group(1).strip()
                continue
            m = re.match(r"^\s*(Introduction[^\d]*?)\s{2,}([ivxl]+)\s*$", l)
            if m: entries.append(["front", "", m.group(1).strip(), "", m.group(2)])
            m = re.match(r"^\s*Index\s{2,}(\d+)\s*$", l)
            if m: entries.append(["index", "", "Index", "", int(m.group(1))])
    return entries

HYPHEN_PREFIXES = {"self", "quasi", "pseudo", "ex", "non", "anti", "post", "pre", "neo", "semi", "multi"}

def known(w):
    """w, or w without a common ending, is in the dictionary (the system word list has few plurals or verb forms)."""
    if w in WORDS: return True
    for suf, rep in (("ies", "y"), ("ied", "y"), ("ily", "y"), ("ally", ""), ("ly", ""), ("es", ""), ("s", ""), ("ed", ""), ("ed", "e"),
                     ("ing", ""), ("ing", "e"), ("ings", ""), ("ings", "e"), ("er", ""), ("ers", ""), ("ness", ""), ("ment", ""), ("ments", ""), ("al", "")):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            s = w[:-len(suf)] + rep
            if s in WORDS: return True
            if suf in ("ed", "ing", "ings", "er", "ers") and not rep and len(s) > 3 and s[-1] == s[-2] and s[:-1] in WORDS: return True   # commit-ted
            if suf in ("s", "es", "ly") and s.endswith(("ing", "ed")) and known(s): return True                                      # feel-ings
    return False

def dehyphen(a, b):
    """Join a line ending in '-' to the next line. The PDF uses the same plain hyphen for a word broken by the line wrap
    ('rebel-' + 'lion') and for a real compound ('post-' + 'apocalyptic'), so: join when the joined word is a known word,
    keep the hyphen when the left part is a hyphen-taking prefix or both halves are words of their own, else join."""
    w1 = re.findall(r"([A-Za-z]+)-$", a); w2 = re.findall(r"^[A-Za-z]+", b)
    if not w1 or not w2: return a[:-1] + b
    l, r = w1[0].lower(), w2[0].lower()
    if known(l + r): return a[:-1] + b
    if l in HYPHEN_PREFIXES or (known(l) and known(r)): return a + b
    return a[:-1] + b

def flow(lines, title_words, author):
    """Layout-text lines of one chapter -> list of ("h2"|"p"|"epigraph", text). Expects the opening page's
    number/title/author lines first; everything before the first body paragraph that is centred is dropped."""
    paras, cur, kind, started = [], [], "p", False
    def flush():
        nonlocal cur, kind
        if cur:
            t = " ".join(cur); t = re.sub(r"\s+", " ", t).strip()
            if t: paras.append((kind, t))
        cur, kind = [], "p"
    seen_author = not author
    widths = sorted(len(l.rstrip()) for l in lines if l.strip()); W = widths[len(widths) // 2] if widths else 75   # median = justified body width (heads and footers are the outliers)
    for i, raw in enumerate(lines):
        l = raw.replace("­", "")
        s = l.strip(); ind = len(l) - len(l.lstrip())
        if not started:
            if not seen_author:
                if author and author.split()[-1].rstrip(".") in s: seen_author = True
                continue
            if not s: continue
            if ind >= 12 and len(s) < 70:            # centred epigraph lines before the body
                if kind != "epigraph": flush(); kind = "epigraph"
                cur.append(s); continue
            started = True; flush()
        if NOTES.match(l): flush(); break
        if not s: flush(); continue
        if ind >= 4 and ind + len(s) <= W - 6 and not re.search(r"[.,;:]$", s) and kind != "epigraph":   # centred (short of the right margin): a paragraph's first line reaches it
            nxt = lines[i + 1] if i + 1 < len(lines) else ""      # a centred short line with body (not another centred line) below = subhead
            if (not nxt.strip() or len(nxt) - len(nxt.lstrip()) < 4) and (not cur or re.search(r"[.!?”’)]$", cur[-1])):
                flush(); paras.append(("h2", s)); continue
        if ind >= 3 and cur and kind == "p": flush()      # indented first line = new paragraph
        if ind >= 10 and (not cur or kind == "epigraph"):
            kind = "epigraph"
        if cur and cur[-1].endswith("-") and s and s[0].islower(): cur[-1] = dehyphen(cur[-1], s)
        else: cur.append(s)
    flush()
    out = []
    for k, t in paras:
        t = FOOTNOTE_MARK.sub("", t); t = t.replace("—­", "—").replace(" ,", ",")
        out.append((k, t))
    return out

def build_epub(meta, sections, cover_jpg, out):
    def x(s): return html.escape(s, quote=False)
    css = "body{font-family:serif;line-height:1.5;margin:1em}h1.part{text-align:center;margin-top:30%}h1.chapter-title{font-size:1.5em}p.author{font-style:italic;margin-bottom:2em}h2.subhead{font-size:1.15em;margin-top:1.6em}p.epigraph{margin-left:2.5em;font-style:italic}p{text-indent:0;margin:0 0 .8em}"
    def doc(title, body): return f'<?xml version="1.0" encoding="utf-8"?><!DOCTYPE html><html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><meta charset="utf-8"/><title>{x(title)}</title><link rel="stylesheet" type="text/css" href="style.css"/></head><body>{body}</body></html>'
    files, spine, nav = {}, [], []
    files["OEBPS/style.css"] = css
    files["OEBPS/title.xhtml"] = doc(meta["title"], f'<h1 class="book-title">{x(meta["title"])}</h1><p class="subtitle">{x(meta["subtitle"])}</p><p class="editor">{x(meta["author"])}</p>')
    spine.append("title")
    for i, s in enumerate(sections):
        fid = f"s{i:02d}"
        if s["kind"] == "part":
            body = f'<h1 class="part"><span class="part-number">Part {x(s["number"])}</span><br/>{x(s["title"])}</h1>'
        else:
            body = ('<h1 class="chapter-title">' + (f'<span class="chapter-number">{x(s["number"])}</span> ' if s["number"] else "") + f'{x(s["title"])}</h1>'
                    + (f'<p class="author">{x(s["author"])}</p>' if s["author"] else ""))
            for k, t in s["paras"]:
                body += {"h2": f'<h2 class="subhead">{x(t)}</h2>', "epigraph": f'<p class="epigraph">{x(t)}</p>'}.get(k, f"<p>{x(t)}</p>")
        files[f"OEBPS/{fid}.xhtml"] = doc(s["title"], body); spine.append(fid)
        nav.append((fid, (f'Part {s["number"]}: ' if s["kind"] == "part" else (f'{s["number"]}. ' if s["number"] else "")) + s["title"]))
    uid = str(uuid.uuid4())
    manifest = "".join(f'<item id="{i}" href="{i}.xhtml" media-type="application/xhtml+xml"/>' for i in spine)
    files["OEBPS/nav.xhtml"] = doc("Contents", '<nav epub:type="toc"><h1>Contents</h1><ol>' + "".join(f'<li><a href="{f}.xhtml">{x(t)}</a></li>' for f, t in nav) + "</ol></nav>")
    files["OEBPS/toc.ncx"] = f'<?xml version="1.0" encoding="utf-8"?><ncx xmlns="http://www.daisy.org/z3986/2005/ncx/" version="2005-1"><head><meta name="dtb:uid" content="{uid}"/></head><docTitle><text>{x(meta["title"])}</text></docTitle><navMap>' + "".join(f'<navPoint id="n{i}" playOrder="{i+1}"><navLabel><text>{x(t)}</text></navLabel><content src="{f}.xhtml"/></navPoint>' for i, (f, t) in enumerate(nav)) + "</navMap></ncx>"
    files["OEBPS/content.opf"] = (f'<?xml version="1.0" encoding="utf-8"?><package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="uid"><metadata xmlns:dc="http://purl.org/dc/elements/1.1/">'
        f'<dc:identifier id="uid">urn:uuid:{uid}</dc:identifier><dc:title>{x(meta["title"] + (": " + meta["subtitle"] if meta["subtitle"] else ""))}</dc:title><dc:creator>{x(meta["author"])}</dc:creator><dc:language>en</dc:language>{"<dc:date>" + x(meta["year"]) + "</dc:date>" if meta["year"] else ""}<meta property="dcterms:modified">2026-10-22T00:00:00Z</meta><meta name="cover" content="cover-image"/></metadata>'
        f'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/><item id="ncx" href="toc.ncx" media-type="application/x-dtbncx+xml"/><item id="css" href="style.css" media-type="text/css"/><item id="cover-image" href="cover.jpg" media-type="image/jpeg" properties="cover-image"/>{manifest}</manifest>'
        f'<spine toc="ncx">' + "".join(f'<itemref idref="{i}"/>' for i in spine) + "</spine></package>")
    with zipfile.ZipFile(out, "w") as z:
        z.writestr(zipfile.ZipInfo("mimetype"), "application/epub+zip", compress_type=zipfile.ZIP_STORED)
        z.writestr("META-INF/container.xml", '<?xml version="1.0"?><container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
        for k, v in files.items(): z.writestr(k, v, compress_type=zipfile.ZIP_DEFLATED)
        z.write(cover_jpg, "OEBPS/cover.jpg")

def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("pdf"); ap.add_argument("out"); ap.add_argument("--title", required=True); ap.add_argument("--author", required=True)
    ap.add_argument("--subtitle", default=""); ap.add_argument("--year", default="")
    ap.add_argument("--toc-pages", default="6-9", help="PDF pages holding the table of contents, first-last")
    ap.add_argument("--body-start", type=int, default=15, help="PDF page to start looking for the first part/chapter after")
    ap.add_argument("--intro-page", type=int, default=16, help="PDF page where the introduction starts")
    a = ap.parse_args(); pdf, out = Path(a.pdf), Path(a.out)
    meta = {"title": a.title, "subtitle": a.subtitle, "author": a.author, "year": a.year}
    toc_first, toc_last = (int(n) for n in a.toc_pages.split("-"))
    txt = subprocess.run(["pdftotext", "-layout", str(pdf), "-"], capture_output=True, text=True, check=True).stdout
    pages = txt.split("\x0c")
    toc = parse_toc(pages, toc_first, toc_last)
    # printed arabic page N -> pdf index: find the page whose cleaned last/first line is the bare number for chapter 1
    first_ch = next(e for e in toc if e[0] == "chapter")
    offset = None
    for i, p in enumerate(pages):
        if i > 10 and first_ch[2].split(":")[0][:30] in p.replace("­", "").replace("\n", " ") and first_ch[3].split()[-1] in p: offset = i + 1 - first_ch[4]; break
    assert offset, "could not locate chapter 1"
    print(f"toc entries {len(toc)}, printed page 1 = pdf page {offset + 1}")
    body = [e for e in toc if e[0] in ("part", "chapter", "index")]
    def locate(e, after):
        """Blank versos are missing from this PDF, so printed->pdf offsets drift (by 6 pages near the end): scan forward
        from the previous start for the page whose first line is the bare chapter number / 'Part N' / 'Index'."""
        for i in range(after + 1, len(pages) + 1):
            ls = [l.strip() for l in pages[i - 1].split("\n") if l.strip() and not PAGE_NOTICE.search(l)]   # raw: page_lines would pop the bare chapter number as a page number
            if not ls: continue
            top = " ".join(ls[:16]).replace("\u00ad", "")
            if e[0] == "part" and re.fullmatch(rf"Part {e[1]}", ls[0], flags=re.I) and e[2].split()[0].lower() in top.lower(): return i
            if e[0] == "index" and ls[0] == "Index": return i
            if e[0] == "chapter" and ls[0] == str(e[1]):
                key = re.sub(r"[“”\"]", "", e[2].replace("\u00ad", "")).split(":")[0][:15].lower()
                if key in top.lower() and (not e[3] or e[3].split()[-1].rstrip(".") in top): return i
        print(f"  !! could not find start page for {e[2][:40]} after {after}"); return after + 1
    starts, prev = [], a.body_start
    for e in body:
        prev = locate(e, prev); starts.append(prev)
    sections = []
    for n, e in enumerate(body):
        if e[0] == "index": break
        start = starts[n]; end = starts[n + 1] if n + 1 < len(body) else len(pages)
        if e[0] == "part": sections.append({"kind": "part", "number": e[1], "title": e[2]}); continue
        lines = []
        for p in pages[start - 1:end - 1]: lines += page_lines(p)
        paras = flow(lines, e[2], e[3])
        sections.append({"kind": "chapter", "number": e[1], "title": e[2].replace("­", ""), "author": e[3].replace("­", ""), "paras": paras})
        print(f"  ch {e[1]:>2} pdf {start}-{end-1}: {len(paras)} paras, {sum(len(t) for _, t in paras)} chars, subheads {sum(k=='h2' for k,_ in paras)}, epigraph {sum(k=='epigraph' for k,_ in paras)} :: {e[2][:50]} / {e[3]}")
    # introduction (front matter, roman pages): from its page to the first Part page
    intro = next((e for e in toc if e[0] == "front"), None)
    if intro:
        rstart = a.intro_page; rend = starts[0]          # introduction runs up to the Part I page
        lines = []
        for p in pages[rstart - 1:rend - 1]: lines += page_lines(p)
        paras = flow(lines, intro[2], "")
        key = re.sub(r"[^a-z]", "", intro[2].lower()); paras = [(k, t) for k, t in paras if re.sub(r"[^a-z]", "", t.lower()) != key]
        sections.insert(0, {"kind": "chapter", "number": "", "title": intro[2].replace("­", ""), "author": meta["author"], "paras": paras})
        print(f"  intro pdf {rstart}-{rend-1}: {len(paras)} paras")
    cover = out.with_suffix(".cover")
    subprocess.run(["pdftoppm", "-f", "1", "-l", "1", "-jpeg", "-r", "120", "-singlefile", str(pdf), str(cover)], check=True)
    build_epub(meta, sections, str(cover) + ".jpg", out); Path(str(cover) + ".jpg").unlink()
    print("wrote", out, out.stat().st_size // 1024, "KB")
if __name__ == "__main__": main()
