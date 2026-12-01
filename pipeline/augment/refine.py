"""For each insertion time, find the quietest 60 ms point within ±0.45 s using a short decode around it."""
import json, sys, subprocess, numpy as np
S = sys.argv[1]; loc = json.load(open(f"{S}/locations.json")); src = f"{S}/original.m4b"; SR = 8000
times = sorted({v["abs_end"] for v in loc.values() if v.get("found")})
best = {}
for t in times:
    a = np.frombuffer(subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0, t - 0.45):.3f}", "-t", "0.9", "-i", src, "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"], capture_output=True).stdout, np.int16).astype(np.float32)
    if len(a) < SR * 0.3: best[t] = t; continue
    w = int(0.06 * SR); e = np.convolve(a * a, np.ones(w), "valid"); k = int(np.argmin(e)) + w // 2
    best[t] = round(max(0, t - 0.45) + k / SR, 3)
for v in loc.values():
    if v.get("found"): v["cut"] = best[v["abs_end"]]
json.dump(loc, open(f"{S}/locations.json", "w"), ensure_ascii=False, indent=1)
d = [abs(best[t] - t) for t in times]; print(f"{len(times)} insertion points; moved by median {np.median(d)*1000:.0f} ms, max {max(d)*1000:.0f} ms")
