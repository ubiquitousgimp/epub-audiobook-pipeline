"""Insert U+200B inside a repeated phrase's key word in an EPUB's visible text, so Storyteller's n-gram vote ignores those
occurrences (they count as 'absent' instead of voting everywhere). Usage: zwsp_phrase.py in.epub out.epub 'regex' 'split-at'
Storyteller v2 only: v3's CTC aligner does not need this (docs/STORYTELLER-ALIGNMENT.md)."""
import zipfile, re, sys, os
src, dst, pat, word = sys.argv[1], sys.argv[2], re.compile(sys.argv[3]), sys.argv[4]
TAG = re.compile(r"(<[^>]+>)"); n = 0
def fix(t):
    def r(m):
        global n; n += 1; s = m.group(0); i = s.lower().find(word.lower())
        return s[:i + 2] + "\u200b" + s[i + 2:] if i >= 0 else s
    return pat.sub(r, t)
zin = zipfile.ZipFile(src); zout = zipfile.ZipFile(dst, "w")
for it in zin.infolist():
    data = zin.read(it.filename)
    if it.filename == "mimetype": zout.writestr(it, data, compress_type=zipfile.ZIP_STORED); continue
    if re.search(r"\.x?html$", it.filename, re.I) and "toc" not in it.filename.lower():
        h = data.decode("utf8", "ignore")
        if "<body" in h:
            head, body = h.split("<body", 1); body = "".join(p if p.startswith("<") else fix(p) for p in TAG.split(body)); h = head + "<body" + body
        data = h.encode("utf8")
    zout.writestr(it, data, compress_type=zipfile.ZIP_DEFLATED)
zout.close(); print(os.path.basename(dst), "occurrences broken:", n, "|", os.path.getsize(dst) // 1024, "KB")
