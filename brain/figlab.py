"""The image analyser: reads every figure of the books, records what it is and what can be seen in it, and makes image questions that
ask the student to analyse the picture rather than recall a label.

What is read from a figure, and where each part comes from:

  kind, region      the vision model looks at the pixels alone (radiograph, CT or MRI, histology, clinical photo, ECG, diagram …)
  features          what the vision model says is visible. Each one is then compared with the book's own words for that figure
                    (its caption and the text of its page) and marked "in the book" or "analyser only". Only the first kind is ever asked.
  key               what the figure shows, in the book's own words: its caption without the figure number. Never written by a model.
  stats             measured from the pixels (size, colour or greyscale, background), used to catch a wrong "kind".

A question on a figure has up to three steps: (1) which description fits this image, among descriptions of other images of the same kind;
(2) which of these features can be seen in it, among features of other images; (3) an exam question from the bank on the same thing.
Every option and every answer is the book's or the bank's. The analyser decides only which figures are alike enough to be good wrong options.

Other analysers can be added to ANALYSERS (for example MONAI bundles for real scans, once that library and its trained models are installed):
each takes the image and what is known so far and returns more features.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import time
import uuid
from collections import Counter
from pathlib import Path

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import bank, kag, kb, llm, migrate
from .config import CFG
from .memory import store
from .tests import _owner

migrate.run()
VER = "2"
store.x("""CREATE TABLE IF NOT EXISTS fig_info(chunk_id INTEGER PRIMARY KEY, doc_id INTEGER, subject TEXT, ver TEXT, kind TEXT DEFAULT '', region TEXT DEFAULT '', shows TEXT DEFAULT '',
    features TEXT DEFAULT '[]', key TEXT DEFAULT '', stats TEXT DEFAULT '{}', agree REAL DEFAULT 0, usable INTEGER DEFAULT 0, status TEXT DEFAULT 'draft', reviewer TEXT DEFAULT '',
    error TEXT DEFAULT '', created REAL, edited REAL DEFAULT 0)""")
store.x("CREATE INDEX IF NOT EXISTS fig_info_k ON fig_info(kind, usable)")
store.x("""CREATE TABLE IF NOT EXISTS fq_try(token TEXT PRIMARY KEY, owner TEXT, chunk_id INTEGER, subject TEXT, steps TEXT, at INTEGER DEFAULT 0, results TEXT DEFAULT '[]', created REAL, finished REAL DEFAULT 0)""")
store.x("CREATE INDEX IF NOT EXISTS fq_try_owner ON fq_try(owner, created)")

KINDS = {"radiograph": "X-ray", "ct_or_mri": "CT or MRI", "ultrasound": "Ultrasound", "histology": "Microscopy", "clinical_photo": "Clinical photo", "gross_specimen": "Specimen",
         "ecg_or_trace": "ECG or tracing", "endoscopy_or_fundus": "Endoscopy or fundus", "diagram": "Diagram", "graph_or_chart": "Graph or chart", "flowchart_or_table": "Flowchart or table",
         "not_medical": "Not a medical figure"}
FAMILY = {"radiograph": "scan", "ct_or_mri": "scan", "ultrasound": "scan", "gross_specimen": "photo", "clinical_photo": "photo", "endoscopy_or_fundus": "photo"}   # kinds close enough to share wrong options
fam = lambda k: FAMILY.get(k, k)
ASKABLE = ("radiograph", "ct_or_mri", "ultrasound", "histology", "clinical_photo", "gross_specimen", "ecg_or_trace", "endoscopy_or_fundus", "diagram")
SCHEMA = {"type": "object", "properties": {"kind": {"type": "string", "enum": list(KINDS)}, "region": {"type": "string"}, "shows": {"type": "string"},
                                           "features": {"type": "array", "items": {"type": "string"}}, "medical": {"type": "boolean"}}, "required": ["kind", "region", "shows", "features", "medical"]}
LOOK = """You are looking at one figure from a medical textbook. Report only what is visible in the image itself.
kind: the type of image. region: the organ or body region shown (1 to 4 words). shows: one plain sentence saying what the image shows.
features: 2 to 5 short visible features a student should notice (each at most 8 words, concrete: a shape, colour, position, pattern or labelled part).
Do not name a diagnosis unless it is written in the image.
medical: true only if the main subject is the body itself or a study of it: anatomy, tissue, cells, a scan, a tracing, a lesion or sign on a patient, a specimen,
or a scientific drawing of these. false for an everyday scene, a person doing an activity, a portrait, equipment, a building, a logo or a decoration."""
_job = {"running": False, "done": 0, "total": 0, "now": "", "error": "", "finished": 0.0}
_W = re.compile(r"[a-z][a-z\-]{3,}")
_STOP = {"with", "from", "that", "this", "showing", "shows", "show", "shown", "figure", "image", "view", "which", "there", "their", "other", "into", "have", "been", "were", "also", "note", "seen", "panel", "left", "right",
         "upper", "lower", "large", "small", "multiple", "several", "area", "areas", "visible", "present", "within", "above", "below"}


_TITLE = re.compile(r"^((?:[A-Z][\w’'\-]*)(?:\s+(?:[A-Z0-9][\w’'\-]*|of|and|the|in|by|a|an|to|for|on|with|vs\.?|versus))*\??)\s+(?=(?:\([a-z]\)\s+)?(?:The|A|An|This|These|Those|In|Each|Both|Two|Three|Four|Five|Six|There|When|As|At|During|Some|Most|Many)\s+\w)")
# ---------------------------------------------------------------- the three sources of information about a figure
def _stats(path: Path) -> dict:
    """Measured from the pixels: how big, whether it is colour, how much is plain background."""
    from PIL import Image
    im = Image.open(path).convert("RGB")
    w, h = im.size
    small = im.resize((64, 64))
    px = list(small.getdata())
    sat = sum(max(p) - min(p) for p in px) / len(px)
    white = sum(1 for p in px if min(p) > 235) / len(px)
    dark = sum(1 for p in px if max(p) < 40) / len(px)
    return {"w": w, "h": h, "grey": sat < 14, "white": round(white, 2), "dark": round(dark, 2)}


def _key(caption: str) -> str:
    """What the figure shows, in the book's words: the caption without its number, cut at the first full sentence."""
    t = re.sub(r"\s+", " ", caption or "").strip()
    t = re.sub(r"\(\s*(?:photo\s*)?credit\s*:[^)]*\)", "", t, flags=re.I)              # "(credit: Author / Wikimedia Commons)" is a credit, not part of what the picture shows
    t = re.sub(r"\s*\b(?:credit|source|courtesy)\s*:.*$", "", t, flags=re.I).strip()
    t = re.sub(r"\s*[-–—,;]?\s*(?:Wikimedia Commons|Wikipedia)\b.*$", "", t).strip()
    t = re.sub(r"^(?:fig(?:ure)?|plate)\.?\s*[\dA-Za-z]+(?:[.\-–:]\d+)*[a-z]?\s*[.:)\-–]?\s*", "", t, flags=re.I)
    t = re.sub(r"^(.{3,60}?)\s+\1\b.*$", r"\1", t, flags=re.I)                       # "Varicose Veins Varicose veins are…": the title printed twice is the description
    t = re.split(r"(?<=[a-z\)])\.\s+(?=[A-Z(])|\s+\((?:See|Courtesy|From|Reproduced|Adapted|Used)\b|\s+(?:Figure|Fig\.)\s*\d", t)[0]
    t = re.sub(r"\s+\d{2,4}\s+", " ", t).strip(" .;:,-")
    m = _TITLE.match(t)                                 # "Parts of a Neuron The major parts of…": a title run into its sentence; the title is the description
    if m and len(m.group(1)) >= 12:
        t = m.group(1)
    if not (12 <= len(t) <= 150) or len(t.split()) < 2 or not re.search(r"[a-z]{4}", t):
        return ""
    return t[0].upper() + t[1:]


