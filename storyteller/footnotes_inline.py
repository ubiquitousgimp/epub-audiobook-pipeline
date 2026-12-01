"""Worked example (written for one calibre-converted history book; adapt the class names to your EPUB): footnotes as proper EPUB3 noteref/aside pairs in the SAME file as their marker, so Storyteller's
inlineFootnotes places each one where the narrator reads it. Numbered endnote markers stripped; short pages blanked;
numbers ZWSP-broken (Storyteller vote smearing).
Usage: footnotes_inline.py in.epub out.epub"""
import zipfile, re, sys, os, html as H
src, dst = sys.argv[1], sys.argv[2]
z = zipfile.ZipFile(src); names = z.namelist(); files = [n for n in names if "split_" in n and n.endswith(".html")]
doc = {n: z.read(n).decode("utf8", "ignore") for n in files}
MARK = re.compile(r'<a\b([^>]*)\bhref="([^"]*)#([^"]+)"([^>]*)>(\s*<sup[^>]*>(?:\s*<span[^>]*>)?\s*([*†‡§¶]{1,2})\s*(?:</span>\s*)?</sup>\s*)</a>')
# 1. footnote blocks: calibre39 blockquote whose <p id=X> begins with a symbol, plus following calibre43 continuation blockquotes
BLOCK = re.compile(r'(<blockquote class="calibre39"[^>]*>\s*<p[^>]*\bid="([^"]+)"[^>]*>\s*(?:<[^>]+>\s*)*[*†‡§¶].*?</blockquote>)((?:\s*<div class="calibre8">.*?</div>)?(?:\s*<blockquote class="calibre43"[^>]*>.*?</blockquote>)*)', re.S)
foot = {}
for n, h in doc.items():
    for m in BLOCK.finditer(h): foot[m.group(2)] = (n, m.group(0))
def foot_text(block):
    b = re.sub(r'<a\b[^>]*>\s*<sup[^>]*>.*?</sup>\s*</a>', "", block, flags=re.S)        # back-link symbol
    paras = re.findall(r"<p[^>]*>(.*?)</p>", b, flags=re.S)
    paras = [re.sub(r"^\s*(?:<[^>]+>\s*)*[*†‡§¶]{1,2}\s*(?:</[^>]+>\s*)*", "", p) for p in paras]     # symbol + any closing tags after it
    def balance(x):   # drop unmatched closing tags left by stripping a leading marker
        out, stack = [], []
        for t in re.split(r"(<[^>]+>)", x):
            m = re.match(r"<(/?)([a-zA-Z0-9]+)[^>]*?(/?)>$", t)
            if not m or m.group(3): out.append(t); continue
            if not m.group(1): stack.append(m.group(2)); out.append(t)
            elif stack and stack[-1] == m.group(2): stack.pop(); out.append(t)
        return "".join(out) + "".join(f"</{n}>" for n in reversed(stack))
    paras = [balance(p) for p in paras]
    return "".join(f"<p>{p.strip()}</p>" for p in paras if re.sub(r"<[^>]+>", "", p).strip())
moved = {}; stats = {"noterefs": 0, "footnotes moved": 0, "orphan footnotes dropped": 0, "endnote markers": 0}
for n in files:
    h = doc[n]; asides = []
    def rep(m):
        tid = m.group(3)
        if tid in foot and tid not in moved:
            moved[tid] = n; asides.append(f'<aside epub:type="footnote" id="{tid}">{foot_text(foot[tid][1])}</aside>'); stats["noterefs"] += 1
            return f'<a epub:type="noteref"{m.group(1)}href="#{tid}"{m.group(4)}>{m.group(5)}</a>'
        return m.group(0)
    h = MARK.sub(rep, h); doc[n] = (h, asides)
for n in files:
    h, asides = doc[n]
    for tid, (fn, block) in foot.items():
        if fn == n: h = h.replace(block, "", 1)                                           # remove every original footnote block
    h, k = re.subn(r"<a\b[^>]*>\s*<sup[^>]*>(?:\s*<span[^>]*>)?\s*\d{1,3}\s*(?:</span>\s*)?</sup>\s*</a>", "", h); stats["endnote markers"] += k
    h = re.sub(r"<img\b[^>]*/?>", "", h)
    if asides: h = h.replace("</body>", "\n" + "\n".join(asides) + "\n</body>", 1); stats["footnotes moved"] += len(asides)
    if "xmlns:epub" not in h: h = re.sub(r"<html\b", '<html xmlns:epub="http://www.idpf.org/2007/ops"', h, count=1)
    doc[n] = h
stats["orphan footnotes dropped"] = len(foot) - len(moved)
TAG = re.compile(r"(<[^>]+>)")
ENT = re.compile(r"(&#?\w+;)")      # never touch character references: "&#160;" split in two is no longer valid XHTML
def zwsp(t): return "".join(p if ENT.fullmatch(p) else re.sub(r"(?<![\d.,])(\d)(\d[\d,.]*\d|\d)", lambda m: m.group(1) + "\u200b" + m.group(2), p) for p in ENT.split(t))
zout = zipfile.ZipFile(dst, "w")
for it in z.infolist():
    data = z.read(it.filename)
    if it.filename == "mimetype": zout.writestr(it, data, compress_type=zipfile.ZIP_STORED); continue
    if it.filename in doc:
        h = doc[it.filename]; head, body = h.split("<body", 1)
        body = "".join(p if p.startswith("<") else zwsp(p) for p in TAG.split(body)); h = head + "<body" + body
        words = len(re.findall(r"[A-Za-z0-9']+", re.sub(r"<[^>]+>", " ", h.split("<body", 1)[1])))
        if 0 < words < 30: h = re.sub(r"(<body[^>]*>).*(</body>)", r"\1<div></div>\2", h, flags=re.S)
        data = h.encode("utf8")
    zout.writestr(it, data, compress_type=zipfile.ZIP_DEFLATED)
zout.close(); print(stats, os.path.getsize(dst) // 1024, "KB")
