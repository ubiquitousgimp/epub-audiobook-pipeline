"""Compare a book's EPUB chapters with the captured whisper transcripts: for each chapter, is its START and END anchor
present in the transcript, and how well does the body match? Usage: tcheck.py <epub> <transcripts dir>
Storyteller v2 only: v3 keeps no transcript. Use v3.py report there."""
import sys, re, json, glob, zipfile, difflib, html as _html
def W(t): return re.findall(r"[a-z0-9']+", t.lower().replace("’", "'"))
z = zipfile.ZipFile(sys.argv[1]); opf = [n for n in z.namelist() if n.endswith(".opf")][0]; o = z.read(opf).decode()
items = {}
for it in re.findall(r"<item\b[^>]*>", o):
    i = re.search(r'id="([^"]+)"', it); h = re.search(r'href="([^"]+)"', it)
    if i and h: items[i.group(1)] = h.group(1)
base = opf.rsplit("/", 1)[0] + "/" if "/" in opf else ""
spine = [base + items[i] for i in re.findall(r'<itemref\b[^>]*idref="([^"]+)"', o) if i in items]
tr = " ".join(json.load(open(f))["transcript"] for f in sorted(glob.glob(sys.argv[2] + "/*.json"))); tw = W(tr)
print(f"transcript: {len(tw)} words from {len(glob.glob(sys.argv[2] + '/*.json'))} tracks")
def best(seg, lo=0, hi=None, step=50):
    hi = len(tw) if hi is None else hi; L = len(seg); b = (0, lo)
    for j in range(lo, max(lo + 1, hi - L), step):
        r = difflib.SequenceMatcher(None, seg, tw[j:j + L]).ratio()
        if r > b[0]: b = (r, j)
    return b
pos = 0; tot_w = 0; flagged = 0
for n in spine:
    try: h = z.read(n).decode("utf8", "ignore")
    except KeyError: continue
    t = _html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", h.split("<body", 1)[-1]))).replace("\xa0", " "); cw = W(t)
    if len(cw) < 150: continue
    tot_w += len(cw)
    s = best(cw[:150], max(0, pos - 2000), min(len(tw), pos + 60000)); e = best(cw[-150:], s[1], min(len(tw), s[1] + len(cw) * 2 + 3000))
    body = difflib.SequenceMatcher(None, cw[:2500], tw[s[1]:s[1] + 2500]).ratio() if s[0] > 0.5 else 0
    ok = s[0] >= 0.7 and e[0] >= 0.7; flagged += not ok
    print(f"{'ok ' if ok else 'BAD'} {n.split('/')[-1][-30:]:30} words={len(cw):6d} start={s[0]:.2f}@{s[1]:<7d} end={e[0]:.2f}@{e[1]:<7d} body={body:.2f}")
    if s[0] >= 0.7: pos = e[1] if e[0] >= 0.7 else s[1] + len(cw)
print(f"{flagged} chapters flagged; chapter words {tot_w} vs transcript {len(tw)}")