def _book_words(chunk: dict) -> str:
    """The book's own words for a figure: its caption, its printed labels and the text of its page."""
    ann = json.loads(chunk["ann"] or "{}")
    page = " ".join(r["text"] for r in store.q("SELECT text FROM kb_chunks WHERE doc_id=? AND loc=? AND img='' LIMIT 12", (chunk["doc_id"], chunk["loc"])))
    labels = " ".join(l.get("t", "") for l in (ann.get("labels") or []) if isinstance(l, dict))
    return re.sub(r"[^a-z0-9 \-]+", " ", f"{ann.get('caption') or ''} {labels} {page}".lower())


def _in_book(phrase: str, book: str) -> bool:
    words = [w for w in _W.findall(phrase.lower()) if w not in _STOP]
    if not words:
        return False
    hit = sum(1 for w in words if w[: max(4, len(w) - 3)] in book)
    return hit / len(words) >= 0.67


async def _vision(img: bytes, known: dict) -> dict:
    """The built-in analyser: the local vision model, given the pixels and nothing else."""
    raw = await llm.chat_json(LOOK, SCHEMA, model=CFG["vision_model"], images=[img], temperature=0.0, max_tokens=320)
    feats = [re.sub(r"\s+", " ", str(f)).strip(" .")[:80] for f in (raw.get("features") or []) if str(f).strip()][:5]
    if raw.get("medical") is False:
        raw["kind"] = "not_medical"
    return {"kind": raw.get("kind") if raw.get("kind") in KINDS else "", "region": str(raw.get("region") or "")[:40].strip(), "shows": str(raw.get("shows") or "")[:220].strip(), "features": feats}


