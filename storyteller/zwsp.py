"""Insert a zero-width space (U+200B) after the first digit of every 2+ digit number in the visible text of an EPUB.
Invisible to the reader; for Storyteller's aligner it stops numbers from being spelled out into the same multi-word
phrases hundreds of times, which otherwise smear its chapter-location votes (number-dense nonfiction never gets found).
Storyteller v2 only: v3's CTC aligner does not need this (docs/STORYTELLER-ALIGNMENT.md)."""
import zipfile, re, sys, os
src, dst = sys.argv[1], sys.argv[2]
TAG = re.compile(r"(<[^>]+>)")
ENT = re.compile(r"(&#?\w+;)")      # never touch character references: "&#160;" split in two is no longer valid XHTML
def fix_text(t): return "".join(p if ENT.fullmatch(p) else re.sub(r"(?<![\d.,])(\d)(\d[\d,.]*\d|\d)", lambda m: m.group(1) + "\u200b" + m.group(2), p) for p in ENT.split(t))
zin = zipfile.ZipFile(src); zout = zipfile.ZipFile(dst, "w"); n = 0
for it in zin.infolist():
    data = zin.read(it.filename)
    if it.filename == "mimetype": zout.writestr(it, data, compress_type=zipfile.ZIP_STORED); continue
    if re.search(r"\.x?html$", it.filename, re.I) and "nav" not in it.filename.lower() and "toc" not in it.filename.lower():
        h = data.decode("utf8", "ignore"); head, body = h.split("<body", 1) if "<body" in h else ("", h)
        parts = TAG.split(body); out = []
        for p in parts:
            if p.startswith("<"): out.append(p)
            else: p2 = fix_text(p); n += p2.count("\u200b") - p.count("\u200b"); out.append(p2)
        data = (head + "<body" + "".join(out)).encode("utf8") if head or h.startswith("<body") else "".join(out).encode("utf8")
    zout.writestr(it, data, compress_type=zipfile.ZIP_DEFLATED)
zout.close(); print(os.path.basename(dst)[:60], "numbers split:", n, "|", os.path.getsize(dst) // 1024, "KB")
