"""Usage: locate.py <work-dir>  (needs notes.json, ra_text.zip = the read-along EPUB, original.m4b) -> locations.json"""
import zipfile, re, json, sys, subprocess
from bs4 import BeautifulSoup
S = sys.argv[1]; z = zipfile.ZipFile(f"{S}/ra_text.zip")
notes = json.load(open(f"{S}/notes.json"))
ch = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_chapters", "-of", "json", f"{S}/original.m4b"]))["chapters"]
chap_start = {i: float(c["start_time"]) for i, c in enumerate(ch, 1)}
def words(t): return re.findall(r"[a-z0-9]+", norm(t).replace("'", ""))
def norm(t): return re.sub(r"\s+", " ", t.replace("​", "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("–", "-").replace("—", "-")).strip().lower()
def chapfile(heading):
    h = heading.upper()
    if h.startswith("PROLOGUE"): return "prologue"
    if h.startswith("INTRODUCTION"): return "introduction"
    if h.startswith("EPILOGUE"): return "epilogue"
    m = re.match(r"CHAPTER (\d+)", h); return f"chapter{m.group(1)}" if m else None
sent, timing = {}, {}
for n in z.namelist():
    m = re.search(r"/(prologue|introduction|epilogue|chapter\d+)\.xhtml$", n)
    if m:
        soup = BeautifulSoup(z.read(n).decode("utf8"), "lxml")
        sent[m.group(1)] = [(s["id"], norm(s.get_text(" ")), " ".join(words(s.get_text(" ")))) for s in soup.find_all("span", id=re.compile(r"-s\d+$"))]
    m = re.search(r"/(prologue|introduction|epilogue|chapter\d+)\.smil$", n)
    if m:
        for p in re.finditer(r'<par id="([^"]+)">.*?<audio src="[^"]*?(\d+)\.mp4" clipBegin="([\d.]+)s" clipEnd="([\d.]+)s"', z.read(n).decode(), flags=re.S):
            timing[p.group(1)] = (int(p.group(2)), float(p.group(3)), float(p.group(4)))
res = {}; last = {}; stats = {"found": 0, "fuzzy": 0, "missing": 0}
for i, n in enumerate(notes):
    cf = chapfile(n["chap"] or "")
    if not cf or not n["lead"]: continue
    ss = sent.get(cf, []); lead = norm(n["lead"]); start = last.get(cf, 0); hit = None
    for k in list(range(start, len(ss))) + list(range(0, start)):
        if lead in ss[k][1]: hit = k; break
    if hit is None:   # punctuation-free word match (quotes, commas inside quotes, hyphens)
        lw = " ".join(words(n["lead"]))
        for k in list(range(start, len(ss))) + list(range(0, start)):
            if lw and (" " + lw + " ") in (" " + ss[k][2] + " "): hit = k; break
    if hit is None:   # across a sentence boundary: phrase spans two sentences -> attach to the second
        lw = " ".join(words(n["lead"]))
        for k in range(1, len(ss)):
            if lw and (" " + lw + " ") in (" " + ss[k - 1][2] + " " + ss[k][2] + " "): hit = k; break
    if hit is None:
        words_ = lead.split()
        for L in (6, 4, 3):
            if len(words_) < L: continue
            frag = " ".join(words_[:L])
            for k in list(range(start, len(ss))) + list(range(0, start)):
                if frag in ss[k][1]: hit = k; break
            if hit is not None: stats["fuzzy"] += 1; break
    if hit is None:   # first 3 then 2 words of the lead, punctuation-free
        lw = words(n["lead"])
        for L in (3, 2):
            if len(lw) < L: continue
            frag = " " + " ".join(lw[:L]) + " "
            for k in list(range(start, len(ss))) + list(range(0, start)):
                if frag in " " + ss[k][2] + " ": hit = k; break
            if hit is not None: stats["fuzzy"] += 1; break
    if hit is None: stats["missing"] += 1; res[str(i)] = {"chap": cf, "lead": n["lead"], "found": False}; continue
    stats["found"] += 1; last[cf] = hit; sid = ss[hit][0]
    t = timing.get(sid)
    res[str(i)] = {"chap": cf, "lead": n["lead"], "found": True, "sid": sid, "sentence": ss[hit][1][-90:],
                   "track": t[0] if t else None, "abs_end": round(chap_start[t[0]] + t[2], 3) if t else None}
json.dump(res, open(f"{S}/locations.json", "w"), ensure_ascii=False, indent=1)
print(stats, "| with timing:", sum(1 for r in res.values() if r.get("abs_end")))
print("missing:", [(r["chap"], r["lead"][:40]) for r in res.values() if not r["found"]][:12])
print("no timing (sentence not aligned):", [(r["sid"], r["lead"][:30]) for r in res.values() if r["found"] and not r.get("abs_end")][:8])
