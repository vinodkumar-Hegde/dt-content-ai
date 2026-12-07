"""KAG: a knowledge graph built from the loaded books, used to find the right passages.

Every passage is read once by a small model that lists the facts in it as (thing, relation, thing). A fact is kept only if both
"things" are literally written in that passage, and it always points back to the passage it came from. So the graph is an index
into the books, never a source of truth by itself: an answer is still written from, and checked against, the passage text.

What the graph adds over searching by meaning or keywords:
  - a question that names a structure, disease or drug is taken straight to every passage that states a fact about it;
  - two-step questions ("the nerve of the muscle that abducts the arm") can follow one fact to the next;
  - the same thing in two subjects (a nerve in Anatomy, its lesion in Medicine) is one node, which is what links the subject models.

One background worker reads whatever has not been read yet, a few passages at a time, and can be paused; it resumes after a restart.
"""
from __future__ import annotations

import asyncio
import math
import re
import time

from . import llm
from .config import CFG
from .memory import store

store.x("CREATE TABLE IF NOT EXISTS kg_nodes(id INTEGER PRIMARY KEY, norm TEXT UNIQUE, name TEXT, n INTEGER DEFAULT 0)")
store.x("CREATE TABLE IF NOT EXISTS kg_edges(id INTEGER PRIMARY KEY, src INTEGER, rel TEXT, dst INTEGER, chunk_id INTEGER, doc_id INTEGER, subject TEXT)")
store.x("CREATE TABLE IF NOT EXISTS kg_done(chunk_id INTEGER PRIMARY KEY, n INTEGER DEFAULT 0)")
for _c in ("src", "dst", "chunk_id", "doc_id"):
    store.x(f"CREATE INDEX IF NOT EXISTS kg_edges_{_c} ON kg_edges({_c})")

EXTRACT = """List the medical facts stated in this textbook passage as simple triples: (subject, relation, object).
Rules:
- Use the names exactly as written in the passage (a structure, nerve, artery, muscle, organ, cell, disease, sign, drug, organism, enzyme, hormone, value).
- Only facts the passage states. Nothing from your own knowledge.
- Subject and object must be specific named things, 1 to 5 words each. Not "it", "this", "the patient", "figure".
- The relation is a short verb phrase (supplies, drains into, is a branch of, causes, is treated with, is a feature of, secretes, lies behind...).
- At most 8 triples. If the passage is a contents list, an index, references or has no medical facts, return an empty list.

PASSAGE:
{text}"""
SCHEMA = {"type": "object", "properties": {"triples": {"type": "array", "items": {"type": "object", "properties": {"s": {"type": "string"}, "r": {"type": "string"}, "o": {"type": "string"}}, "required": ["s", "r", "o"]}}}, "required": ["triples"]}

_W = re.compile(r"[a-z0-9]+")
_STOP = set("the a an of and or in on to for with by from at as is are was were be this that these those it its their his her which who what when where how why not no than then there here also such into over under between both each other any all some most more less very can may will".split())
job = {"running": False, "paused": bool(store.kv_get("kag_paused", False)), "done": 0, "total": 0, "edges": 0, "started": 0.0, "rate": 0.0, "error": ""}
_idx: dict | None = None      # norm -> (node id, idf weight); rebuilt after the graph grows
_task: asyncio.Task | None = None
_hold = 0.0                   # until when the reader waits: a student's question always goes first


asking_until = 0.0


def asking(seconds: float) -> None:
    """A student is waiting for an answer for about this long (0: no longer). Background jobs that use a model wait their turn."""
    global asking_until
    asking_until = time.time() + seconds if seconds else 0.0


async def yield_to_student(limit: float = 600) -> None:
    import asyncio
    t = time.time()
    while time.time() < asking_until and time.time() - t < limit:
        await asyncio.sleep(2)


def hold(seconds: float) -> None:
    """Called when someone asks a question: the background reader stops taking new passages for this long (0 lets it go on)."""
    global _hold
    _hold = time.time() + seconds if seconds else time.time() + 2


def norm(name: str) -> str:
    words = [w for w in _W.findall(name.lower()) if w not in ("the", "a", "an")]
    return " ".join(words)[:80]


def _stated(n: str, passage_words: set[str]) -> bool:
    """Every real word of the name must be written in the passage: the model may not bring a term of its own."""
    ws = [w for w in n.split() if len(w) > 2 and w not in _STOP]
    return bool(ws) and all(w in passage_words or w.rstrip("s") in passage_words for w in ws)


