"""Runs on the GPU machine, inside the Breeze venv:  render_breeze.py jobs.json log.jsonl
Loads the model once and writes one WAV per job. Resumable: a job whose WAV exists is skipped, and every WAV is written
whole or not at all, so a lost runtime costs only the chunk it was on. BREEZE_FAST=0 turns off the compiled fast path
(about 0.25x realtime on an L4 instead of about 1x, but 8 GB of GPU memory instead of 13 and no warm-up).
Expects the inference code in BREEZE_CODE (default /content/breeze-tts) and the weights in BREEZE_MODEL (/content/breeze-tts-2)."""
import json, os, sys, time
from pathlib import Path
CODE = os.environ.get("BREEZE_CODE", "/content/breeze-tts"); MODEL = os.environ.get("BREEZE_MODEL", "/content/breeze-tts-2")
jobs = json.load(open(sys.argv[1])); logp = os.path.abspath(sys.argv[2])
sys.path.insert(0, CODE); os.chdir(CODE)
import numpy as np, soundfile as sf, torch
from breeze_infer.runtime import load_runtime, resolve_device, set_all_seeds, update_generation_config_for_breeze
from breeze_infer.templates import get_template, prepare_inputs, select_template_name
from models.fast_streaming import FastBreezeStreamingRuntime, FastStreamingConfig
def log(d):
    with open(logp, "a") as f: f.write(json.dumps(d) + "\n")
    print(json.dumps(d), flush=True)
t0 = time.time()
tokenizer, model, audio_tokenizer = load_runtime(Path(MODEL), device=resolve_device(), attn_implementation="eager")
update_generation_config_for_breeze(model)
FAST = os.environ.get("BREEZE_FAST", "1") == "1"
config = FastStreamingConfig(max_new_tokens=1500, max_seq_len=2048, fast_all=True if FAST else None, fast_text_encoder=False, fast_backbone_prefill=False,
                             fast_backbone_decode=False, fast_depth_decoder=False, fast_codec=False, repetition_penalty=1.1)
runtime = FastBreezeStreamingRuntime(model, audio_tokenizer, config, tokenizer=tokenizer)
if FAST and runtime.fast_enabled:
    from dataclasses import replace
    from models.warmup_profile import load_warmup_profile
    tw = time.time(); profile = load_warmup_profile(Path(CODE) / "configs" / "fast.json"); profile = replace(profile, codec_chunk_frames=runtime.codec_chunk_frames)
    runtime.warmup_from_profile(profile); log({"event": "warmup", "secs": round(time.time() - tw, 1)})
log({"event": "loaded", "fast": FAST, "secs": round(time.time() - t0, 1), "sr": runtime.sample_rate, "gpu_gb": round(torch.cuda.max_memory_allocated() / 2**30, 2)})
todo = [j for j in jobs if not Path(j["out"]).exists()]; done = 0; audio = 0.0; tr = time.time()
for j in todo:
    out = Path(j["out"]); out.parent.mkdir(parents=True, exist_ok=True)
    req = {"id": j["id"], "text": j["text"], "speaker": "S0"}
    if j.get("instruction"): req["instruction"] = j["instruction"]
    if j.get("ref_audio"): req["ref_audio_path"] = j["ref_audio"]; req["ref_text"] = j["ref_text"]
    seed = int(j.get("seed", 42)); t = time.time()
    try:
        set_all_seeds(seed)
        inputs = prepare_inputs(tokenizer, audio_tokenizer, model, [req], get_template(select_template_name(req)),
                                guidance_scale=float(j.get("cfg", 1.0)), guidance_scale_ref=None, guidance_scale_ins=None)
        parts = []
        for ch in runtime.iter_audio_chunks(inputs, request_id=j["id"], seed=seed):
            a = ch.audio; a = a.detach().float().cpu().numpy() if hasattr(a, "detach") else np.asarray(a)
            parts.append(a.reshape(-1))
        a = np.concatenate(parts); tmp = out.with_name(out.stem + ".part.wav"); sf.write(tmp, a, runtime.sample_rate, subtype="PCM_16"); os.replace(tmp, out)
        done += 1; audio += len(a) / runtime.sample_rate; el = time.time() - tr
        log({"id": j["id"], "chars": len(j["text"]), "secs": round(time.time() - t, 2), "audio_s": round(len(a) / runtime.sample_rate, 2),
             "done": f"{done}/{len(todo)}", "x_rt": round(audio / el, 2), "eta_min": round((len(todo) - done) * el / done / 60)})
    except Exception as e:
        log({"id": j["id"], "error": f"{type(e).__name__}: {e}"[:500]})
log({"event": "done", "rendered": done, "of": len(todo), "audio_min": round(audio / 60, 1), "secs": round(time.time() - t0, 1)})
