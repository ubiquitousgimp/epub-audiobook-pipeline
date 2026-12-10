#!/usr/bin/env python3
"""Drive a Storyteller v3 server (tested on web-v3.0.0-beta.66) from the command line: add a book, start an alignment,
list jobs, and print a book's alignment report as a table. Standard library only.

  export STORYTELLER_URL=http://your-server:8001      # no trailing slash
  export STORYTELLER_TOKEN=st_...                      # Settings > Preferences (gear) > Devices & tokens > API tokens, full access

  v3.py add AUDIO EBOOK [--mode copy]          add a book; prints its uuid. Paths are as the SERVER sees them
  v3.py align UUID [--language en] [--device mlx] [--restart full]
  v3.py jobs                                   every alignment job: status, stage, grade, coverage, time
  v3.py report UUID                            per spine item: status and sentence counts; then the totals worth reading

Why `add` makes two requests: posting the ebook and the audio together created the book without its ebook on beta.66
(UNIQUE constraint on book.uuid in the server log). Audio first, then the ebook through replace-asset, worked every time.
Keep the token in your environment or a secret manager, never in a file in this folder."""
import json, os, sys, unicodedata, urllib.request, urllib.error

def call(method, path, body=None, timeout=900):
    url = os.environ.get("STORYTELLER_URL", "").rstrip("/"); tok = os.environ.get("STORYTELLER_TOKEN", "")
    if not url or not tok: sys.exit("set STORYTELLER_URL and STORYTELLER_TOKEN first")
    req = urllib.request.Request(url + "/api/v2" + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r: raw = r.read().decode(); code = r.status
    except urllib.error.HTTPError as e: raw = e.read().decode(errors="replace"); code = e.code
    try: return code, json.loads(raw) if raw.strip() else None
    except ValueError: return code, raw

def opt(args, name, default=None):
    return args[args.index(name) + 1] if name in args and args.index(name) + 1 < len(args) else default

def add(args):
    audio, ebook, mode = args[0], args[1], opt(args, "--mode", "copy")
    code, books = call("GET", "/books"); known = {b["uuid"] for b in books} if code == 200 else set()
    code, b = call("POST", "/books", {"paths": [audio], "importMode": mode})
    if code != 200: sys.exit(f"audio import failed: http {code} {str(b)[:300]}")
    if b["uuid"] in known: sys.exit(f"stopped: the server matched this audio to a book it already has ({b['uuid']}); nothing was changed")
    code, e = call("POST", f"/books/{b['uuid']}/replace-asset", {"format": "ebook", "path": ebook, "importMode": mode})
    if code != 200 and "does not exist" in str(e):     # a file copied from macOS keeps accents decomposed (NFD); a typed path is composed (NFC)
        for form in ("NFD", "NFC"):
            alt = unicodedata.normalize(form, ebook)
            if alt != ebook: code, e = call("POST", f"/books/{b['uuid']}/replace-asset", {"format": "ebook", "path": alt, "importMode": mode})
            if code == 200: break
    if code != 200: sys.exit(f"book {b['uuid']} has its audio, but attaching the ebook failed: http {code} {str(e)[:300]}")
    print(b["uuid"], "| audio and ebook attached | not queued yet: run  v3.py align", b["uuid"])

def align(args):
    cfg = {}
    if opt(args, "--language"): cfg["language"] = opt(args, "--language")     # overrides the EPUB's dc:language for this run
    if opt(args, "--device"): cfg["ctcDevice"] = opt(args, "--device")
    q = "?restart=" + opt(args, "--restart") if opt(args, "--restart") else ""
    code, r = call("POST", f"/books/{args[0]}/process{q}", {"config": cfg})
    print("queued" if code in (200, 204) else f"failed: http {code} {str(r)[:300]}")

def jobs(args):
    code, js = call("GET", "/jobs"); code2, books = call("GET", "/books")
    if code != 200: sys.exit(f"http {code} {str(js)[:200]}")
    title = {b["uuid"]: b.get("title", "") for b in books} if code2 == 200 else {}
    print(f"{'book':38} {'status':9} {'stage':20} {'grade':5} {'sent%':>6} {'audio%':>6} {'min':>6}  error")
    for j in sorted(js, key=lambda j: j.get("createdAt", "")):
        s = j.get("stats") or {}; a = s.get("alignment") or {}
        f = lambda v: f"{v:6.1f}" if isinstance(v, (int, float)) else f"{'':6}"
        print(f"{(title.get(j['bookUuid']) or j['bookUuid'])[:38]:38} {j.get('status', ''):9} {str(j.get('stage') or ''):20} {str(a.get('grade') or ''):5} "
              f"{f(a.get('sentenceCoverage'))} {f(a.get('audioCoverage'))} {f((s.get('totalWallMs') or 0) / 60000)}  {(j.get('error') or '')[:70]}")

def report(args):
    code, d = call("GET", f"/books/{args[0]}/alignment-report")
    if code != 200: sys.exit(f"http {code} {str(d)[:200]}")
    s, t, items, spans = d["summary"], d["totals"], d["items"], d.get("spans", [])
    print(f"{'#':>3} {'spine item':34} {'zone':5} {'status':10} {'sentences':>9} {'matched':>8} {'interp':>6} {'unmatched':>9}  audio min")
    for it in items:
        if it["status"] == "excluded": continue
        un = sum(x["lastSentence"] - x["firstSentence"] + 1 for x in spans if x["spine"] == it["index"] and x["state"] == "unmatched")
        flag = "  <-- large part unmatched" if it["status"] == "aligned" and it["sentenceCount"] >= 50 and un > 0.2 * it["sentenceCount"] else ""
        print(f"{it['index']:3d} {os.path.basename(it['href'])[-34:]:34} {((it.get('classification') or {}).get('zone') or '')[:5]:5} {it['status']:10} "
              f"{it['sentenceCount']:9d} {it['matchedSentenceCount']:8d} {it['interpolatedSentenceCount']:6d} {un:9d}  {it['matchedSeconds'] / 60:8.0f}{flag}")
    al = [i for i in items if i["status"] == "aligned"]; n = sum(i["sentenceCount"] for i in al)
    m = sum(i["matchedSentenceCount"] for i in al); ip = sum(i["interpolatedSentenceCount"] for i in al)
    nf = [i for i in items if i["status"] == "not-found"]
    print(f"\nrun: {d['job'].get('runSeconds', 0) / 60:.1f} min, language {d['job'].get('config', {}).get('language')}  |  grade {s['grade']}")
    print(f"audio placed: {s['audioCoverage']}% of {s['audioTotalSeconds'] / 3600:.1f} h, {s['looseSeconds'] / 60:.0f} min unplaced, {t['unalignedTracks']} of {t['tracks']} tracks with no match")
    print(f"located chapters: {m} of {n} sentences matched ({100 * m / max(n, 1):.1f}%), {ip} more timed by interpolation")
    print(f"headline: {s['sentencesMatched']} of {s['sentencesTotal']} sentences. This counts every page of the EPUB, so unnarrated notes and index pull it down")
    print(f"not found: {len(nf)} items, {sum(i['sentenceCount'] for i in nf)} sentences. Check that each one is something the narrator really does not read")
    big = [(x["index"], round(x["duration"] / 60)) for x in d.get("tracks", []) if x.get("matchedSeconds", 0) == 0 and x["duration"] >= 180]
    if big: print("tracks of 3 minutes or more with nothing matched (track, minutes):", big)

if __name__ == "__main__":
    cmds = {"add": (add, 2), "align": (align, 1), "jobs": (jobs, 0), "report": (report, 1)}
    if len(sys.argv) < 2 or sys.argv[1] not in cmds or len(sys.argv) - 2 < cmds[sys.argv[1]][1]: sys.exit(__doc__)
    cmds[sys.argv[1]][0](sys.argv[2:])
