#!/usr/bin/env python3
"""Step A: EPUB -> books/<book>/text/<unit>.json, driven by books/<book>/book.json.

Each unit becomes ordered paragraphs; each paragraph is pre-split into narration ('n') and
dialogue ('d') spans using the configured quote marks (opening quote is the anchor, the closing
mark counts only when it is not an apostrophe).  Also writes attrib/<unit>.txt with every quote
numbered [n] for the speaker-attribution pass.  Usage:  extract.py <book-dir> [unit ...]
"""
import json, re, sys, zipfile, warnings
from pathlib import Path
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
warnings.filterwarnings("ignore", category=XMLParsedAsHTMLWarning)

WS = re.compile(r"[ \t\r\n ]+")
LETTER = re.compile(r"[^\W\d_]")
norm = lambda s: WS.sub(" ", s).strip()

def is_closing(t, i, close):
    prev = t[i - 1] if i > 0 else " "
    nxt = t[i + 1] if i + 1 < len(t) else ""
    if nxt and LETTER.match(nxt): return False                       # I’ll, Freddy’s
    if nxt and nxt not in " ,.;:!?–—)…’”": return False
    if LETTER.match(prev) and prev.lower() == "s" and nxt == " ":      # thugs’ cars: prefer a later strong closer
        j = i + 1
        while j < len(t) and t[j] != OPEN:
            if t[j] == close and (t[j - 1] in ",.;:!?…" or j + 1 >= len(t)): return False
            j += 1
    return True

def split_spans(text, open_q, close_q):
    global OPEN; OPEN = open_q
    spans, buf, in_q, unclosed = [], [], False, False
    for i, ch in enumerate(text):
        if not in_q and ch == open_q:
            if norm("".join(buf)): spans.append(["n", norm("".join(buf))])
            buf, in_q = [], True
        elif in_q and ch == close_q and (close_q != "’" or is_closing(text, i, close_q)):
            if norm("".join(buf)): spans.append(["d", norm("".join(buf))])
            buf, in_q = [], False
        else:
            buf.append(ch)
    if buf and norm("".join(buf)):
        spans.append(["d" if in_q else "n", norm("".join(buf))]); unclosed = in_q
    return spans, unclosed

