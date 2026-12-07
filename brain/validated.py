"""Validated content: the path from a professional's upload to what students are shown.

  AI pipeline         material -> sections -> structured topic cards, written only from the source text,
                      with an automatic check that every point can be found in that source
  Review              a professional edits, approves or rejects each card
  Training centre     approved cards are indexed (and feed the recall network) and become the first thing
                      students see for that topic, instead of generated text
  Predictive pipeline student searches are logged; unmet ones are ranked for the admin, and related
                      validated topics are suggested to the student

Nothing here reaches the internet. Content enters only through uploads.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import time

import numpy as np

from . import bank, library, llm
from .config import CFG
from .memory import store

store.db.executescript("""
CREATE TABLE IF NOT EXISTS materials(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, subject TEXT, uploaded_by TEXT, ts REAL, chars INTEGER, text TEXT);
CREATE TABLE IF NOT EXISTS topics(id INTEGER PRIMARY KEY AUTOINCREMENT, material_id INTEGER, subject TEXT, title TEXT, content TEXT, source_text TEXT,
  flags TEXT DEFAULT '[]', status TEXT DEFAULT 'in_review', created REAL, reviewed_by TEXT DEFAULT '', reviewed_at REAL DEFAULT 0,
  emb BLOB, views INTEGER DEFAULT 0, images TEXT DEFAULT '[]');
