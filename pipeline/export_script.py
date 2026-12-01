#!/usr/bin/env python3
"""Export the durable, model-independent master script: books/<book>/master/<id>.script.json.
Every narration/dialogue segment in order with its speaker, the cast (gender/age/description/
line counts), the lexicon and the pause scheme. Nothing in it depends on the TTS model.
Usage: export_script.py <book-dir>"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent)); import build
book = build.Book(sys.argv[1]); cast = book.cast_kokoro      # top level of cast.json: the Kokoro cast plus cast_info, whatever backend the book renders with
lex = json.load(open(book.dir / "lexicon.json")) if (book.dir / "lexicon.json").exists() else {}
segments, counts = [], {}
for u in book.units:
    doc = json.load(open(book.text / f"{u}.json")); sp = book.scripts / f"{u}.json"
    speakers = json.load(open(sp))["speakers"] if sp.exists() else {}; qn = 0
    for pi, p in enumerate(doc["paras"]):
        if p["kind"] == "break": segments.append({"unit": u, "para": pi, "kind": "section_break"}); continue
        for k, t in p["spans"]:
            if k == "d":
                qn += 1; who = speakers.get(str(qn), "unknown" if speakers else "narrator")
                if who in build.NARRATOR_KEYS: who = "narrator"
                segments.append({"unit": u, "para": pi, "kind": "dialogue", "speaker": who, "text": t})
            else: segments.append({"unit": u, "para": pi, "kind": "narration", "speaker": "narrator", "text": t})
            counts[segments[-1]["speaker"]] = counts.get(segments[-1]["speaker"], 0) + 1
out = {"book": book.id, "title": book.cfg["title"], "author": book.cfg["author"], "schema": 1,
 "note": "speaker 'narrator' includes the first-person narrator's own lines; section_break = ornament/numbered-section pause",
 "units": [{"unit": u, "number": json.load(open(book.text / f"{u}.json"))["number"], "title": json.load(open(book.text / f"{u}.json"))["title"]} for u in book.units],
 "cast": {s: dict(cast.get("cast_info", {}).get(s, {}), lines=n, kokoro_voice=cast.get("voices", {}).get(s, {}).get("voice")) for s, n in sorted(counts.items(), key=lambda x: -x[1])},
 "narrator_kokoro_voice": cast.get("narrator", {}).get("voice"),
 "lexicon_ipa": {k: v for k, v in lex.items() if not k.startswith("_")},
 "pauses_s": {"within_span": build.P_WITHIN, "same_voice": build.P_SAME, "voice_change": build.P_CHANGE, "paragraph": build.P_PARA, "section_break": build.P_BREAK, "chapter_title": build.P_TITLE},
 "segments": segments}
(book.dir / "master").mkdir(exist_ok=True)
Path(book.dir / "master" / f"{book.id}.script.json").write_text(json.dumps(out, ensure_ascii=False, indent=1))
print(f"{book.id}: {len(segments)} segments, {len(counts)} speakers, {sum(len(s.get('text','')) for s in segments)} chars -> master/{book.id}.script.json")