def _node(n: str, name: str) -> int:
    r = store.q("SELECT id FROM kg_nodes WHERE norm=?", (n,))
    if r:
        store.x("UPDATE kg_nodes SET n=n+1 WHERE id=?", (r[0]["id"],))
        return r[0]["id"]
    return store.x("INSERT INTO kg_nodes(norm,name,n) VALUES(?,?,1)", (n, name.strip()[:80])).lastrowid


async def _read(c) -> int:
    try:
        out = await llm.chat_json(EXTRACT.format(text=c["text"][:1800]), SCHEMA, model=CFG.get("graph_model") or CFG["reason_model"], temperature=0, max_tokens=450)   # the model that is already loaded: swapping two models on this machine stalls both
    except llm.LLMError as e:
        job["error"] = str(e)[:160]
        return -1
    words = set(_W.findall(c["text"].lower()))
    words |= {w.rstrip("s") for w in words}
    kept, seen = 0, set()
    for t in (out.get("triples") or [])[:10]:
        s, o, r = norm(t.get("s", "")), norm(t.get("o", "")), " ".join(_W.findall(t.get("r", "").lower()))[:40]
        if not s or not o or s == o or not r or (s, r, o) in seen or len(s.split()) > 6 or len(o.split()) > 6:
            continue
        if not _stated(s, words) or not _stated(o, words):
            continue
        seen.add((s, r, o))
        store.x("INSERT INTO kg_edges(src,rel,dst,chunk_id,doc_id,subject) VALUES(?,?,?,?,?,?)", (_node(s, t["s"]), r, _node(o, t["o"]), c["id"], c["doc_id"], c["subject"]))
        kept += 1
    store.x("INSERT OR REPLACE INTO kg_done(chunk_id,n) VALUES(?,?)", (c["id"], kept))
    return kept


PENDING = """FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id LEFT JOIN kg_done k ON k.chunk_id=c.id
WHERE d.status='ready' AND k.chunk_id IS NULL AND (c.img IS NULL OR c.img='') AND length(c.text) > 200"""


async def _work(parallel: int) -> None:
    global _idx
    job.update(running=True, started=time.time(), error="", done=0, edges=0, total=store.q("SELECT COUNT(*) n " + PENDING)[0]["n"])
    fails = 0
    try:
        while not job["paused"]:
            while time.time() < _hold and not job["paused"]:
                await asyncio.sleep(1)
            batch = store.q("SELECT c.id, c.doc_id, c.subject, c.text " + PENDING + " ORDER BY d.verified DESC, c.id LIMIT ?", (parallel * 2,))   # verified books first; small batches so a waiting student is not kept long
            if not batch:
                break
            sem = asyncio.Semaphore(parallel)

            async def one(c):
                async with sem:
                    return await _read(c)
            got = await asyncio.gather(*[one(c) for c in batch])
            good = [g for g in got if g >= 0]
            fails = 0 if good else fails + 1
            if fails >= 3:                                         # the model is not answering (asleep, unloaded): stop instead of spinning
                break
            job["done"] += len(good); job["edges"] += sum(good); _idx = None
            job["rate"] = job["done"] / max(1.0, time.time() - job["started"])
    finally:
        job["running"] = False


def kick(parallel: int = 3) -> bool:
    """Start the reader if there is anything unread and it is not already running. Called after every file is learned, and at start-up."""
    global _task
    if job["running"] or job["paused"]:
        return False
    if not store.q("SELECT 1 " + PENDING + " LIMIT 1"):
        return False
    job["running"] = True
    _task = asyncio.create_task(_work(parallel))
    return True


def pause(on: bool) -> None:
    job["paused"] = on
    store.kv_set("kag_paused", on)
    if not on:
        kick()


def forget(doc_id: int) -> None:
    global _idx
    store.x("DELETE FROM kg_done WHERE chunk_id IN (SELECT chunk_id FROM kg_edges WHERE doc_id=?)", (doc_id,))
    store.x("DELETE FROM kg_edges WHERE doc_id=?", (doc_id,))
    store.x("DELETE FROM kg_done WHERE chunk_id NOT IN (SELECT id FROM kb_chunks)")
    store.x("DELETE FROM kg_nodes WHERE id NOT IN (SELECT src FROM kg_edges) AND id NOT IN (SELECT dst FROM kg_edges)")
    _idx = None


