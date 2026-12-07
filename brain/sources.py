"""Memory: the sources an admin gives the system, which it learns from.

Upload books, notes, PDFs and pictures. Each is processed (text cut into passages and indexed), mapped to a place in
a course (subject and topic, chosen by the admin or found automatically), and then trained: its content is taken into
the tutor's memory and the recall network is retrained, so the internal models learn from it. The same memory is what
the system searches when it writes a module, draws a flowchart or looks for a picture.

Pipeline for every source:  uploaded -> processed -> mapped -> trained.
"""
from __future__ import annotations

import hashlib
import json
import re
import time

import numpy as np

from . import llm, modules, senses, syllabus, validated
from .bank import tokens
from .memory import store

store.x("CREATE TABLE IF NOT EXISTS sources(id INTEGER PRIMARY KEY, subject TEXT, name TEXT, kind TEXT, file TEXT DEFAULT '', caption TEXT DEFAULT '', chars INTEGER DEFAULT 0, chunks INTEGER DEFAULT 0, ts REAL)")
for _c, _d in (("course", "'mbbs'"), ("topic", "''"), ("annotations", "'[]'"), ("trained", "0"), ("auto", "0"), ("verified", "0"), ("verified_at", "0")):
    try:
        store.x(f"ALTER TABLE sources ADD COLUMN {_c} DEFAULT {_d}")
    except Exception:
        pass
store.x("CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, source_id INTEGER, subject TEXT, pos INTEGER, text TEXT, emb BLOB)")
store.x("CREATE INDEX IF NOT EXISTS chunks_subject ON chunks(subject)")
_cache: dict[str, tuple] = {}
_places: dict[str, tuple] = {}
MIN_SIM = 0.5


