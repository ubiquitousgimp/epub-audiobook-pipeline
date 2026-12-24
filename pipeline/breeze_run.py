#!/usr/bin/env python3
"""Render a whole book with the local breeze backend, one unit at a time, inside a nightly window (or --always).
  breeze_run.py <book-dir> [--first ch08] [--window 21-7] [--always] [--checks-window 23-7]
With --checks-window every unit is rendered first, and the Whisper checks (which run the fans hard), the re-rolls and the
book build happen only inside those hours; touch <book-dir>/breeze-run.checknow to start them at once. Same total work.
For each unit: synth (resumable; a fresh process per attempt), assemble, verify with Whisper, re-roll what it flags once
with another seed, assemble again. Outside the window the render is stopped (finished chunks are kept) and picked up the
next evening. The Whisper check needs WHISPER_URL (see verify.py). Progress: <book-dir>/build-breeze.log and breeze-run.json. When every unit is done it builds "<Title> (Breeze).m4b",
never the default name, so it cannot overwrite another build of the same book.
Pause: touch <book-dir>/breeze-run.pause (frees the memory within about 20 s); resume: delete that file."""
import argparse, datetime, json, os, shutil, signal, subprocess, sys, time
from pathlib import Path
ap = argparse.ArgumentParser(); ap.add_argument("book"); ap.add_argument("--first", default=""); ap.add_argument("--window", default="21-7"); ap.add_argument("--always", action="store_true"); ap.add_argument("--checks-window", default="")
a = ap.parse_args(); PIPE = Path(__file__).resolve().parent; PY = sys.executable; book = Path(a.book).resolve()
os.environ["AUDIOBOOK_BACKEND"] = "breeze"
sys.path.insert(0, str(PIPE)); import build
B = build.Book(book); LOG = book / "build-breeze.log"; STATE = book / "breeze-run.json"; h0, h1 = [int(x) for x in a.window.split("-")]
def say(m):
    with open(LOG, "a") as f: f.write(f"{datetime.datetime.now():%m-%d %H:%M:%S} RUN {m}\n")
PAUSE = book / "breeze-run.pause"       # touch this file to pause (the render process exits and frees its memory); delete it to resume
def in_window():
    if PAUSE.exists(): return False
    h = datetime.datetime.now().hour
    return a.always or (h0 <= h < h1 if h0 < h1 else (h >= h0 or h < h1))
def wait_window():
    if not in_window(): say("paused by breeze-run.pause" if PAUSE.exists() else f"outside {a.window}: paused")
    while not in_window(): time.sleep(15)
CHECKNOW = book / "breeze-run.checknow"  # with --checks-window: touch this file to start the Whisper checks right away
def in_checks():
    if not a.checks_window or CHECKNOW.exists(): return True
    c0, c1 = [int(x) for x in a.checks_window.split("-")]; h = datetime.datetime.now().hour
    return c0 <= h < c1 if c0 < c1 else (h >= c0 or h < c1)
def wait_checks():
    if not in_checks(): say(f"Whisper checks wait for the {a.checks_window} window (touch breeze-run.checknow to start them now)")
    while not in_checks(): time.sleep(30)

def run(args, env=None, guard=False):
    """Run a pipeline step. With guard, stop it when the window closes; returns None then."""
    with open(LOG, "a") as f:
        p = subprocess.Popen(["caffeinate", "-i", PY, *args], stdout=f, stderr=subprocess.STDOUT, env={**os.environ, **(env or {})})
        while p.poll() is None:
            if guard and not in_window():
                p.send_signal(signal.SIGTERM); p.wait(); return None
            time.sleep(20)
        return p.returncode
def synth(u, env=None):
    for _ in range(40):
        wait_window(); rc = run([str(PIPE / "build.py"), str(book), "synth", u], env, guard=True)
        if rc == 0: return True
        if rc not in (None, 75): say(f"{u}: synth exited {rc}"); return False
    return False
state = json.loads(STATE.read_text()) if STATE.exists() else {}
nv = len(B.cast.get("voices", {})); say(f"start: {len(B.units)} units, {nv} cast voices, window {'always' if a.always else a.window}")
if run([str(PIPE / "build.py"), str(book), "plan"]) != 0: say("plan failed"); sys.exit(1)
order = [u for u in a.first.split(",") if u] + [u for u in B.units if u not in a.first.split(",")]
if a.checks_window:               # render every unit first; the loud Whisper checks wait for the checks window
    for u in order:
        if not state.get(u, {}).get("done"): synth(u)
    say("all renders finished; checks, re-rolls and the book build follow in the checks window")
for n, u in enumerate(order):
    if state.get(u, {}).get("done"): continue
    t0 = time.time()
    if not synth(u): state[u] = {"done": False, "error": "synth"}; STATE.write_text(json.dumps(state, indent=1)); continue
    wait_checks(); run([str(PIPE / "build.py"), str(book), "assemble", u]); flagged = None; left = None
    if run([str(PIPE / "verify.py"), str(book), u, "--reroll"]) == 0:
        rows = json.loads((book / "verify-breeze.json").read_text()); flagged = sum(r["bad"] for r in rows)
        if flagged:
            synth(u, {"BREEZE_SEED": "7"}); run([str(PIPE / "build.py"), str(book), "assemble", u])
            wait_checks()
            if run([str(PIPE / "verify.py"), str(book), u]) == 0: rows = json.loads((book / "verify-breeze.json").read_text())
        left = [r["i"] for r in rows if r["bad"]]; (book / "verify-breeze").mkdir(exist_ok=True); shutil.copy(book / "verify-breeze.json", book / "verify-breeze" / f"{u}.json")
    state[u] = {"done": True, "minutes": round((time.time() - t0) / 60), "flagged_first": flagged, "still_flagged": left, "finished": f"{datetime.datetime.now():%Y-%m-%d %H:%M}"}
    STATE.write_text(json.dumps(state, indent=1)); say(f"{u} done ({n+1}/{len(order)}): flagged {flagged}, still flagged after re-roll {left}")
    if n == 0: build.push(f"{B.cfg['title']} (Breeze): first chapter {u} is ready to listen to")
bad = [u for u in order if not state.get(u, {}).get("done")]
m4b = None
if not bad:                      # every unit rendered: build the audiobook under its own name, never the default one another build may own
    try:
        import re as _re
        m4b = build.build_book(B, None, book / (_re.sub(r"[/:]", "-", B.cfg["title"]) + " (Breeze).m4b")); say(f"book built: {m4b}")
    except Exception as e: say(f"book step failed: {type(e).__name__}: {e}")
say(f"ALL DONE, problems: {bad}" if bad else "ALL DONE"); build.push(f"{B.cfg['title']} (Breeze): all {len(order)} units rendered" + (f", problems in {bad}" if bad else "") + (". Audiobook file built." if m4b else ". The audiobook file is not built yet."))
