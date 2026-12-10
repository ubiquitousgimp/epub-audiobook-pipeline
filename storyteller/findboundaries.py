"""Re-implement Storyteller's findBoundaries test (libraries/align/src/align/search.ts): slugify both sides (lowercase ASCII
letters, numbers spelled out), 5-word n-gram index of the transcript, per chapter: fraction of query n-grams present and
share of start-votes in the best 1000-word bin. Reject if absent > 50% or best bin < 20%.
Storyteller v2 only (checked against web-v2.14.23): v3 places chapters a different way and keeps no transcript."""
import sys, re, json, glob, zipfile, html, collections
from num2words import num2words
def slug(t):
    t = html.unescape(t).replace("\xa0", " ")
    if "--keep-digits" not in sys.argv: t = re.sub(r"\d[\d,]*(?:\.\d+)?", lambda m: " " + num2words(float(m.group(0).replace(",", "")) if "." in m.group(0) else int(m.group(0).replace(",", ""))) + " ", t)
    t = t.lower(); t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return [w for w in t.split("-") if w]
z = zipfile.ZipFile(sys.argv[1]); opf = [n for n in z.namelist() if n.endswith(".opf")][0]; o = z.read(opf).decode(); base = opf.rsplit("/", 1)[0] + "/" if "/" in opf else ""
items = {}
for it in re.findall(r"<item\b[^>]*>", o):
    i = re.search(r'id="([^"]+)"', it); h = re.search(r'href="([^"]+)"', it)
    if i and h: items[i.group(1)] = h.group(1)
spine = [base + items[i] for i in re.findall(r'<itemref\b[^>]*idref="([^"]+)"', o) if i in items]
tw = slug(" ".join(json.load(open(f))["transcript"] for f in sorted(glob.glob(sys.argv[2] + "/*.json"))))
N = 5; idx = collections.defaultdict(list)
for i in range(len(tw) - N + 1): idx[tuple(tw[i:i + N])].append(i)
print(f"transcript {len(tw)} slug-words, {len(idx)} distinct 5-grams")
for n in spine:
    try: hb = z.read(n).decode("utf8", "ignore")
    except KeyError: continue
    if "--inline" in sys.argv:   # mimic Storyteller's inlineFootnotes: aside body replaces its noteref
        A = dict(re.findall(r'<aside epub:type="footnote" id="([^"]+)">(.*?)</aside>', hb, flags=re.S))
        hb = re.sub(r'<aside epub:type="footnote"[^>]*>.*?</aside>', "", hb, flags=re.S)
        hb = re.sub(r'<a epub:type="noteref"[^>]*href="#([^"]+)"[^>]*>.*?</a>', lambda m: " " + A.get(m.group(1), "") + " ", hb, flags=re.S)
    try: hb = hb.split("<body", 1)[-1]
    except KeyError: continue
    txt = re.sub(r"<[^>]+>", " ", hb)
    if "--strip-digits" in sys.argv: txt = re.sub(r"\d[\d,.]*", " ", txt)
    cw = slug(txt)
    if len(cw) < 50: continue
    grams = [tuple(cw[i:i + N]) for i in range(len(cw) - N + 1)]; absent = 0; votes = collections.Counter()
    for qi, g in enumerate(grams):
        hits = idx.get(g)
        if not hits: absent += 1; continue
        for h in hits: votes[(h - qi) // 1000] += 1
    tot = sum(votes.values()); best = max(votes.values()) if votes else 0
    verdict = "FOUND" if (absent <= len(grams) / 2 and tot and best / tot >= 0.2) else "NOT-FOUND"
    print(f"{verdict:9} {n.split('/')[-1][:24]:24} words={len(cw):6d} absent={absent/len(grams)*100:5.1f}%  best-bin={best/tot*100 if tot else 0:5.1f}%  start~word {max(votes, key=votes.get)*1000 if votes else -1}")
