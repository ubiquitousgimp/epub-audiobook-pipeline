#!/usr/bin/env python3
"""Alignment editions for Storyteller read-alongs (2026-10-23, +2026-10-24 rules: per-chapter <aside> endnotes, running-title blocks, div_to_p, hidden breaks). Reads Storyteller's
copy of each ebook under $STORYTELLER_ASSETS/<Book>/text/ (Storyteller's data/assets folder) and writes
<Title> - <Author> (alignment edition).epub to $OUT_DIR. Fixes the three things that make Storyteller's
aligner report chapters "not-found": endnote/footnote markers glued to sentence ends, page-number / hidden spans and
unnarrated figures, and sentences of thousands of characters (split=True adds a hidden sentence break after a comma
every ~220 chars once a paragraph passes 600; split="visible" writes real periods instead). Diagnose first with the per-book .storyteller/report.json (audit.py, findboundaries.py).
Edit the `jobs` dict (the entries below are examples), then run it where the assets live. Always check visible-char loss stays ~1% or less."""
import zipfile, re, glob, os
os.chdir(os.environ.get("STORYTELLER_ASSETS", "assets")); OUT = os.path.abspath(os.environ.get("OUT_DIR", "alignment-editions")); os.makedirs(OUT, exist_ok=True)
HIDDEN = '<span style="display:none">.</span>'
def split_long(html, soft=220, trigger=600, visible=False):
    """Inside each <p>, once a paragraph's visible text exceeds `trigger`, end a sentence at a ', ' or '; ' every ~soft chars.
    Default: keep the comma and add a hidden period after it. Storyteller's sentence splitter sees ',. next' and accepts a
    period followed by a lowercase word, while its reader shows the page unchanged. visible=True replaces the comma with a
    real period: use it for a reader app that ignores display:none (it would show ',.' at every break)."""
    def fix(m):
        p = m.group(0); vis = re.sub(r"<[^>]+>", "", p)
        if len(vis) < trigger: return p
        out, count, i, intag = [], 0, 0, False
        while i < len(p):
            ch = p[i]
            if ch == "<": intag = True
            if intag:
                out.append(ch); intag = ch != ">"; i += 1; continue
            if count >= soft and (p.startswith(", ", i) or p.startswith("; ", i)):
                out.append(". " if visible else ch + HIDDEN + " "); count = 0; i += 2; continue
            out.append(ch); count += 1; i += 1
        return "".join(out)
    return re.sub(r"<p\b[^>]*>.*?</p>", fix, html, flags=re.S)