ANALYSERS = [("vision", _vision)]          # (name, async fn(image bytes, what is known so far) -> dict with any of kind, region, shows, features)


async def analyse(chunk_id: int, force: bool = False) -> dict | None:
    r = store.q("SELECT c.id, c.doc_id, c.subject, c.loc, c.img, c.ann, d.verified FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.id=? AND c.img<>''", (chunk_id,))
    if not r:
        return None
    c = dict(r[0])
    old = store.q("SELECT status, edited, ver FROM fig_info WHERE chunk_id=?", (chunk_id,))
    if old and not force and (old[0]["ver"] == VER or old[0]["edited"] or old[0]["status"] == "approved"):
        return info(chunk_id)
    path = kb.DIR / "img" / str(c["doc_id"]) / c["img"]
    ann = json.loads(c["ann"] or "{}")
    known: dict = {"kind": "", "region": "", "shows": "", "features": []}
    err = ""
    try:
        st = await asyncio.to_thread(_stats, path)
        data = await asyncio.to_thread(path.read_bytes)
        for _, fn in ANALYSERS:
            got = await fn(data, known)
            for k in ("kind", "region", "shows"):
                known[k] = known[k] or got.get(k) or ""
            known["features"] += [f for f in got.get("features") or [] if f not in known["features"]]
    except Exception as e:
        st, err = {}, f"{e.__class__.__name__}: {e}"[:160]
    if st and known["kind"] in ("radiograph", "ct_or_mri", "ultrasound") and not st.get("grey"):
        known["kind"] = "diagram" if st.get("white", 0) > 0.35 else known["kind"]            # a "scan" in full colour on white paper is a drawing
    book = _book_words(c)
    feats = [{"t": f, "book": _in_book(f, book)} for f in known["features"]]
    key = _key(ann.get("caption") or "")
    agree = round(sum(1 for w in set(_W.findall(known["shows"].lower())) - _STOP if w[: max(4, len(w) - 3)] in book) / max(1, len(set(_W.findall(known["shows"].lower())) - _STOP)), 2)
    usable = int(bool(key) and known["kind"] in ASKABLE and not err and min(st.get("w", 0), st.get("h", 0)) >= 250)
    store.x("INSERT OR REPLACE INTO fig_info(chunk_id,doc_id,subject,ver,kind,region,shows,features,key,stats,agree,usable,status,reviewer,error,created,edited) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0)",
            (chunk_id, c["doc_id"], c["subject"], VER if not err else "", known["kind"], known["region"], known["shows"], json.dumps(feats), key, json.dumps(st), agree, usable, "draft", "", err, time.time()))
    return info(chunk_id)


def info(chunk_id: int) -> dict:
    r = store.q("SELECT f.*, c.loc, c.img, c.ann, d.name doc, d.verified FROM fig_info f JOIN kb_chunks c ON c.id=f.chunk_id JOIN kb_docs d ON d.id=f.doc_id WHERE f.chunk_id=?", (chunk_id,))
    if not r:
        raise LookupError("That figure has not been analysed.")
    d = dict(r[0])
    d["features"], d["stats"] = json.loads(d["features"] or "[]"), json.loads(d["stats"] or "{}")
    d["caption"] = (json.loads(d.pop("ann") or "{}").get("caption") or "")
    d["image"] = f"/kbimg/{d['doc_id']}/{d['img']}"
    d["kind_name"] = KINDS.get(d["kind"], "Not read yet")
    return d


