import zipfile, re, json, sys, html
from bs4 import BeautifulSoup
"""Usage: notes_epub.py <work-dir> <source.epub> [out.epub]. <work-dir> holds plan.json and ra_text.zip (see docs/ENDNOTES.md)."""
S = sys.argv[1]; plan = json.load(open(f"{S}/plan.json"))
ra = zipfile.ZipFile(f"{S}/ra_text.zip"); src = zipfile.ZipFile(sys.argv[2])
span_text = {}
for n in ra.namelist():
    if re.search(r"/(prologue|introduction|epilogue|chapter\d+)\.xhtml$", n):
        for s in BeautifulSoup(ra.read(n).decode("utf8"), "lxml").find_all("span", id=re.compile(r"-s\d+$")): span_text[s["id"]] = s.get_text("")
def visible(h):   # visible chars with the raw index just after each one
    out, idx, i = [], [], h.find("<body")
    while i < len(h):
        c = h[i]
        if c == "<": i = h.index(">", i) + 1; continue
        if c == "&":
            j = h.index(";", i); out.append(html.unescape(h[i:j + 1])); idx.append(j + 1); i = j + 1; continue
        out.append(c); idx.append(i + 1); i += 1
    return "".join(out), idx
def zw(t): return re.sub(r"(?<![\d.,])(\d)(\d[\d,.]*\d|\d)", lambda m: m.group(1) + "​" + m.group(2), t)
by_chap = {}
for k, v in plan.items(): by_chap.setdefault(v["chap"], []).append(k)
out = zipfile.ZipFile(sys.argv[3] if len(sys.argv) > 3 else f"{S}/with_notes.epub", "w"); stats = {"placed": 0, "fallback": 0, "failed": []}
for it in src.infolist():
    data = src.read(it.filename)
    if it.filename == "mimetype": out.writestr(it, data, compress_type=zipfile.ZIP_STORED); continue
    m = re.search(r"/(prologue|introduction|epilogue|chapter\d+)\.xhtml$", it.filename)
    if m and m.group(1) in by_chap:
        h = data.decode("utf8"); vis, idx = visible(h); vnorm = vis.replace(" ", " ")
        keys = sorted(by_chap[m.group(1)], key=lambda k: (plan[k]["cut"], int(k))); ins = []; pos = 0; num = 0
        for k in keys:
            v = plan[k]; tail_src = v.get("text_anchor") or span_text.get(v.get("sid"), "")
            tail = re.sub(r"\s+", " ", tail_src.replace(" ", " ")).strip(); hit = -1
            for L in (40, 25, 14):
                t = tail[-L:]
                if not t: break
                j = vnorm.find(t, max(0, pos - 200))
                if j < 0: j = vnorm.find(t)
                if j >= 0: hit = j + len(t) - 1; stats["fallback"] += L != 40; break
            if hit < 0: stats["failed"].append(k); continue
            pos = hit; num += 1; raw = idx[hit]
            ins.append((raw, int(k), f'<a epub:type="noteref" class="emnref" href="#emn{k}" id="emnref{k}"><sup>{num}</sup></a>',
                        f'<aside epub:type="footnote" id="emn{k}"><p>{html.escape(zw(v["spoken"]), quote=False)}</p></aside>'))
            stats["placed"] += 1
        for raw, _, ref, _ in sorted(ins, key=lambda x: (x[0], x[1]), reverse=True): h = h[:raw] + ref + h[raw:]
        h = h.replace("</body>", "\n" + "\n".join(a for *_, a in sorted(ins, key=lambda x: x[1])) + "\n</body>", 1)
        if "xmlns:epub" not in h: h = re.sub(r"<html\b", '<html xmlns:epub="http://www.idpf.org/2007/ops"', h, count=1)
        data = h.encode("utf8")
    out.writestr(it, data, compress_type=zipfile.ZIP_DEFLATED)
out.close(); print(stats)