def page_paras(zf, href, cfg, all_text=False):
    """Yield ('break',) or ('para', text, kind, cls) for one XHTML page, honouring the section rules."""
    soup = BeautifulSoup(zf.read(href).decode("utf-8"), "lxml")
    for t in soup(["script", "style"]): t.decompose()
    for br in soup("br"): br.replace_with(" ")           # "course of<br/>a single week" must not fuse words
    for sel in cfg.get("strip_selectors", []):          # e.g. "sup" (endnote markers), "img"
        for t in soup.select(sel): t.decompose()
    for sel in cfg.get("lowercase_selectors", []):      # small-caps lead-ins ("N THE VERY EARLY HOURS") -> normal case for TTS
        for t in soup.select(sel): t.string = t.get_text().lower()
    for sel in cfg.get("dropcap_selectors", []):        # calibre drop caps: <p>B</p> followed by LOOSE text "enjamin thought..." outside any <p>
        for cap in soup.select(sel):
            pieces, sib = [cap.get_text()], cap.next_sibling
            while sib is not None and not (getattr(sib, "name", None) in ("p", "h1", "h2", "h3", "h4", "h5", "h6")):
                nxt = sib.next_sibling; pieces.append(sib.get_text() if hasattr(sib, "get_text") else str(sib)); sib.extract(); sib = nxt
            cap.string = pieces[0].strip() + "".join(pieces[1:]).lstrip(); cap["class"] = cap.get("class", []) + ["dropcap-merged"]
    sec, h = cfg.get("section", {}), cfg.get("heading", {})
    htags = h.get("tags", ["h1", "h2"])
    hclasses = [h[k] for k in ("number_class", "title_class", "subtitle_class") if h.get(k)]
    empties = 0
    PH = ("p", "h1", "h2", "h3", "h4", "h5", "h6")
    def wanted(t):   # narrate anything inside a chapter: text sitting directly in list items and in
        if t.name in PH: return True     # single-cell layout boxes (sidebars) used to be invisible; multi-column data tables stay out
        if t.name in ("li", "dd") and not t.find(list(PH) + ["li", "ul", "ol"]): return True
        if t.name in ("td", "th") and not t.find(list(PH)):
            tbl = t.find_parent("table")
            if tbl is None: return False
            cells = tbl.find_all(["td", "th"]); avg = sum(len(c.get_text().split()) for c in cells) / max(1, len(cells))
            return bool(sec.get("table_cells")) or len(cells) == 1 or avg >= 12   # prose box (sentences in cells) vs data table (numbers/labels)
        return False
    for el in soup.body.find_all(wanted):
        cls = el.get("class") or []
        if not all_text and (el.name in htags or any(c in cls for c in hclasses)): continue
        if not all_text and el.name.startswith("h") and el.name not in htags and not any(c in cls for c in sec.get("subhead_classes", []) + sec.get("break_classes", [])): continue   # h3+ only survive as subheads/breaks
        if any(c in cls for c in cfg.get("skip_classes", [])): continue
        txt = norm(el.get_text())
        for s in cfg.get("strip_text", []): txt = norm(txt.replace(s, ""))
        for rx in cfg.get("strip_regex", []): txt = norm(re.sub(rx, "", txt))
        if not txt:
            if any(c in cls for c in sec.get("break_empty_classes", [])):
                empties += 1
                if empties == sec.get("break_empty_run", 3): yield ("break",)     # a RUN of blank paragraphs marks a section/voice shift; single blanks are just spacing
            continue
        empties = 0
        if sec.get("numbered_paras") and re.fullmatch(r"\d{1,3}\.", txt): yield ("break",); continue
        if sec.get("break_text_regex") and re.fullmatch(sec["break_text_regex"], txt): yield ("break",); continue
        if any(c in cls for c in sec.get("break_classes", [])) or re.fullmatch(r"[\*\s]+", txt): yield ("break",); continue
        if sec.get("stop_text_regex") and re.fullmatch(sec["stop_text_regex"], txt): return   # e.g. "Model Equations": drop the rest of the page
        pcls = el.parent.get("class") or []
        kind = "extract" if sec.get("extract_class") and sec["extract_class"] in pcls else "para"
        if any(c in cls for c in sec.get("subhead_classes", [])): kind = "subhead"     # in-chapter heading: break before, short pause after
        if any(c in cls for c in cfg.get("dialogue_classes", [])): kind = "line"          # unquoted dialogue paragraph: the whole thing is one spoken span
        if any(c in cls for c in cfg.get("block_classes", [])): kind = "block"             # indented block quotation (testimony, documents): narration spans go to the "Block" voice
        if cfg.get("block_ancestors") and el.find_parent(cfg["block_ancestors"]): kind = "block"   # e.g. anything inside <blockquote>
        yield ("para", txt, kind, cls)

WORDNUM = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}

def heading_of(zf, href, cfg):
    soup = BeautifulSoup(zf.read(href).decode("utf-8"), "lxml")
    h = cfg.get("heading", {})
    if h.get("title_class"):
        t = soup.find(class_=h["title_class"]); title = norm(t.get_text()) if t else ""
        st = soup.find(class_=h["subtitle_class"]) if h.get("subtitle_class") else None
        if st and norm(st.get_text()): title = f"{title}: {norm(st.get_text())}"
    else:
        tag = soup.find(h.get("tags", ["h1", "h2"]))
        title = norm(tag.get_text()) if tag else norm(soup.find("title").get_text().split("-", 1)[-1])
    number = ""
    if h.get("number_class"):
        n = soup.find(class_=h["number_class"]); number = norm(n.get_text()) if n else ""
        number = re.sub(r"^(chapter|part)\s+", "", number, flags=re.I)
        if number.isdigit(): number = f"Chapter {int(number)}"
        elif number.lower() in WORDNUM: number = f"Chapter {WORDNUM[number.lower()]}"
        elif number: title = f"{number.title()}: {title}" if title else number.title(); number = ""
    if h.get("split_regex"):
        m = re.match(h["split_regex"], title)
        if m: number, title = f"Chapter {roman(m.group(1))}", m.group(2)
    return number, title