# ---------------------------------------------------------------- the background run: every figure, verified books first
def pending() -> int:
    return store.q("SELECT COUNT(*) n FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.img<>'' AND d.status='ready' AND c.id NOT IN (SELECT chunk_id FROM fig_info WHERE ver=? OR edited>0 OR status='approved')", (VER,))[0]["n"]


async def run(limit: int = 40) -> None:
    """Analyses the next figures that have not been read by this version of the analyser. Called by the supervisor; safe to call again."""
    if _job["running"]:
        return
    ids = [r[0] for r in store.q(
        "SELECT c.id FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.img<>'' AND d.status='ready' AND c.id NOT IN (SELECT chunk_id FROM fig_info WHERE ver=? OR edited>0 OR status='approved' OR error<>'') "
        "ORDER BY d.verified DESC, (c.ann LIKE '%\"caption\": \"\"%') ASC, c.id LIMIT ?", (VER, limit))]
    if not ids:
        return
    store.x("DELETE FROM fig_info WHERE chunk_id NOT IN (SELECT id FROM kb_chunks WHERE img<>'')")        # figures of a source that was removed or read again
    _job.update(running=True, done=0, total=len(ids), now="", error="")
    try:
        for i in ids:
            await kag.yield_to_student()              # a student's question goes before a figure
            kag.hold(90)                              # the vision model cannot get a turn while the background reader keeps the other model busy
            try:
                got = await analyse(i)
                _job["now"] = (got or {}).get("key", "")[:60]
            except Exception as e:
                _job["error"] = str(e)[:160]
            _job["done"] += 1
        try:
            _job["now"] = "Chest X-rays: specialist model"
            await scan_batch()
        except Exception as e:
            _job["error"] = f"scan model: {e}"[:160]
    finally:
        kag.hold(0)
        _job.update(running=False, now="", finished=time.time())


# ---------------------------------------------------------------- specialist scan models (brain/scanlab.py), run as a separate program
_CHEST = re.compile(r"\b(chest|lung|lungs|thorax|thoracic|pulmonary|heart|cardiac|mediastin|rib|ribs|pleura)", re.I)
_scan_ok: dict | None = None
ROOT = Path(__file__).resolve().parent.parent