def clean(html, sup=True, noteref=True, img=True, table=False, split=False, epigraph=False, div_to_p=False):
    n = 0
    # page-number markers and hidden elements: in the text but never narrated
    html, k = re.subn(r"<(?:span|a|div)\b[^>]*(?:pagebreak|pagenum|page-break)[^>]*/>", "", html); n += k     # self-closing markers first
    html, k = re.subn(r"<(span|a)\b[^>]*(?:pagebreak|pagenum)[^>]*>(?:(?!</?(?:p|div)\b).)*?</\1>", "", html, flags=re.S); n += k   # paired markers; never across a paragraph, never <div>
    html, k = re.subn(r"<span\b[^>]*(?:display:\s*none|\bhidden\b)[^>]*>.*?</span>", "", html, flags=re.S); n += k
    # per-chapter endnote blocks (Verso: <aside epub:type="footnote">) and unnarrated running-title blocks / ornament rows (Galley Beggar)
    html, k = re.subn(r'<aside\b[^>]*(?:epub:type="(?:foot|end|rear)notes?"|role="doc-(?:foot|end)note")[^>]*>.*?</aside>', "", html, flags=re.S); n += k
    html, k = re.subn(r'<div class="title-block[^"]*"[^>]*>.*?</div>', "", html, flags=re.S); n += k
    html, k = re.subn(r'<div class="paras decoration[^"]*"[^>]*>.*?</div>', "", html, flags=re.S); n += k
    if div_to_p:   # some publishers (e.g. Penguin): body text in <div class="fmtx"> blocks that Storyteller's extractor ignores
        for _ in range(3):
            html, k = re.subn(r'<div class="(fmtx1?|a?tx|ctag|cst|fmhT|centerAligned|calibre\d*)"((?:(?!<div\b).)*?)</div>', lambda m: f'<p class="{m.group(1)}"{m.group(2)}</p>', html, flags=re.S); n += k
            if not k: break
    if noteref:   # <a href=notes><sup>12</sup></a>, <a><span class=Endnote-Reference>1</span></a>, <a><sup><span>38</span></sup></a>
        html, k = re.subn(r"<a\b[^>]*>(?:\s*<(?:sup|span)\b[^>]*>)*\s*\[?(?:\d{1,3}|[*†‡§¶]{1,2})\]?\s*(?:</(?:sup|span)>\s*)*</a>", "", html); n += k
        html, k = re.subn(r"<a\b[^>]*(?:noteref|footnote|endnote)[^>]*>.*?</a>", "", html, flags=re.S); n += k
        html, k = re.subn(r"<a\b[^>]*(?:Superscript|note)[^>]*/>", "", html); n += k
    if sup: html, k = re.subn(r"<sup\b[^>]*>(?:\s*<span\b[^>]*>)*\s*\[?(?:\d{1,3}|[*†‡§¶]{1,2})\]?\s*(?:</span>\s*)*</sup>", "", html); n += k
    if img:
        html, k = re.subn(r"<figure\b.*?</figure>", "", html, flags=re.S); n += k
        html, k = re.subn(r"<img\b[^>]*/?>", "", html); n += k
    if table: html, k = re.subn(r"<table\b.*?</table>", "", html, flags=re.S); n += k
    if epigraph:   # nested blockquote epigraphs -> one plain paragraph
        html, k = re.subn(r"(?:<blockquote\b[^>]*>\s*)+(.*?)(?:\s*</blockquote>)+", r'<p class="epigraph">\1</p>', html, flags=re.S); n += k
    if split: html = split_long(html, visible=(split == "visible"))
    return html, n
jobs = {   # Storyteller asset folder name -> (output file name, options). Examples:
 "Some Footnoted History": ("Some Footnoted History - Author (alignment edition).epub", dict()),            # strip markers, hidden spans, figures
 "A One-Sentence Novel": ("A One-Sentence Novel - Author (alignment edition).epub", dict(split=True)),      # hidden sentence breaks in run-on prose
 "A Book With Prose Tables": ("A Book With Prose Tables - Author (alignment edition).epub", dict(table=True)),
 "A Book With Epigraphs": ("A Book With Epigraphs - Author (alignment edition).epub", dict(epigraph=True)), # flatten nested blockquote epigraphs
}
for d, (name, opts) in jobs.items():
    found = glob.glob(f"{d}/text/*.epub")
    if not found: print(f"skip {d!r}: no {d}/text/*.epub here"); continue
    src = found[0]; zin = zipfile.ZipFile(src); zout = zipfile.ZipFile(f"{OUT}/{name}", "w"); tot = 0; L = []
    for it in zin.infolist():
        data = zin.read(it.filename)
        if it.filename == "mimetype": zout.writestr(it, data, compress_type=zipfile.ZIP_STORED); continue
        if re.search(r"\.x?html$", it.filename, re.I):
            h, k = clean(data.decode("utf8", "ignore"), **opts); tot += k; data = h.encode("utf8")
            t = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h.split("<body", 1)[-1])); L += [len(s) for s in re.split(r"(?<=[.!?])\s+", t) if len(s) > 2]
        zout.writestr(it, data, compress_type=zipfile.ZIP_DEFLATED)
    zout.close(); L.sort()
    print(f"{name[:58]:58} removed={tot:5d} sentences={len(L):6d} max={L[-1]:5d} >1000={sum(1 for x in L if x > 1000)}  {os.path.getsize(f'{OUT}/{name}')//1024} KB")
