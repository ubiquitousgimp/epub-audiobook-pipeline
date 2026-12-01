"""Usage: splice.py <work-dir>  inserts clips/ into original.m4b at each plan.json cut time"""
import sys, json, subprocess, numpy as np, soundfile as sf
S = sys.argv[1]; SR = 44100; src = f"{S}/original.m4b"
plan = json.load(open(f"{S}/plan.json"))
groups = {}
for k, v in sorted(plan.items(), key=lambda x: int(x[0])): groups.setdefault(v["cut"], []).append(k)
cuts = sorted(groups)
# narrator speech loudness (RMS of active frames) from a 10-minute sample
nar = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-ss", "3200", "-t", "600", "-i", src, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True).stdout, np.int16).astype(np.float32) / 32768
def active_rms(a, fr=2048):
    f = a[: len(a) // fr * fr].reshape(-1, fr); r = np.sqrt((f ** 2).mean(1)); thr = np.percentile(r, 60) * 0.25
    return float(np.sqrt((f[r > thr] ** 2).mean()))
target = active_rms(nar); print(f"narrator active RMS {20*np.log10(target):.1f} dBFS", flush=True)
def note_pcm(keys):
    parts = [np.zeros(int(0.35 * SR), np.float32)]
    for j, k in enumerate(keys):
        a, sr = sf.read(f"{S}/clips/{k}.wav", dtype="float32")
        a = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-f", "f32le", "-ar", str(sr), "-ac", "1", "-i", "-", "-ar", str(SR), "-f", "f32le", "-"], input=a.tobytes(), capture_output=True).stdout, np.float32)
        a = a * (target / max(active_rms(a, 1024), 1e-6)); pk = np.abs(a).max()
        if pk > 0.89: a *= 0.89 / pk
        parts += [a, np.zeros(int((0.3 if j < len(keys) - 1 else 0.45) * SR), np.float32)]
    m = np.concatenate(parts); st = np.repeat(m[:, None], 2, 1)
    return (np.clip(st, -1, 1) * 32767).astype("<i2").tobytes(), len(m) / SR
dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", src, "-map", "0:a", "-ac", "2", "-ar", str(SR), "-f", "s16le", "-"], stdout=subprocess.PIPE)
enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(SR), "-ac", "2", "-i", "-", "-c:a", "aac", "-b:a", "128k", f"{S}/augmented_audio.m4a"], stdin=subprocess.PIPE)
pos = 0; ci = 0; added = []; BS = 4                                  # bytes per stereo s16 frame
while True:
    buf = dec.stdout.read(SR * BS * 10)
    if not buf: break
    n = len(buf) // BS; off = 0
    while ci < len(cuts) and int(round(cuts[ci] * SR)) < pos + n:
        cut_s = int(round(cuts[ci] * SR)) - pos
        enc.stdin.write(buf[off * BS: cut_s * BS]); off = cut_s
        pcm, dur = note_pcm(groups[cuts[ci]]); enc.stdin.write(pcm); added.append((cuts[ci], dur)); ci += 1
        if ci % 100 == 0: print(ci, "insertions", flush=True)
    enc.stdin.write(buf[off * BS:]); pos += n
enc.stdin.close(); enc.wait(); dec.wait()
json.dump(added, open(f"{S}/added.json", "w")); print(f"done: {ci} insertions, {sum(d for _, d in added)/60:.1f} min added", flush=True)