def split_passages(text: str, size: int = 1000) -> list[str]:
    text = re.sub(r"\r\n?", "\n", text).strip()
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        para = re.sub(r"[ \t]+", " ", para).strip()
        if not para:
            continue
        while len(para) > size * 1.5:                      # a very long paragraph is cut at a sentence end
            cut = max(para.rfind(". ", 0, size), size // 2)
            out.append((cur + " " + para[:cut + 1]).strip() if cur else para[:cut + 1])
            cur, para = "", para[cut + 1:].strip()
        if len(cur) + len(para) < size:
            cur = (cur + "\n" + para).strip()
        else:
            if cur:
                out.append(cur)
            cur = para
    if cur:
        out.append(cur)
    return [p for p in out if len(p) > 80][:3000]


def _row(r) -> dict:
    d = dict(r)
    d["annotations"] = json.loads(d.get("annotations") or "[]")
    d["state"] = "trained" if d.get("trained") else "verified" if d.get("verified") else "mapped" if d.get("subject") else "unmapped"
    return d


def listing(course: str = "", subject: str = "") -> list[dict]:
    sql, args = "SELECT * FROM sources WHERE 1=1", []
    for col, val in (("course", course), ("subject", subject)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    return [_row(r) for r in store.q(sql + " ORDER BY ts DESC", args)]


def counts() -> dict[str, int]:
    return {r["subject"]: r["n"] for r in store.q("SELECT subject, COUNT(*) n FROM sources GROUP BY subject")}


def enforce_verified() -> int:
    """The rule: the tutor only knows what a person has verified. Anything trained without that is taken back out."""
    n = 0
    for r in store.q("SELECT id, name FROM sources WHERE COALESCE(trained,0)>0 AND COALESCE(verified,0)=0"):
        store.delete_source("source: " + r["name"])
        store.x("UPDATE sources SET trained=0 WHERE id=?", (r["id"],))
        n += 1
    return n


def verify(ids: list[int], on: bool = True) -> int:
    """A person confirms these sources are reliable (or withdraws that). Only verified sources are ever trained or exported."""
    n = 0
    for i in ids:
        r = store.q("SELECT name, subject, trained FROM sources WHERE id=?", (i,))
        if not r:
            continue
        if on and not r[0]["subject"]:
            raise ValueError(f"“{r[0]['name']}” needs a place in the course before it can be verified.")
        if not on and r[0]["trained"]:
            store.delete_source("source: " + r[0]["name"])
        store.x("UPDATE sources SET verified=?, verified_at=?, trained=? WHERE id=?", (1 if on else 0, time.time() if on else 0, 0 if not on else r[0]["trained"], i))
        n += 1
    return n


enforce_verified()


def remove(source_id: int) -> None:
    """Removes a source, and what the tutor learned from it, so nothing of it is left behind."""
    r = store.q("SELECT subject, name FROM sources WHERE id=?", (source_id,))
    store.x("DELETE FROM chunks WHERE source_id=?", (source_id,))
    store.x("DELETE FROM sources WHERE id=?", (source_id,))
    if r:
        _cache.pop(r[0]["subject"], None)
        if not store.q("SELECT 1 FROM sources WHERE name=?", (r[0]["name"],)):
            store.delete_source("source: " + r[0]["name"])


# ------------------------------------------------------------------ mapping
async def _place_index(course: str):
    """Every topic and module of the course as a short label with its embedding, for finding where a source belongs."""
    tree = syllabus.tree(course)
    rows = []
    for ph in tree["phases"]:
        for s in ph["subjects"]:
            for t in s["topics"]:
                rows.append((s["name"], t["name"], f"{s['name']}: {t['name']}"))
                rows += [(s["name"], t["name"], f"{s['name']}: {t['name']}: {x['name']}") for x in t["subtopics"]]
    sig = hashlib.md5("|".join(r[2] for r in rows).encode()).hexdigest()
    if _places.get(course, (None,))[0] != sig:
        vecs = await llm.embed([r[2] for r in rows]) if rows else np.zeros((0, 768), dtype=np.float32)
        _places[course] = (sig, rows, np.asarray(vecs, dtype=np.float32))
    return _places[course][1], _places[course][2]


async def best_place(text: str, course: str, subject: str = "") -> tuple[str, str, float]:
    """The subject and topic a text most likely belongs to: meaning first, key words as a check. ('', '', 0) if unsure."""
    rows, mat = await _place_index(course)
    if not rows or not text.strip():
        return "", "", 0.0
    have = set(tokens(text[:6000]))
    try:
        q = np.asarray((await llm.embed([text[:1500]], query=True))[0], dtype=np.float32)
        sims = mat @ q if mat.shape[1] == q.shape[0] else np.zeros(len(rows))
    except llm.LLMError:
        sims = np.zeros(len(rows))
    best = ("", "", 0.0)
    for i, (s, t, label) in enumerate(rows):
        if subject and s != subject:
            continue
        keys = {w for w in tokens(label) if len(w) > 3}
        kw = sum(1 for w in keys if w in have) / max(1, len(keys))
        score = float(sims[i]) + 0.3 * kw
        if score > best[2]:
            best = (s, t, score)
    return best if best[2] >= 0.62 else ("", "", best[2])


# ------------------------------------------------------------------ adding
async def add(course: str, subject: str, topic: str, name: str, raw: bytes) -> None:
    """Reads one uploaded file: process it into passages, map it, remember it. Progress shows in the shared job list."""
    key = f"src-{time.time_ns()}"
    job = validated.jobs[key] = {"id": key, "name": name, "stage": "Reading the file", "done": 0, "total": 1, "topics": 0, "skipped": 0, "finished": False, "error": ""}
    try:
        text = senses.read_text(name, raw)
        parts = split_passages(text)
        if not parts:
            raise ValueError("too little readable text")
        auto = 0
        if not subject:
            job["stage"] = "Finding where it belongs"
            subject, topic, _ = await best_place(text, course)
            auto = 1
        elif not topic:
            _, topic, _ = await best_place(text, course, subject)
            auto = 1
        job.update(total=len(parts), stage=f"Processing {len(parts)} passages")
        sid = int(store.x("INSERT INTO sources(course,subject,topic,name,kind,chars,chunks,ts,auto) VALUES(?,?,?,?,?,?,?,?,?)", (course, subject, topic, name, "text", len(text), len(parts), time.time(), auto)).lastrowid)
        for i in range(0, len(parts), 32):
            batch = parts[i:i + 32]
            vecs = await llm.embed(batch)
            for j, (t, v) in enumerate(zip(batch, vecs)):
                store.x("INSERT INTO chunks(source_id,subject,pos,text,emb) VALUES(?,?,?,?,?)", (sid, subject, i + j, t, np.asarray(v, dtype=np.float32).tobytes()))
            job["done"] = min(len(parts), i + 32)
        _cache.pop(subject, None)
        where = f"{subject} › {topic}" if subject and topic else subject or "no place found: choose one"
        job.update(stage=f"Processed {len(parts)} passages · mapped to {where}" + (" (automatic)" if auto and subject else ""), topics=1)
    except Exception as e:
        job.update(stage="Failed", error=f"{e.__class__.__name__}: {e}"[:200])
    job["finished"] = True


async def add_picture(course: str, subject: str, topic: str, name: str, raw: bytes, caption: str = "") -> dict:
    m = modules.save_media(name, raw)
    if m["kind"] != "image":
        raise ValueError("Only pictures can be added this way.")
    cap = caption.strip() or re.sub(r"[-_]+", " ", name.rsplit(".", 1)[0]).strip().capitalize()
    auto = 0
    if not subject or not topic:
        s, t, _ = await best_place(cap + " " + name, course, subject)
        subject, topic, auto = subject or s, topic or t, 1
    cur = store.x("INSERT INTO sources(course,subject,topic,name,kind,file,caption,ts,auto) VALUES(?,?,?,?,?,?,?,?,?)", (course, subject, topic, name, "image", m["file"], cap, time.time(), auto))
    return {"id": int(cur.lastrowid), "file": m["file"], "caption": cap, "subject": subject, "topic": topic}


def update(source_id: int, subject: str | None = None, topic: str | None = None, caption: str | None = None, annotations: list | None = None) -> dict:
    r = store.q("SELECT * FROM sources WHERE id=?", (source_id,))
    if not r:
        raise ValueError("That item no longer exists.")
    old = r[0]["subject"]
    if r[0]["trained"]:
        store.delete_source("source: " + r[0]["name"])
    store.x("UPDATE sources SET verified=0, verified_at=0 WHERE id=?", (source_id,))
    if subject is not None or topic is not None:
        new_s = old if subject is None else subject
        store.x("UPDATE sources SET subject=?, topic=?, auto=0, trained=0 WHERE id=?", (new_s, topic if topic is not None else ("" if subject is not None and subject != old else r[0]["topic"]), source_id))
        store.x("UPDATE chunks SET subject=? WHERE source_id=?", (new_s, source_id))
        _cache.pop(old, None)
        _cache.pop(new_s, None)
    if caption is not None:
        store.x("UPDATE sources SET caption=?, trained=0 WHERE id=?", (caption.strip()[:300], source_id))
    if annotations is not None:
        clean = []
        for p in annotations:
            try:
                x, y = max(0.0, min(100.0, float(p.get("x")))), max(0.0, min(100.0, float(p.get("y"))))
            except (TypeError, ValueError):
                continue
            if str(p.get("label") or "").strip():
                clean.append({"x": round(x, 1), "y": round(y, 1), "label": str(p["label"]).strip()[:80], "note": str(p.get("note") or "").strip()[:300]})
        store.x("UPDATE sources SET annotations=?, trained=0 WHERE id=?", (json.dumps(clean[:24]), source_id))
    return _row(store.q("SELECT * FROM sources WHERE id=?", (source_id,))[0])


def pictures(subject: str, q: str = "") -> list[dict]:
    want = set(tokens(q))
    rows = [_row(r) for r in store.q("SELECT * FROM sources WHERE kind='image' AND (?='' OR subject=?) ORDER BY ts DESC", (subject, subject))]
    if want:
        rows.sort(key=lambda r: -len(want & set(tokens(r["caption"] + " " + r["name"] + " " + r["topic"]))))
    return rows


# ------------------------------------------------------------------ searching
def _matrix(subject: str):
    if subject not in _cache:
        rows = store.q("SELECT c.id, c.text, c.emb, s.name FROM chunks c JOIN sources s ON s.id=c.source_id WHERE c.subject=? ORDER BY c.id", (subject,))
        _cache[subject] = ([dict(id=r["id"], text=r["text"], source=r["name"]) for r in rows],
                           np.vstack([np.frombuffer(r["emb"], dtype=np.float32) for r in rows]) if rows else np.zeros((0, 768), dtype=np.float32))
    return _cache[subject]


async def search(subject: str, query: str, n: int = 6) -> list[dict]:
    """Passages from this subject's sources that best answer the query, best first, each with its source name and score."""
    items, mat = _matrix(subject)
    if not items:
        return []
    want = set(tokens(query))
    try:
        e = np.asarray((await llm.embed([query], query=True))[0], dtype=np.float32)
        sims = mat @ e if mat.shape[1] == e.shape[0] else np.zeros(len(items))
    except llm.LLMError:
        sims = np.zeros(len(items))
    out = []
    for i, it in enumerate(items):
        have = set(tokens(it["text"][:1500]))
        kw = len(want & have) / max(1, len(want))                 # key words of the query that the passage contains
        out.append({**it, "score": round(float(sims[i]) + 0.25 * kw, 3)})
    out.sort(key=lambda x: -x["score"])
    return out[:n]


# ------------------------------------------------------------------ training
async def train() -> dict:
    """Trains the internal models on everything not yet learned: sources go into the tutor's memory with the place they
    were mapped to, topic names become question-to-passage training pairs, and the recall network is retrained."""
    from . import learning, mind
    key = f"train-{time.time_ns()}"
    enforce_verified()
    todo = [dict(r) for r in store.q("SELECT * FROM sources WHERE COALESCE(trained, 0)=0 AND COALESCE(verified, 0)=1 ORDER BY id")]
    job = validated.jobs[key] = {"id": key, "name": "Training the internal models", "stage": "Starting", "done": 0, "total": len(todo), "topics": 0, "skipped": 0, "finished": False, "error": ""}
    learned = passages = pairs = 0
    try:
        for r in todo:
            job["stage"] = f"Learning “{r['name']}”"
            if r["kind"] == "image":
                notes = json.loads(r["annotations"] or "[]")
                text = f"Picture: {r['caption']}." + (" Structures shown: " + "; ".join(f"{a['label']} ({a['note']})" if a.get("note") else a["label"] for a in notes) + "." if notes else "")
                texts = [text] if len(text) > 40 else []
            else:
                texts = [c["text"] for c in store.q("SELECT text FROM chunks WHERE source_id=? ORDER BY pos", (r["id"],))]
            ids: list[int] = []
            for i in range(0, len(texts), 6):
                res = await mind.perceive("\n\n".join(texts[i:i + 6]), kind="semantic", modality="document", source=f"source: {r['name']}", importance=0.7,
                                          meta={"subject": r["subject"], "topic": r["topic"]}, split=True, quiet=True)
                ids += res["new"] or res["reinforced"]
            place = r["topic"] or r["subject"]
            if ids and place:
                qs = [place, f"Explain {place}", f"{r['subject']}: {place}"]
                for q, e in zip(qs, await llm.embed(qs, query=True)):
                    store.x("INSERT INTO experiences(ts,query,memory_id,kind,emb) VALUES(?,?,?,?,?)", (time.time(), q[:500], ids[0], "source", e.tobytes()))
                    pairs += 1
            passages += len(texts)
            learned += 1
            store.x("UPDATE sources SET trained=? WHERE id=?", (time.time(), r["id"]))
            job["done"] = learned
        job["stage"] = "Retraining the recall network"
        report = await learning.train(self_study=False)
        job.update(stage=f"Done: learned {learned} source(s), {passages} passages", topics=learned)
        return {"sources": learned, "passages": passages, "pairs": pairs, "report": {k: v for k, v in report.items() if k != "losses"}}
    except Exception as e:
        job.update(stage="Failed", error=f"{e.__class__.__name__}: {e}"[:200])
        raise
    finally:
        job["finished"] = True


def export_lines():
    """Training data as JSON lines for fine-tuning or other data models: passages, published modules (explanations, questions,
    labelled figures, diagrams) and annotated pictures, each tagged with where it belongs in the course."""
    def line(**kw):
        return json.dumps(kw, ensure_ascii=False) + "\n"
    for r in listing():
        if not r["verified"]:
            continue                                   # only what a person has verified is ever exported
        if r["kind"] == "text":
            for c in store.q("SELECT text FROM chunks WHERE source_id=? ORDER BY pos", (r["id"],)):
                yield line(type="passage", course=r["course"], subject=r["subject"], topic=r["topic"], source=r["name"], text=c["text"])
        elif r["annotations"]:
            yield line(type="figure", course=r["course"], subject=r["subject"], topic=r["topic"], caption=r["caption"], structures=[{"label": a["label"], "note": a["note"]} for a in r["annotations"]])
    for row in modules.listing(published_only=True):
        if not row.get("reviewed_by"):
            continue                                   # a module is verified once a named reviewer has published it
        m = modules.get(row["id"], published_only=True)
        base = {"course": m.get("course", "mbbs"), "subject": m["subject"], "topic": m["topic"], "module": m["name"]}
        for b in m["blocks"]:
            if b["kind"] == "text" and b["body"]:
                yield line(type="explanation", instruction=f"Explain {b['title'] or m['name']} ({m['name']}).", output=b["body"], **base)
            elif b["kind"] == "qa" and b["type"] == "mcq":
                yield line(type="mcq", question=b["q"], options=b["options"], answer=b["options"][b["answer"]] if b["options"] else "", explanation=b.get("explain", ""), **base)
            elif b["kind"] == "qa":
                yield line(type="short_answer", question=b["q"], answer=b.get("a", ""), **base)
            elif b["kind"] == "image" and b.get("annotations"):
                yield line(type="figure", caption=b.get("caption", ""), structures=[{"label": a["label"], "note": a["note"]} for a in b["annotations"]], **base)
            elif b["kind"] == "diagram":
                yield line(type="diagram", diagram=b["type"], title=b.get("title", ""), outline=b["text"], **base)


def bank_lines(limit: int = 2000):
    """Exam questions with an answer key and a written explanation (NEET PG papers and MedMCQA), as training lines for how a
    question is solved and explained. These come from published exam material, not from a faculty review."""
    for r in store.q("SELECT * FROM questions WHERE kind='mcq' AND length(explanation)>80 AND (source LIKE 'NEET PG exam%' OR source LIKE '%MedMCQA%') "
                     "ORDER BY (source LIKE 'NEET PG exam%') DESC, RANDOM() LIMIT ?", (limit,)):
        opts = [o[1] if isinstance(o, list) and len(o) > 1 else str(o) for o in json.loads(r["options"] or "[]")]
        letters = [o[0] if isinstance(o, list) else "ABCDEF"[i] for i, o in enumerate(json.loads(r["options"] or "[]"))]
        ans = (r["answer"] or "").strip()
        if ans in letters:
            ans = opts[letters.index(ans)]
        if opts and ans:
            yield json.dumps({"type": "mcq", "origin": "bank", "subject": r["subject"], "topic": r["topic"], "question": r["stem"], "options": opts, "answer": ans, "explanation": r["explanation"]}, ensure_ascii=False) + "\n"


_BANK_N = {"t": 0.0, "n": 0}


def review() -> dict:
    """What the models can learn from today, and what they are kept away from."""
    verified = [r for r in listing() if r["verified"]]
    mods = [m for m in modules.listing(published_only=True) if m.get("reviewed_by")]
    allm = modules.listing(published_only=True)
    n_mem = store.q("SELECT COUNT(*) n FROM memories WHERE archived=0")[0]["n"]
    from . import mind
    ok = len(mind.verified_ids())
    kinds = {r["kind"]: r["c"] for r in store.q("SELECT kind, COUNT(*) c FROM experiences GROUP BY kind")}
    now = time.time()
    if now - _BANK_N["t"] > 3600:                              # counting 187,000 questions takes seconds; once an hour is enough
        _BANK_N.update(t=now, n=store.q("SELECT COUNT(*) n FROM questions WHERE kind='mcq' AND length(explanation)>80 AND (source LIKE 'NEET PG exam%' OR source LIKE '%MedMCQA%')")[0]["n"])
    bank = _BANK_N["n"]
    counts = {"passage": 0, "explanation": 0, "mcq": 0, "short_answer": 0, "figure": 0, "diagram": 0}
    for ln in export_lines():
        counts[json.loads(ln)["type"]] = counts.get(json.loads(ln)["type"], 0) + 1
    usable = counts["explanation"] + counts["mcq"] + counts["short_answer"] + counts["figure"] + counts["diagram"]
    return {"verified_sources": len(verified), "reviewed_modules": len(mods), "published_modules": len(allm), "memories": n_mem, "verified_memories": ok,
            "unverified_memories": n_mem - ok, "experiences": kinds, "export": counts, "finetune_examples": usable, "bank_examples": bank}


def _labels_for_file(file: str) -> list[dict]:
    """Labels saved in Memory for the same picture (found by content, so a second upload of it is the same picture)."""
    h = modules.content_hash(file)
    if not h:
        return []
    for r in store.q("SELECT file, annotations FROM sources WHERE kind='image' AND annotations NOT IN ('', '[]')"):
        if r["file"] == file or modules.content_hash(r["file"]) == h:
            return json.loads(r["annotations"] or "[]")
    return []


modules.asset_labels = _labels_for_file