async def scan_available() -> dict:
    """Which specialist models can run here. Asked once: it starts a separate Python, so the app itself never loads PyTorch."""
    global _scan_ok
    if _scan_ok is None:
        try:
            import sys
            pr = await asyncio.create_subprocess_exec(sys.executable, "-m", "brain.scanlab", "available", cwd=str(ROOT), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
            out, _ = await asyncio.wait_for(pr.communicate(), 120)
            _scan_ok = json.loads(out.decode().strip().splitlines()[-1])
        except Exception:
            _scan_ok = {}
    return _scan_ok


async def scan_batch(limit: int = 40) -> int:
    """Chest X-rays the vision step has found are also read by the chest model. Its findings are kept with the figure for the admin to see;
    one it is fairly sure of becomes a candidate feature, and like every feature it is asked only if the book's words for the figure say the same."""
    if not (await scan_available()).get("chest"):
        return 0
    rows = [dict(r) for r in store.q("SELECT f.chunk_id, f.doc_id, f.region, f.shows, f.features, f.stats, c.img, c.ann, c.loc FROM fig_info f JOIN kb_chunks c ON c.id=f.chunk_id "
                                     "WHERE f.kind='radiograph' AND f.error='' AND f.stats NOT LIKE '%\"scan\"%' LIMIT 400")]
    todo = []
    for r in rows:
        cap = json.loads(r["ann"] or "{}").get("caption") or ""
        if _CHEST.search(f"{r['region']} {r['shows']} {cap}"):
            todo.append(r)
        else:
            st = json.loads(r["stats"] or "{}"); st["scan"] = {"task": "", "note": "Not a chest film: no specialist model for this kind of scan yet."}
            store.x("UPDATE fig_info SET stats=? WHERE chunk_id=?", (json.dumps(st), r["chunk_id"]))
    todo = todo[:limit]
    if not todo:
        return 0
    import sys
    by_path = {str(kb.DIR / "img" / str(r["doc_id"]) / r["img"]): r for r in todo}
    pr = await asyncio.create_subprocess_exec(sys.executable, "-m", "brain.scanlab", "chest", *by_path, cwd=str(ROOT), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    out, _ = await asyncio.wait_for(pr.communicate(), 900)
    n = 0
    for line in out.decode().splitlines():
        try:
            got = json.loads(line)
        except ValueError:
            continue
        r = by_path.get(got.get("path"))
        if not r:
            continue
        st = json.loads(r["stats"] or "{}")
        st["scan"] = {"task": "chest", "model": got.get("model", ""), "findings": got.get("findings", []), "error": got.get("error", "")}
        feats = json.loads(r["features"] or "[]")
        book = _book_words({"ann": r["ann"], "doc_id": r["doc_id"], "loc": r["loc"]})
        for f in got.get("findings", []):
            if f["p"] >= 0.62 and not any(x["t"].lower() == f["name"].lower() for x in feats):
                feats.append({"t": f["name"], "book": _in_book(f["name"], book), "by": "chest model"})
        store.x("UPDATE fig_info SET stats=?, features=? WHERE chunk_id=?", (json.dumps(st), json.dumps(feats), r["chunk_id"]))
        n += 1
    return n


def rekey() -> int:
    """Works the description out again from each caption (no image is read again). Run after the caption rule changes; figures a person edited are left alone."""
    n = 0
    for r in store.q("SELECT f.chunk_id, f.kind, f.key, f.error, f.stats, c.ann FROM fig_info f JOIN kb_chunks c ON c.id=f.chunk_id WHERE f.edited=0"):
        key = _key(json.loads(r["ann"] or "{}").get("caption") or "")
        if key != r["key"]:
            st = json.loads(r["stats"] or "{}")
            store.x("UPDATE fig_info SET key=?, usable=? WHERE chunk_id=?", (key, int(bool(key) and r["kind"] in ASKABLE and not r["error"] and min(st.get("w", 0), st.get("h", 0)) >= 250), r["chunk_id"]))
            n += 1
    return n


def summary() -> dict:
    c = store.q("SELECT COUNT(*) n, COALESCE(SUM(usable),0) u, COALESCE(SUM(status='approved'),0) a, COALESCE(SUM(error<>''),0) e FROM fig_info")[0]
    return {"read": c["n"], "usable": c["u"], "approved": c["a"], "failed": c["e"], "pending": pending(), "job": dict(_job)}


# ---------------------------------------------------------------- questions
def _pool(subject: str) -> list[dict]:
    rows = store.q("SELECT f.chunk_id, f.doc_id, f.kind, f.region, f.key, f.features, f.status, f.reviewer, c.loc, c.loc_n, c.img, d.name doc, COALESCE(k.skill,'') skill FROM fig_info f JOIN kb_chunks c ON c.id=f.chunk_id JOIN kb_docs d ON d.id=f.doc_id LEFT JOIN kb_topic k ON k.chunk_id=f.chunk_id "
                   "WHERE f.usable=1 AND f.status<>'rejected' AND d.verified=1 AND d.status='ready' AND f.subject=?", (subject,))
    out = []
    for r in rows:
        d = dict(r)
        d["features"] = [f["t"] for f in json.loads(d["features"] or "[]") if f.get("book")]
        out.append(d)
    return out


def subjects() -> list[dict]:
    rows = store.q("SELECT f.subject, f.kind, COUNT(*) n FROM fig_info f JOIN kb_docs d ON d.id=f.doc_id WHERE f.usable=1 AND f.status<>'rejected' AND d.verified=1 GROUP BY 1,2")
    per: dict[str, dict] = {}
    for r in rows:
        s = per.setdefault(r["subject"], {"subject": r["subject"], "figures": 0, "kinds": {}})
        s["figures"] += r["n"]
        s["kinds"][r["kind"]] = r["n"]
    return [s for s in sorted(per.values(), key=lambda x: -x["figures"]) if s["figures"] >= 4]


def _alike(a: str, b: str) -> bool:
    wa, wb = set(_W.findall(a.lower())) - _STOP, set(_W.findall(b.lower())) - _STOP
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.6


def _options(right: str, others: list[str], n: int = 3) -> tuple[list[list[str]], str] | None:
    picks: list[str] = []
    for o in others:
        if o and not _alike(o, right) and not any(_alike(o, p) for p in picks):
            picks.append(o)
        if len(picks) >= n:
            break
    if len(picks) < n:
        return None
    opts = [right] + picks
    random.shuffle(opts)
    return [["ABCD"[i], o] for i, o in enumerate(opts)], "ABCD"[opts.index(right)]


def _bank_step(fig: dict, subject: str) -> dict | None:
    """An exam question on the same thing the figure shows, so the student applies what they recognised."""
    words = [w for w in _W.findall(fig["key"].lower()) if w not in _STOP and len(w) >= 5]
    if len(words) < 2:
        return None
    try:
        hits = bank.search(fig["key"], limit=8, need_explanation=True, subject=subject)
    except Exception:
        return None
    for h in hits:
        text = (h.get("stem", "") + " " + str(h.get("options", ""))).lower()            # the question itself must be about it, not just its explanation
        if sum(1 for w in set(words) if w[: max(5, len(w) - 3)] in text) >= max(2, round(len(set(words)) * 0.6)):
            opts = h.get("options")
            opts = json.loads(opts) if isinstance(opts, str) else opts
            if isinstance(opts, dict):
                opts = [[k, v] for k, v in sorted(opts.items())]
            elif isinstance(opts, list) and opts and isinstance(opts[0], str):
                opts = [["ABCDE"[i], o] for i, o in enumerate(opts)]
            ans = str(h.get("answer", "")).strip().upper()[:1]
            if not opts or ans not in [o[0] for o in opts]:
                continue
            return {"type": "apply", "ask": h["stem"], "options": opts, "answer": ans, "why": (h.get("explanation") or "")[:900], "qid": h.get("id", 0)}
    return None


def make(owner: str, subject: str = "", kind: str = "") -> dict:
    owner = _owner(owner)
    subs = subjects()
    if not subs:
        raise LookupError("No figure of a verified book has been analysed yet. This happens by itself after a book is added; see Admin → Processing.")
    if not subject or subject not in [s["subject"] for s in subs]:
        subject = subs[0]["subject"]
    pool = _pool(subject)
    cand = [f for f in pool if not kind or f["kind"] == kind]
    by_kind = Counter(fam(f["kind"]) for f in pool)
    cand = [f for f in cand if by_kind[fam(f["kind"])] >= 4]
    if not cand:
        raise LookupError("There are not enough analysed figures of that kind in this subject yet.")
    recent = {r[0] for r in store.q("SELECT chunk_id FROM fq_try WHERE owner=? ORDER BY created DESC LIMIT 60", (owner,))}
    fresh = [f for f in cand if f["chunk_id"] not in recent] or cand
    random.shuffle(fresh)
    fresh.sort(key=lambda f: (f["status"] != "approved", f["kind"] == "diagram"))        # checked figures first, then real images before drawings
    for fig in fresh[:12]:
        same = [f for f in pool if fam(f["kind"]) == fam(fig["kind"]) and f["chunk_id"] != fig["chunk_id"] and not (f["doc_id"] == fig["doc_id"] and f["loc"] == fig["loc"])
                and "credit" not in f["key"].lower()]
        # wrong answers come from the same kind of picture when there are enough of them, so a specimen is tested against
        # other specimens; then the same topic, the same body region, the same book, and nearby pages come first.
        exact = [f for f in same if f["kind"] == fig["kind"]]
        if len(exact) >= 3:
            same = exact
        same.sort(key=lambda f: (f.get("skill") != fig.get("skill") or not fig.get("skill"), (f.get("region") or "") != (fig.get("region") or ""),
                                 f["doc_id"] != fig["doc_id"], abs((f["loc_n"] or 0) - (fig["loc_n"] or 0)) + random.random() * 6))
        got = _options(fig["key"], [f["key"] for f in same[:24]])
        if not got:
            continue
        steps = [{"type": "recognise", "ask": "Which description fits this image?", "options": got[0], "answer": got[1], "why": ""}]
        if fig["features"]:
            mine = random.choice(fig["features"])
            others = [t for f in same[:30] for t in f["features"] if not any(_alike(t, x) for x in fig["features"])]
            random.shuffle(others)
            g2 = _options(mine, others)
            if g2:
                steps.append({"type": "notice", "ask": "Which of these can be seen in this image?", "options": g2[0], "answer": g2[1], "why": ""})
        b = _bank_step(fig, subject)
        if b:
            steps.append(b)
        token = uuid.uuid4().hex[:18]
        store.x("INSERT INTO fq_try(token,owner,chunk_id,subject,steps,created) VALUES(?,?,?,?,?,?)", (token, owner, fig["chunk_id"], subject, json.dumps(steps), time.time()))
        return _view(token, owner)
    raise LookupError("Could not make a question from the analysed figures of this subject yet.")


def _view(token: str, owner: str) -> dict:
    r = store.q("SELECT * FROM fq_try WHERE token=? AND owner=?", (token, owner))
    if not r:
        raise LookupError("That image question was not found.")
    t = dict(r[0])
    steps, results = json.loads(t["steps"]), json.loads(t["results"])
    f = info(t["chunk_id"])
    done = t["at"] >= len(steps)
    out = {"token": token, "image": f["image"], "kind": f["kind"], "kind_name": f["kind_name"], "subject": t["subject"], "n": len(steps), "at": t["at"], "done": done,
           "checked": f["status"] == "approved", "reviewer": f["reviewer"], "results": results, "stats": stats(owner), "subjects": subjects(),
           "names": {"recognise": "Recognise", "notice": "Look closer", "apply": "Apply it"}, "plan": [s["type"] for s in steps]}
    if not done:
        s = steps[t["at"]]
        out["step"] = {"type": s["type"], "ask": s["ask"], "options": s["options"]}
    if t["at"] > 0:                                   # once the first step is answered the caption no longer gives anything away
        out["caption"] = f["caption"]
        out["source"] = f"{f['doc'].replace('_', ' ').rsplit('.', 1)[0][:60]}, {f['loc']}"
    if done:
        out["notice"] = [x["t"] for x in f["features"] if x.get("book")]
    return out


def answer(owner: str, token: str, pick: str) -> dict:
    owner = _owner(owner)
    r = store.q("SELECT * FROM fq_try WHERE token=? AND owner=?", (token, owner))
    if not r:
        raise LookupError("That image question was not found.")
    t = dict(r[0])
    steps, results = json.loads(t["steps"]), json.loads(t["results"])
    if t["at"] < len(steps):
        s = steps[t["at"]]
        pick = (pick or "").strip().upper()[:1]
        right = next(o[1] for o in s["options"] if o[0] == s["answer"])
        results.append({"type": s["type"], "ask": s["ask"], "pick": pick, "answer": s["answer"], "right": right, "ok": pick == s["answer"], "why": s.get("why", ""), "options": s["options"]})
        at = t["at"] + 1
        store.x("UPDATE fq_try SET at=?, results=?, finished=? WHERE token=?", (at, json.dumps(results), time.time() if at >= len(steps) else 0, token))
    return _view(token, owner)


def stats(owner: str) -> dict:
    n = ok = 0
    for r in store.q("SELECT results FROM fq_try WHERE owner=? AND results<>'[]'", (owner,)):
        for x in json.loads(r["results"]):
            n += 1
            ok += int(x["ok"])
    return {"steps": n, "right": ok}


# ---------------------------------------------------------------- the admin's side
def admin_list(kind: str = "", status: str = "", subject: str = "", offset: int = 0, n: int = 8) -> dict:
    where, args = ["1=1"], []
    if kind:
        where.append("f.kind=?"); args.append(kind)
    if subject:
        where.append("f.subject=?"); args.append(subject)
    if status == "usable":
        where.append("f.usable=1 AND f.status='draft'")
    elif status == "unusable":
        where.append("f.usable=0 AND f.status<>'rejected'")
    elif status:
        where.append("f.status=?"); args.append(status)
    w = " AND ".join(where)
    total = store.q(f"SELECT COUNT(*) n FROM fig_info f WHERE {w}", args)[0]["n"]
    ids = [r[0] for r in store.q(f"SELECT f.chunk_id FROM fig_info f WHERE {w} ORDER BY f.chunk_id LIMIT ? OFFSET ?", args + [n, offset])]
    kinds = {r["kind"]: r["n"] for r in store.q("SELECT kind, COUNT(*) n FROM fig_info GROUP BY 1")}
    c = store.q("SELECT COALESCE(SUM(usable=1 AND status='draft'),0) u, COALESCE(SUM(status='approved'),0) a, COALESCE(SUM(status='rejected'),0) r, COALESCE(SUM(usable=0 AND status<>'rejected'),0) x FROM fig_info")[0]
    return {"figures": [info(i) for i in ids], "total": total, "offset": offset, "kinds": kinds, "kind_names": KINDS, "counts": {"usable": c["u"], "approved": c["a"], "rejected": c["r"], "unusable": c["x"]},
            "subjects": [r[0] for r in store.q("SELECT DISTINCT subject FROM fig_info ORDER BY 1")], "summary": summary(), "analysers": [a[0] for a in ANALYSERS] + [k for k, v in (_scan_ok or {}).items() if v]}


def admin_save(chunk_id: int, kind: str | None, key: str | None, features: list[dict] | None, status: str, reviewer: str) -> dict:
    f = info(chunk_id)
    sets, vals = [], []
    if kind is not None:
        if kind not in KINDS:
            raise ValueError("Unknown kind of image.")
        sets.append("kind=?"); vals.append(kind)
    if key is not None:
        key = re.sub(r"\s+", " ", key).strip()[:150]
        sets.append("key=?"); vals.append(key)
    if features is not None:
        clean = [{"t": re.sub(r"\s+", " ", str(x.get("t", ""))).strip()[:80], "book": bool(x.get("book"))} for x in features if str(x.get("t", "")).strip()][:8]
        sets.append("features=?"); vals.append(json.dumps(clean))
    if sets:
        k2, key2 = (kind if kind is not None else f["kind"]), (key if key is not None else f["key"])
        sets += ["edited=?", "usable=?"]; vals += [time.time(), int(bool(key2) and k2 in ASKABLE)]
    if status:
        if status not in ("draft", "approved", "rejected"):
            raise ValueError("Unknown status.")
        if status == "approved" and not reviewer.strip():
            raise ValueError("Give your name: a figure is approved by a named person.")
        sets += ["status=?", "reviewer=?"]; vals += [status, reviewer.strip()[:60] if status == "approved" else ""]
    if sets:
        store.x(f"UPDATE fig_info SET {', '.join(sets)} WHERE chunk_id=?", tuple(vals) + (chunk_id,))
    return info(chunk_id)


if store.kv_get("figlab_key_rule") != "3":            # the caption rule changed: bring stored descriptions in line once
    rekey()
    store.kv_set("figlab_key_rule", "3")

router = APIRouter()


class MakeIn(BaseModel):
    owner: str
    subject: str = ""
    kind: str = ""


class AnsIn(BaseModel):
    owner: str
    token: str
    pick: str = ""


class SaveIn(BaseModel):
    kind: str | None = None
    key: str | None = None
    features: list[dict] | None = None
    status: str = ""
    reviewer: str = ""


def _g(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/imagelab/subjects")
def r_subjects():
    return subjects()


@router.post("/api/imagelab/next")
def r_next(body: MakeIn):
    return _g(make, body.owner, body.subject, body.kind)


@router.post("/api/imagelab/answer")
def r_answer(body: AnsIn):
    return _g(answer, body.owner, body.token, body.pick)


@router.get("/api/admin/imagelab")
def r_admin(kind: str = "", status: str = "", subject: str = "", offset: int = 0):
    return _g(admin_list, kind, status, subject, offset)


@router.post("/api/admin/imagelab/{chunk_id}")
def r_save(chunk_id: int, body: SaveIn):
    return _g(admin_save, chunk_id, body.kind, body.key, body.features, body.status, body.reviewer)


@router.post("/api/admin/imagelab/{chunk_id}/again")
async def r_again(chunk_id: int):
    store.x("UPDATE fig_info SET edited=0, status='draft' WHERE chunk_id=?", (chunk_id,))
    got = await analyse(chunk_id, force=True)
    if not got:
        raise HTTPException(404, "That figure was not found.")
    await scan_batch()
    return info(chunk_id)