def status() -> dict:
    left = store.q("SELECT COUNT(*) n " + PENDING)[0]["n"]
    read = store.q("SELECT COUNT(*) n FROM kg_done")[0]["n"]
    per = {r["subject"]: r["n"] for r in store.q("SELECT subject, COUNT(*) n FROM kg_edges GROUP BY subject")}
    shared = store.q("""SELECT COUNT(*) n FROM (SELECT x.node FROM (SELECT src node, subject FROM kg_edges UNION SELECT dst node, subject FROM kg_edges) x GROUP BY x.node HAVING COUNT(DISTINCT x.subject) > 1)""")[0]["n"]
    return {**job, "left": left, "read": read, "nodes": store.q("SELECT COUNT(*) n FROM kg_nodes")[0]["n"], "facts": sum(per.values()), "by_subject": per, "shared_nodes": shared,
            "eta_min": round(left / job["rate"] / 60) if job["running"] and job["rate"] > 0 else None}


def _index() -> dict:
    global _idx
    if _idx is None:
        rows = store.q("SELECT id, norm, n FROM kg_nodes")
        total = sum(r["n"] for r in rows) or 1
        _idx = {r["norm"]: (r["id"], math.log(1 + total / (r["n"] + 1))) for r in rows}
    return _idx


def entities(question: str) -> list[tuple[int, str, float]]:
    """The graph's things named in a question, longest names first (so "median nerve" wins over "nerve")."""
    idx = _index()
    words = [w for w in _W.findall(question.lower()) if w not in ("the", "a", "an")]
    out, used = [], set()
    for size in (5, 4, 3, 2, 1):
        for i in range(len(words) - size + 1):
            if any(j in used for j in range(i, i + size)):
                continue
            g = " ".join(words[i:i + size])
            hit = idx.get(g) or (idx.get(g[:-1]) if g.endswith("s") else None) or idx.get(g + "s")
            if hit and not (size == 1 and (g in _STOP or len(g) < 4)):
                out.append((hit[0], g, hit[1])); used.update(range(i, i + size))
    return out


def hits(question: str, subjects: list[str] | None = None) -> dict[int, float]:
    """Passages reached through the graph from the things the question names: direct facts, and one further step at half weight."""
    ents = entities(question)
    if not ents:
        return {}
    score: dict[int, float] = {}
    ids = [e[0] for e in ents]
    w = {e[0]: e[2] for e in ents}
    marks = ",".join("?" * len(ids))
    sub = (" AND subject IN (" + ",".join("?" * len(subjects)) + ")") if subjects else ""
    args = tuple(subjects or ())
    near: dict[int, float] = {}
    for r in store.q(f"SELECT src, dst, chunk_id FROM kg_edges WHERE (src IN ({marks}) OR dst IN ({marks})){sub} LIMIT 3000", (*ids, *ids, *args)):
        a, b = (r["src"], r["dst"]) if r["src"] in w else (r["dst"], r["src"])
        score[r["chunk_id"]] = score.get(r["chunk_id"], 0.0) + w[a] * (2.0 if b in w else 1.0)      # a passage that links two things from the question is the best evidence
        if b not in w:
            near[b] = near.get(b, 0.0) + w[a]
    if len(ents) >= 1 and near:                                       # second step: follow the strongest neighbours
        nxt = sorted(near, key=lambda n: -near[n])[:6]
        m2 = ",".join("?" * len(nxt))
        for r in store.q(f"SELECT src, dst, chunk_id FROM kg_edges WHERE (src IN ({m2}) OR dst IN ({m2})){sub} LIMIT 1500", (*nxt, *nxt, *args)):
            n = r["src"] if r["src"] in near else r["dst"]
            score[r["chunk_id"]] = score.get(r["chunk_id"], 0.0) + 0.25 * near[n] / max(near.values())
    return score


def about(name: str, limit: int = 40) -> dict:
    """Everything the books state about one thing, by subject, each fact with the passage it came from."""
    idx = _index()
    hit = idx.get(norm(name))
    if not hit:
        return {"found": False, "facts": []}
    rows = store.q("""SELECT a.name s, e.rel r, b.name o, e.subject, e.chunk_id, d.name doc, c.loc, d.verified FROM kg_edges e JOIN kg_nodes a ON a.id=e.src JOIN kg_nodes b ON b.id=e.dst
                      JOIN kb_chunks c ON c.id=e.chunk_id JOIN kb_docs d ON d.id=e.doc_id WHERE e.src=? OR e.dst=? LIMIT ?""", (hit[0], hit[0], limit))
    return {"found": True, "facts": [dict(r) for r in rows], "subjects": sorted({r["subject"] for r in rows})}