def roman(s):
    if s.isdigit(): return int(s)
    v = {"I": 1, "V": 5, "X": 10, "L": 50, "C": 100, "D": 500, "M": 1000}; t = 0
    for i, c in enumerate(s): t += -v[c] if i + 1 < len(s) and v[c] < v[s[i + 1]] else v[c]
    return t

MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
def spoken_date(d):
    """'2014 30 Apr' -> '30 April 2014' (blog-archive style); anything else unchanged."""
    m = re.match(r"^(\d{4})\s+(\d{1,2})\s+([A-Za-z]{3})", d)
    if not m: return d
    import calendar
    return f"{int(m.group(2))} {calendar.month_name[MONTHS.get(m.group(3)[:3].title(), 1)]} {m.group(1)}"

def split_file_units(zf, u, cfg):
    """Yield (unit dict) per post when a spine file holds many posts: split at elements with
    split.title_class; an optional split.date_class element right after the title is spoken
    after it. Units get ids <u.id>-NN and, on the first post, u['prepend_text'] (section name)."""
    sp = u["split"]
    soup = BeautifulSoup(zf.read(u["href"]).decode("utf-8"), "lxml")
    for t in soup(["script", "style"]): t.decompose()
    for sel in cfg.get("strip_selectors", []):
        for t in soup.select(sel): t.decompose()
    d = cfg.get("dialogue"); sec = cfg.get("section", {})
    posts, cur = [], None
    for el in soup.body.find_all(["p", "div", "h1", "h2", "h3", "h4"]):
        cls = el.get("class") or []
        if sp["title_class"] in cls:
            cur = {"title": norm(el.get_text(" ")), "date": "", "paras": []}; posts.append(cur); continue
        if cur is None: continue
        if sp.get("date_class") and sp["date_class"] in cls: cur["date"] = norm(el.get_text()); continue
        if el.name == "div": continue                       # containers; their <p> children come separately
        if any(c in cls for c in cfg.get("skip_classes", [])): continue
        txt = norm(el.get_text(" "))
        for rx in cfg.get("strip_regex", []): txt = norm(re.sub(rx, "", txt))
        if not txt: continue
        if any(c in cls for c in sec.get("break_classes", [])) or re.fullmatch(r"[\*\s]+", txt): cur["paras"].append({"kind": "break"}); continue
        if el.name in ("h1", "h2", "h3", "h4") or any(c in cls for c in sp.get("subhead_classes", [])):
            cur["paras"].append({"kind": "break"}); kind = "para"
        else: kind = "extract" if sec.get("extract_class") in cls else "para"
        spans, unclosed = split_spans(txt, d["open"], d["close"]) if d else ([["n", txt]], False)
        cur["paras"].append({"kind": kind, "text": txt, "spans": spans, "unclosed": unclosed})
    for i, p in enumerate(posts, 1):
        paras = p["paras"]
        if p["date"]: paras = [{"kind": "para", "text": spoken_date(p["date"]) + ".", "spans": [["n", spoken_date(p["date"]) + "."]], "unclosed": False}, {"kind": "break"}] + paras
        out = []
        for q in paras:
            if q["kind"] == "break" and (not out or out[-1]["kind"] == "break"): continue
            out.append(q)
        while out and out[-1]["kind"] == "break": out.pop()
        while out and out[0]["kind"] == "break": out.pop(0)
        title = p["title"] + (f" ({spoken_date(p['date'])})" if p["date"] else "")
        yield {"unit": f"{u['id']}-{i:02d}", "number": "", "title": p["title"], "chapter_label": title,
               "spoken_before": ([u["spoken_before"]] if i == 1 and u.get("spoken_before") else []), "paras": out}