CREATE TABLE IF NOT EXISTS links(a INTEGER, b INTEGER, kind TEXT, PRIMARY KEY(a, b));
CREATE TABLE IF NOT EXISTS searches(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, q TEXT, norm TEXT, topic_id INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS searches_norm ON searches(norm);
""")

_cols = {r[1] for r in store.q("PRAGMA table_info(topics)")}
for _c, _d in (("chapter", "''"), ("mcqs", "'[]'")):
    if _c not in _cols:
        store.x(f"ALTER TABLE topics ADD COLUMN {_c} TEXT DEFAULT {_d}")

SECTIONS = ["causes", "clinical_features", "investigations", "treatment", "complications"]
_STOP = set("the of a an and or in on for to with is are was were be by as at from that this these those it its can may which what how why "
            "explain describe tell me about define show give write short note notes draw please i want know".split())
_WORD = re.compile(r"[a-z0-9][a-z0-9\-']*")


def tokens(text: str) -> list[str]:
    return [t for t in _WORD.findall(text.lower()) if t not in _STOP and len(t) > 2]


def normalise(q: str) -> str:
    return " ".join(tokens(q))[:80]


# ------------------------------------------------------------------ AI pipeline
CARD_SCHEMA = {
    "type": "object",
    "properties": {
        "is_topic": {"type": "boolean"}, "title": {"type": "string"}, "definition": {"type": "string"}, "simple": {"type": "string"},
        "steps": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "text": {"type": "string"}}, "required": ["title", "text"]}},
        **{s: {"type": "array", "items": {"type": "string"}} for s in SECTIONS},
        "high_yield": {"type": "array", "items": {"type": "string"}},
        "mnemonic": {"type": "string"},
        "flashcards": {"type": "array", "items": {"type": "object", "properties": {"q": {"type": "string"}, "a": {"type": "string"}}, "required": ["q", "a"]}},
    },
    "required": ["is_topic", "title", "definition", "simple", "steps", *SECTIONS, "high_yield", "mnemonic", "flashcards"],
}

CARD_PROMPT = """You are a senior medical professor preparing study material from a text supplied by a colleague. Your skill is making a complicated topic easy: one plain idea first, then small steps in the order a student should learn them, then the facts examiners ask. Turn the text into one structured topic card.

STRICT RULE: use ONLY what the text says. Do not add facts from your own knowledge, even if you are sure of them. If the text has nothing for a field, leave it empty. Keep the text's own drug names, doses, numbers and criteria exactly.

Return JSON:
- is_topic: false if the text is not teachable medical content (a contents page, references, acknowledgements); otherwise true.
- title: the topic, at most 6 words.
- definition: one or two sentences defining or introducing the topic, from the text.
- simple: the core idea in one or two plain sentences that a first-year student would understand, using everyday words. Same facts as the text, simpler language.
- steps: 3 to 6 small learning steps that build the topic up in order (for a disease: what goes wrong, why, what you see, how you prove it, how you treat it). Each step has a short title (at most 5 words) and one or two sentences from the text. One idea per step.
- causes, clinical_features, investigations, treatment, complications: short bullet points (at most 12 words each) taken from the text. Empty list if the text does not cover it.
- high_yield: the 3 to 6 most exam-relevant facts in the text, each one complete sentence.
- mnemonic: a mnemonic only if the text itself gives one; otherwise an empty string.
- flashcards: 3 to 5 question-and-answer pairs whose answers are stated in the text.

SUBJECT: {subject}

TEXT:
{text}"""

jobs: dict[int, dict] = {}
_pipeline = asyncio.Lock()


def split_sections(text: str, size: int = 4200) -> list[str]:
    """Split a document into sections at headings where it has them, otherwise into windows at paragraph breaks."""
    text = re.sub(r"\r\n?", "\n", text).strip()
    heading = re.compile(r"^(#{1,3} .+|[A-Z][A-Z0-9 ,/&()\-]{6,60}|(?:Chapter|CHAPTER|Topic|TOPIC)\s+\d+.*|\d{1,2}[.)]\s+[A-Z][^\n]{3,70})$", re.M)
    cuts = [m.start() for m in heading.finditer(text) if m.group(0).startswith("# ") or not m.group(0).startswith("#")]
    cuts = [c for c in cuts if c == 0 or text[c - 1] == "\n"]
    parts = [text[a:b].strip() for a, b in zip([0] + cuts, cuts + [len(text)])] if len(cuts) >= 2 else [text]
    # merge fragments that are too small to be a topic, and window anything too long
    merged: list[str] = []
    for p in parts:
        if not p:
            continue
        if merged and (len(merged[-1]) < 500 or (len(p) < 350 and len(merged[-1]) + len(p) < size)):
            merged[-1] += "\n\n" + p
        else:
            merged.append(p)
    out: list[str] = []
    for p in merged:
        while len(p) > size * 1.3:
            cut = p.rfind("\n\n", 0, size)
            cut = cut if cut > size * 0.5 else size
            out.append(p[:cut].strip())
            p = p[cut:]
        if len(p.strip()) > 200:
            out.append(p.strip())
    return out[:60]


def unsupported(card: dict, source: str) -> list[str]:
    """Automatic hallucination check: list the points whose content words are mostly absent from the source text."""
    src = set(tokens(source))
    stem = {t[:6] for t in src}
    flags = []

    def check(key: str, text: str) -> None:
        words = [t for t in tokens(text) if len(t) > 3]
        if len(words) >= 2 and sum(1 for w in words if w in src or w[:6] in stem) / len(words) < 0.6:
            flags.append(key)

    check("definition", card.get("definition", ""))
    for i, st in enumerate(card.get("steps", [])):
        check(f"steps.{i}", st.get("text", ""))
    for s in SECTIONS + ["high_yield"]:
        for i, item in enumerate(card.get(s, [])):
            check(f"{s}.{i}", item)
    for i, fc in enumerate(card.get("flashcards", [])):
        check(f"flashcards.{i}", fc.get("a", ""))
    return flags


async def process(material_id: int, filed_under: str = "") -> None:
    """Run the AI pipeline on one uploaded material. Progress is reported through `jobs`."""
    row = store.q("SELECT * FROM materials WHERE id=?", (material_id,))[0]
    job = jobs[material_id] = {"id": material_id, "name": row["name"], "stage": "Waiting in the queue", "done": 0, "total": 0,
                               "topics": 0, "skipped": 0, "finished": False, "error": ""}
    chapter = re.sub(r"\.(pdf|txt|md|markdown|html?|rst|tex)$", "", row["name"], flags=re.I)
    # "Cardiovascular system - Heart failure.pdf" belongs to the chapter "Cardiovascular system"
    chapter = re.split(r"\s+[-\u2013\u2014:]\s+|__", chapter.strip(), maxsplit=1)[0].replace("_", " ").strip()
    chapter = filed_under.strip()[:80] or (chapter[:1].upper() + chapter[1:])[:80]
    async with _pipeline:      # several uploads queue up; the language model handles one section at a time
        try:
            await _run(job, row, chapter)
        except Exception as e:      # report, never leave the job hanging
            job["error"] = f"{e.__class__.__name__}: {e}"[:200]
            job["stage"] = "Failed"
    job["finished"] = True


def link_mcqs(title: str, n: int = 5) -> list[int]:
    """Real exam questions that are about this topic: every key word of the title must be in the question itself."""
    words = [w for w in bank.tokens(title) if len(w) > 2]
    if not words:
        return []
    out, kept = [], []
    for cand in bank.search(title, 60, need_explanation=True):
        stem = " " + re.sub(r"[^a-z0-9]+", " ", cand["stem"].lower()) + " "
        if all((" " + (w[:-1] if w.endswith("s") and len(w) > 4 else w)) in stem for w in words) and cand.get("answer"):
            mine = set(bank.tokens(cand["stem"]))
            if any(len(mine & s) >= 0.6 * min(len(mine), len(s)) for s in kept):      # the bank repeats questions; keep one of each
                continue
            kept.append(mine)
            out.append(cand["id"])
        if len(out) >= n:
            break
    return out


async def _run(job: dict, row, chapter: str) -> None:
    job["stage"] = "Splitting into sections"
    sections = split_sections(row["text"])
    job["total"] = len(sections)
    for n, sec in enumerate(sections, 1):
        job["stage"] = f"Transforming section {n} of {len(sections)}"
        try:
            card = await llm.chat_json(CARD_PROMPT.format(subject=row["subject"] or "not stated", text=sec[:6000]), CARD_SCHEMA,
                                       model=CFG.get("transform_model") or CFG["reason_model"], temperature=0.0, max_tokens=1800)
        except llm.LLMError as e:
            job["skipped"] += 1
            job["error"] = str(e)[:160]
            job["done"] = n
            continue
        job["done"] = n
        if not card.get("is_topic") or not card.get("title", "").strip() or not (card.get("high_yield") or card.get("definition")):
            job["skipped"] += 1
            continue
        card.pop("is_topic", None)
        for key in SECTIONS + ["high_yield"]:
            card[key] = [str(x).strip() for x in card.get(key, []) if str(x).strip()][:10]
        card["flashcards"] = [f for f in card.get("flashcards", []) if f.get("q") and f.get("a")][:6]
        card["steps"] = [{"title": str(x.get("title", "")).strip()[:60], "text": str(x.get("text", "")).strip()}
                         for x in card.get("steps", []) if x.get("text")][:7]
        job["stage"] = f"Checking section {n} against its source"
        flags = unsupported(card, sec)
        job["stage"] = f"Linking section {n} to exam questions"
        mcqs = link_mcqs(card["title"])
        store.x("INSERT INTO topics(material_id,subject,title,content,source_text,flags,status,created,chapter,mcqs) "
                "VALUES(?,?,?,?,?,?,'in_review',?,?,?)",
                (row["id"], row["subject"], card["title"].strip()[:120], json.dumps(card, ensure_ascii=False), sec, json.dumps(flags),
                 time.time(), chapter, json.dumps(mcqs)))
        job["topics"] += 1
    job["stage"] = "Ready for review"


def add_material(name: str, text: str, subject: str, by: str) -> int:
    cur = store.x("INSERT INTO materials(name,subject,uploaded_by,ts,chars,text) VALUES(?,?,?,?,?,?)", (name, subject, by, time.time(), len(text), text))
    return int(cur.lastrowid)


# ------------------------------------------------------------------ review
def topic_row(r, full: bool = True) -> dict:
    d = dict(r)
    d.pop("emb", None)
    d["content"] = json.loads(d.get("content") or "{}")
    d["flags"] = json.loads(d.get("flags") or "[]")
    d["images"] = json.loads(d.get("images") or "[]")
    d["mcqs"] = json.loads(d.get("mcqs") or "[]")
    if not full:
        d.pop("source_text", None)
    return d


def list_topics(status: str = "", subject: str = "") -> list[dict]:
    sql, args = "SELECT t.*, m.name AS material FROM topics t LEFT JOIN materials m ON m.id=t.material_id WHERE 1=1", []
    for col, val in (("t.status", status), ("t.subject", subject)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    return [topic_row(r, full=False) for r in store.q(sql + " ORDER BY t.subject, t.chapter, t.id", args)]


def get_topic(topic_id: int) -> dict | None:
    r = store.q("SELECT t.*, m.name AS material FROM topics t LEFT JOIN materials m ON m.id=t.material_id WHERE t.id=?", (topic_id,))
    if not r:
        return None
    d = topic_row(r[0])
    ids = d["images"]
    d["image_rows"] = [dict(x) for x in store.q(f"SELECT * FROM images WHERE id IN ({','.join('?' * len(ids))})", ids)] if ids else []
    q = d["mcqs"]
    d["mcq_rows"] = [{"id": x["id"], "stem": x["stem"], "options": json.loads(x["options"]), "answer": x["answer"],
                      "explanation": re.sub(r"\s+", " ", x["explanation"] or "")[:500], "source": x["source"]}
                     for x in store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(q))})", q)] if q else []
    return d


def save_topic(topic_id: int, title: str, subject: str, content: dict, images: list[int], chapter: str | None = None,
               mcqs: list[int] | None = None) -> None:
    if chapter is not None:
        store.x("UPDATE topics SET chapter=? WHERE id=?", (chapter.strip()[:80], topic_id))
    if mcqs is not None:
        store.x("UPDATE topics SET mcqs=? WHERE id=?", (json.dumps(mcqs[:8]), topic_id))
    src = store.q("SELECT source_text FROM topics WHERE id=?", (topic_id,))
    flags = unsupported(content, src[0]["source_text"]) if src else []
    store.x("UPDATE topics SET title=?, subject=?, content=?, flags=?, images=? WHERE id=?",
            (title.strip()[:120], subject, json.dumps(content, ensure_ascii=False), json.dumps(flags), json.dumps(images[:8]), topic_id))


def _card_text(title: str, c: dict) -> str:
    return f"{title}. {c.get('definition', '')} " + " ".join(c.get("high_yield", []))


async def approve(topic_id: int, reviewer: str) -> None:
    """Training centre: an approved card is indexed so student searches find it, and it joins the tutor's memory."""
    t = get_topic(topic_id)
    if not t:
        raise KeyError(topic_id)
    emb = (await llm.embed([_card_text(t["title"], t["content"])]))[0]
    images = t["images"] or [im["id"] for im in suggest_images(t["title"])]
    store.x("UPDATE topics SET status='approved', reviewed_by=?, reviewed_at=?, emb=?, images=? WHERE id=?",
            (reviewer.strip()[:80] or "reviewer", time.time(), emb.tobytes(), json.dumps(images), topic_id))
    from . import mind       # also give the tutor's memory the validated text, so answers and the recall network can use it
    await mind.perceive(as_text(t), kind="semantic", modality="document", source=f"validated: {t['title']}", importance=0.9, split=True, quiet=True)
    _index.clear()


def suggest_images(title: str, n: int = 4) -> list[dict]:
    """Library images for a topic: by the whole title, else by its most specific words."""
    found = library.find(title, n)
    seen = {im["id"] for im in found}
    for word in sorted((w for w in tokens(title) if len(w) >= 6), key=len, reverse=True):
        for im in library.find(word, n):
            if im["id"] not in seen and len(found) < n:
                found.append(im); seen.add(im["id"])
    return found


def reject(topic_id: int, reviewer: str) -> None:
    store.x("UPDATE topics SET status='rejected', reviewed_by=?, reviewed_at=? WHERE id=?", (reviewer.strip()[:80], time.time(), topic_id))
    _index.clear()


def as_text(t: dict) -> str:
    c = t["content"]
    parts = [f"{t['title']} ({t['subject']}). {c.get('definition', '')}"]
    for st in c.get("steps", []):
        parts.append(f"{st.get('title', '')}: {st.get('text', '')}")
    for s in SECTIONS:
        if c.get(s):
            parts.append(s.replace("_", " ").capitalize() + ": " + "; ".join(c[s]) + ".")
    if c.get("high_yield"):
        parts.append("High-yield: " + " ".join(c["high_yield"]))
    return "\n".join(parts)


# ------------------------------------------------------------------ serving students
_index: dict = {}


def _load_index() -> dict:
    if not _index:
        rows = store.q("SELECT id, title, subject, emb FROM topics WHERE status='approved' AND emb IS NOT NULL")
        _index.update(ids=[r["id"] for r in rows], titles=[r["title"] for r in rows], subjects=[r["subject"] for r in rows],
                      mat=np.vstack([np.frombuffer(r["emb"], dtype=np.float32) for r in rows]) if rows else np.zeros((0, 1), dtype=np.float32))
    return _index


async def find(q: str) -> dict | None:
    """The validated topic a student is asking about, if there is one."""
    ix = _load_index()
    if not ix["ids"]:
        return None
    want = set(tokens(q))
    best, score = None, 0.0
    for i, title in enumerate(ix["titles"]):
        have = set(tokens(title))
        if have and have <= want | {w[:-1] for w in want}:          # every word of the title is in the question
            s = 2.0 + len(have) / 10
            if s > score:
                best, score = i, s
    if best is None and len(want) >= 1:
        try:
            e = (await asyncio.wait_for(llm.embed([q], query=True), 1.2))[0]
            sims = ix["mat"] @ e if ix["mat"].shape[1] == e.shape[0] else np.zeros(len(ix["ids"]))
            i = int(np.argmax(sims))
            if sims[i] >= 0.72 and want & set(tokens(ix["titles"][i])):
                best = i
        except (llm.LLMError, asyncio.TimeoutError):
            pass
    if best is None:
        return None
    return {"id": ix["ids"][best], "title": ix["titles"][best], "subject": ix["subjects"][best]}


def view(topic_id: int) -> dict | None:
    t = get_topic(topic_id)
    if not t or t["status"] != "approved":
        return None
    store.x("UPDATE topics SET views=views+1 WHERE id=?", (topic_id,))
    t.pop("source_text", None)
    t["related"] = related(topic_id)
    return t


def related(topic_id: int, n: int = 4) -> list[dict]:
    """Predictive: what to study next, by closeness to this topic among validated topics."""
    ix = _load_index()
    if topic_id not in ix["ids"] or len(ix["ids"]) < 2:
        return []
    i = ix["ids"].index(topic_id)
    sims = ix["mat"] @ ix["mat"][i]
    order = [j for j in np.argsort(-sims) if j != i][:n]
    return [{"id": ix["ids"][j], "title": ix["titles"][j], "subject": ix["subjects"][j]} for j in order]


def log_search(q: str, topic_id: int = 0) -> None:
    norm = normalise(q)
    if norm and len(norm) > 2:
        store.x("INSERT INTO searches(ts,q,norm,topic_id) VALUES(?,?,?,?)", (time.time(), q[:200], norm, topic_id))


def demand(limit: int = 30) -> dict:
    """Predictive pipeline for the admin: which unmet searches matter most. Score = frequency weighted towards recent days."""
    now = time.time()
    groups: dict[str, dict] = {}
    for r in store.q("SELECT q, norm, ts FROM searches WHERE topic_id=0 AND ts>?", (now - 60 * 86400,)):
        g = groups.setdefault(r["norm"], {"query": r["q"], "count": 0, "last": 0.0, "score": 0.0})
        g["count"] += 1
        g["score"] += math.exp(-(now - r["ts"]) / (7 * 86400))          # a search loses half its weight in about five days
        if r["ts"] > g["last"]:
            g["last"], g["query"] = r["ts"], r["q"]
    unmet = sorted(groups.values(), key=lambda g: -g["score"])[:limit]
    for g in unmet:
        g["score"] = round(g["score"], 2)
        g["priority"] = "high" if g["score"] >= 3 else "medium" if g["score"] >= 1.2 else "low"
    served = [dict(r) for r in store.q("SELECT t.id, t.title, t.subject, t.views FROM topics t WHERE status='approved' ORDER BY views DESC LIMIT 10")]
    total = store.q("SELECT COUNT(*), SUM(topic_id>0) FROM searches WHERE ts>?", (now - 60 * 86400,))[0]
    return {"unmet": unmet, "most_viewed": served, "searches": total[0] or 0, "answered_from_validated": total[1] or 0}


def overview() -> dict:
    by = {r["status"]: r["c"] for r in store.q("SELECT status, COUNT(*) c FROM topics GROUP BY status")}
    subj = [dict(r) for r in store.q("SELECT subject, COUNT(*) c FROM topics WHERE status='approved' GROUP BY subject ORDER BY c DESC")]
    return {"topics": by, "approved_by_subject": subj, "materials": store.q("SELECT COUNT(*) FROM materials")[0][0],
            "images": library.summary(), "jobs": list(jobs.values())[-5:]}


async def train() -> dict:
    """Training centre: make sure every validated topic is in the tutor's memory, turn its flashcard questions
    into training pairs for the recall network, and retrain it."""
    from . import learning, mind
    topics = [get_topic(r["id"]) for r in store.q("SELECT id FROM topics WHERE status='approved'")]
    pairs = 0
    for t in topics:
        source = f"validated: {t['title']}"
        ids = [r["id"] for r in store.q("SELECT id FROM memories WHERE source=? AND archived=0", (source,))]
        if not ids:
            res = await mind.perceive(as_text(t), kind="semantic", modality="document", source=source, importance=0.9, split=True, quiet=True)
            ids = res["new"] or res["reinforced"]
        have = store.q("SELECT COUNT(*) FROM experiences WHERE memory_id=? AND kind='validated'", (ids[0],))[0][0] if ids else 1
        qs = [f["q"] for f in t["content"].get("flashcards", [])] + [f"Explain {t['title']}", f"What is {t['title']}?"]
        if ids and not have:
            embs = await llm.embed(qs, query=True)
            for q, e in zip(qs, embs):
                store.x("INSERT INTO experiences(ts,query,memory_id,kind,emb) VALUES(?,?,?,?,?)", (time.time(), q[:500], ids[0], "validated", e.tobytes()))
            pairs += len(qs)
    _index.clear()
    report = await learning.train(self_study=False)
    return {"topics": len(topics), "new_pairs": pairs, "report": {k: v for k, v in report.items() if k != "losses"}}


def training_status() -> dict:
    return {"indexed": store.q("SELECT COUNT(*) FROM topics WHERE status='approved' AND emb IS NOT NULL")[0][0],
            "pairs": store.q("SELECT COUNT(*) FROM experiences WHERE kind='validated'")[0][0],
            "linked_mcqs": sum(len(json.loads(r["mcqs"] or "[]")) for r in store.q("SELECT mcqs FROM topics WHERE status='approved'")),
            "last": store.kv_get("training")}