def extract_unit(zf, u, cfg):
    number, title = heading_of(zf, u["href"], cfg)
    number, title = u.get("number", number), u.get("title", title)
    d = cfg.get("dialogue")
    sec = cfg.get("section", {})
    paras, first = [], True
    def add_text(txt, kind="para"):
        if kind == "line": paras.append({"kind": "para", "text": txt, "spans": [["d", txt.strip("“”")]], "unclosed": False}); return
        if kind == "block":
            spans, unclosed = split_spans(txt, d["open"], d["close"]) if d else ([["n", txt]], False)
            paras.append({"kind": "para", "block": True, "text": txt, "spans": spans, "unclosed": unclosed}); return
        spans, unclosed = split_spans(txt, d["open"], d["close"]) if d else ([["n", txt]], False)
        paras.append({"kind": kind, "text": txt, "spans": spans, "unclosed": unclosed})
    for href in u.get("prepend", []):   # extra pages (epigraph, plaque): every text element counts
        for item in page_paras(zf, href, cfg, all_text=True):
            if item[0] == "para": add_text(item[1])
        if paras: paras.append({"kind": "break"})
    for item in page_paras(zf, u["href"], cfg):
        if item[0] == "break": paras.append({"kind": "break"}); continue
        _, txt, kind, cls = item
        if first and txt.upper() == title.upper(): continue          # heading repeated as a paragraph
        if sec.get("first_para_class") in cls and not first: paras.append({"kind": "break"})
        first = False
        add_text(txt, kind)
    for href in u.get("append", []):
        paras.append({"kind": "break"})
        for item in page_paras(zf, href, cfg, all_text=True):
            if item[0] == "para": add_text(item[1])
    out = []
    for p in paras:
        if p["kind"] == "break" and (not out or out[-1]["kind"] == "break"): continue
        if sec.get("merge_subheads") and p["kind"] == "subhead" and out and out[-1]["kind"] == "subhead":   # "09/22/14" + "Monday morning" -> one heading
            out[-1]["text"] = out[-1]["text"].rstrip(".") + ". " + p["text"]; continue
        out.append(p)
    while out and out[-1]["kind"] == "break": out.pop()
    sb = u.get("spoken_before", []); sb = [sb] if isinstance(sb, str) else sb
    return {"unit": u["id"], "number": number, "title": title, "chapter_label": u.get("chapter_label"), "spoken_before": sb, "paras": out}   # chapter_label: m4b chapter name when the spoken title differs

def write_attrib(doc):
    lines, n = [f"# {doc['number']} {doc['title']}".strip(), ""], 0
    for p in doc["paras"]:
        if p["kind"] == "break": lines += ["* * *", ""]; continue
        parts = []
        for k, t in p["spans"]:
            if k == "d": n += 1; parts.append(f"[{n}]‘{t}’")
            else: parts.append(t)
        lines += [" ".join(parts), ""]
    return "\n".join(lines), n

if __name__ == "__main__":
    book = Path(sys.argv[1]).resolve(); only = sys.argv[2:]
    cfg = json.load(open(book / "book.json"))
    (book / "text").mkdir(exist_ok=True); (book / "attrib").mkdir(exist_ok=True)
    expanded = []; tot_breaks = tot_paras = 0
    with zipfile.ZipFile(book / cfg["epub"]) as zf:
        for u in cfg["units"]:
            docs = list(split_file_units(zf, u, cfg)) if u.get("split") else [extract_unit(zf, u, cfg)]
            for doc in docs:
                expanded.append({"id": doc["unit"], "title": doc.get("chapter_label") or doc["title"]})
                if only and doc["unit"] not in only: continue
                (book / "text" / f"{doc['unit']}.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1))
                txt, nq = write_attrib(doc)
                (book / "attrib" / f"{doc['unit']}.txt").write_text(txt)
                chars = sum(len(p.get("text", "")) for p in doc["paras"])
                nb = sum(p["kind"] == "break" for p in doc["paras"]); nu = sum(bool(p.get("unclosed")) for p in doc["paras"])
                tot_breaks += nb; tot_paras += len(doc["paras"])
                print(f"{doc['unit']:9s} {doc['number']:10s} {doc['title'][:36]:36s} paras={sum(p['kind']=='para' for p in doc['paras']):4d} chars={chars:6d} quotes={nq:4d} breaks={nb:3d}"
                      + (f" unclosed-quotes={nu}" if nu else ""))
    if tot_paras >= 100 and tot_breaks == 0:
        print("note: no section breaks found in any chapter. If the book has scene breaks, they are marked in a way book.json does not\n"
              "      describe yet (section.break_classes, break_empty_classes, first_para_class, break_text_regex: see the README).")
    (book / "units.json").write_text(json.dumps(expanded, ensure_ascii=False, indent=1))
