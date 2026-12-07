"""The brain's memory: one SQLite file plus an in-RAM vector index.

Tables
  memories    every stored trace (episodic, semantic, insight) with its embedding
  synapses    weighted links between memories (similarity, sequence, Hebbian)
  concepts / memory_concepts / relations   the knowledge graph
  detections, suggestions, decisions, events, kv

Recall is hybrid: cosine similarity over embeddings + BM25 full-text search,
modulated by importance / strength / recency, then spread across synapses.
"""
from __future__ import annotations

import asyncio
import json
import math
import re
import sqlite3
import threading
import time
from typing import Any

import numpy as np

from .config import MEMORY

DB_PATH = MEMORY / "brain.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS memories(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  kind TEXT NOT NULL,            -- episodic | semantic | insight
  modality TEXT NOT NULL,        -- text | document | conversation | vision | audio | data | thought
  content TEXT NOT NULL,
  gist TEXT DEFAULT '',
  source TEXT DEFAULT '',
  created REAL NOT NULL,
  last_access REAL NOT NULL,
  access_count INTEGER DEFAULT 0,
  importance REAL DEFAULT 0.5,
  valence REAL DEFAULT 0,
  strength REAL DEFAULT 1.0,
  novelty REAL DEFAULT 1.0,
  consolidated INTEGER DEFAULT 0,
  enriched INTEGER DEFAULT 0,
  archived INTEGER DEFAULT 0,
  meta TEXT DEFAULT '{}',
  embedding BLOB
);
CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(content, gist, tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS synapses(
  a INTEGER NOT NULL, b INTEGER NOT NULL, weight REAL NOT NULL, kind TEXT NOT NULL, updated REAL NOT NULL,
  PRIMARY KEY(a, b)
);
CREATE INDEX IF NOT EXISTS syn_b ON synapses(b);
CREATE TABLE IF NOT EXISTS concepts(id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT UNIQUE NOT NULL, mentions INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS memory_concepts(memory_id INTEGER NOT NULL, concept_id INTEGER NOT NULL, PRIMARY KEY(memory_id, concept_id));
CREATE TABLE IF NOT EXISTS relations(
  id INTEGER PRIMARY KEY AUTOINCREMENT, src TEXT NOT NULL, rel TEXT NOT NULL, dst TEXT NOT NULL, memory_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS detections(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, type TEXT NOT NULL, severity REAL DEFAULT 0.5,
  title TEXT NOT NULL, detail TEXT DEFAULT '', memory_ids TEXT DEFAULT '[]', resolved INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS suggestions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, title TEXT NOT NULL, why TEXT DEFAULT '',
  action TEXT DEFAULT '', priority REAL DEFAULT 0.5, based_on TEXT DEFAULT '[]', status TEXT DEFAULT 'open'
);
CREATE TABLE IF NOT EXISTS decisions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, question TEXT NOT NULL, result TEXT NOT NULL,
  outcome TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, region TEXT, type TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS experiences(
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, query TEXT, memory_id INTEGER, kind TEXT, emb BLOB
);
CREATE INDEX IF NOT EXISTS exp_mem ON experiences(memory_id);
CREATE TABLE IF NOT EXISTS questions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, exam TEXT DEFAULT '', subject TEXT DEFAULT '', year TEXT DEFAULT '',
  stem TEXT NOT NULL, options TEXT DEFAULT '[]', answer TEXT DEFAULT '', source TEXT DEFAULT 'imported', created REAL,
  explanation TEXT DEFAULT '', topic TEXT DEFAULT '', ext_id TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS kv(key TEXT PRIMARY KEY, value TEXT);
"""

STOP = set("a an and are as at be but by for from has have how i if in into is it its me my of on or so that the their them "
           "then there these they this to was we were what when where which who why will with you your do does did can could "
           "should would about".split())

# Which part of the brain a memory "lives" in, for the visualisation.
def region_of(kind: str, modality: str) -> str:
    if modality == "vision":
        return "visual"
    if modality == "audio":
        return "auditory"
    if kind == "insight":
        return "prefrontal"
    if kind == "semantic":
        return "neocortex"
    return "hippocampus"


class EventBus:
    """Fan-out of brain activity to the UI (server-sent events)."""

    def __init__(self) -> None:
        self.subscribers: set[asyncio.Queue] = set()

    def publish(self, event: dict) -> None:
        for q in list(self.subscribers):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                pass

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self.subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self.subscribers.discard(q)


class Store:
    def __init__(self) -> None:
        self.db = sqlite3.connect(DB_PATH, check_same_thread=False, isolation_level=None)
        self._lock = threading.RLock()
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.bus = EventBus()
        self.ids = np.zeros(0, dtype=np.int64)
        self.mat = np.zeros((0, 0), dtype=np.float32)
        self._pos: dict[int, int] = {}
        self._layout_cache: tuple[int, dict[int, list[float]]] | None = None
        self._load_vectors()

    # ------------------------------------------------------------------ basics
    # One connection is shared by the event loop and by worker threads (plain `def` routes run in a thread pool).
    # Two threads inside it at once raise "bad parameter or other API misuse", so every statement takes this lock.
    def q(self, sql: str, args: tuple | list = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, args).fetchall()

    def x(self, sql: str, args: tuple | list = ()) -> sqlite3.Cursor:
        with self._lock:
            return self.db.execute(sql, args)

    def kv_get(self, key: str, default: Any = None) -> Any:
        r = self.q("SELECT value FROM kv WHERE key=?", (key,))
        return json.loads(r[0]["value"]) if r else default

    def kv_set(self, key: str, value: Any) -> None:
        self.x("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               (key, json.dumps(value)))

    def emit(self, region: str, type_: str, detail: str = "", ids: list[int] | None = None, **extra) -> None:
        ev = {"ts": time.time(), "region": region, "type": type_, "detail": detail, "ids": ids or [], **extra}
        self.x("INSERT INTO events(ts,region,type,detail) VALUES(?,?,?,?)", (ev["ts"], region, type_, detail[:500]))
        self.bus.publish(ev)

    def _load_vectors(self) -> None:
        rows = self.q("SELECT id, embedding FROM memories WHERE archived=0 AND embedding IS NOT NULL ORDER BY id")
        vecs = [np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]
        dims = {v.shape[0] for v in vecs}
        if len(dims) > 1:  # mixed embedding models; keep the most recent dimension
            keep = vecs[-1].shape[0]
            pairs = [(r["id"], v) for r, v in zip(rows, vecs) if v.shape[0] == keep]
            rows_ids, vecs = [p[0] for p in pairs], [p[1] for p in pairs]
        else:
            rows_ids = [r["id"] for r in rows]
        self.ids = np.asarray(rows_ids, dtype=np.int64)
        self.mat = np.vstack(vecs) if vecs else np.zeros((0, 0), dtype=np.float32)
        self._pos = {int(i): n for n, i in enumerate(self.ids)}
        self._layout_cache = None

    # ---------------------------------------------------------------- memories
    def add(self, content: str, emb: np.ndarray, *, kind: str = "episodic", modality: str = "text",
            source: str = "", importance: float = 0.5, valence: float = 0.0, novelty: float = 1.0,
            gist: str = "", meta: dict | None = None, enriched: bool = False) -> int:
        now = time.time()
        cur = self.x(
            "INSERT INTO memories(kind,modality,content,gist,source,created,last_access,importance,valence,novelty,"
            "enriched,meta,embedding) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (kind, modality, content, gist, source, now, now, importance, valence, novelty, int(enriched),
             json.dumps(meta or {}), emb.astype(np.float32).tobytes()))
        mid = int(cur.lastrowid)
        self.x("INSERT INTO memories_fts(rowid, content, gist) VALUES(?,?,?)", (mid, content, gist))
        if self.mat.size and self.mat.shape[1] != emb.shape[0]:
            self._load_vectors()
        else:
            self.mat = emb[None, :].copy() if not self.mat.size else np.vstack([self.mat, emb[None, :]])
            self.ids = np.append(self.ids, mid)
            self._pos[mid] = len(self.ids) - 1
        self._layout_cache = None
        return mid

    def update(self, mid: int, **fields) -> None:
        if not fields:
            return
        if "meta" in fields and not isinstance(fields["meta"], str):
            fields["meta"] = json.dumps(fields["meta"])
        sets = ", ".join(f"{k}=?" for k in fields)
        self.x(f"UPDATE memories SET {sets} WHERE id=?", (*fields.values(), mid))
        if "gist" in fields:
            row = self.q("SELECT content, gist FROM memories WHERE id=?", (mid,))
            if row:
                self.x("DELETE FROM memories_fts WHERE rowid=?", (mid,))
                self.x("INSERT INTO memories_fts(rowid, content, gist) VALUES(?,?,?)", (mid, row[0]["content"], row[0]["gist"]))

    def get(self, mid: int) -> dict | None:
        r = self.q("SELECT * FROM memories WHERE id=?", (mid,))
        return self._row(r[0]) if r else None

    def get_many(self, ids: list[int]) -> list[dict]:
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        by_id = {r["id"]: self._row(r) for r in self.q(f"SELECT * FROM memories WHERE id IN ({marks})", ids)}
        return [by_id[i] for i in ids if i in by_id]

    @staticmethod
    def _row(r: sqlite3.Row) -> dict:
        d = dict(r)
        d.pop("embedding", None)
        d["meta"] = json.loads(d.get("meta") or "{}")
        d["region"] = region_of(d["kind"], d["modality"])
        return d

    def delete(self, mid: int) -> None:
        self.x("DELETE FROM memories WHERE id=?", (mid,))
        self.x("DELETE FROM memories_fts WHERE rowid=?", (mid,))
        self.x("DELETE FROM synapses WHERE a=? OR b=?", (mid, mid))
        self.x("DELETE FROM memory_concepts WHERE memory_id=?", (mid,))
        self.x("DELETE FROM relations WHERE memory_id=?", (mid,))
        self.x("DELETE FROM experiences WHERE memory_id=?", (mid,))
        self.x("DELETE FROM concepts WHERE id NOT IN (SELECT concept_id FROM memory_concepts)")
        self._load_vectors()

    def delete_source(self, source: str) -> int:
        ids = [r["id"] for r in self.q("SELECT id FROM memories WHERE source=?", (source,))]
        for i in ids:
            self.x("DELETE FROM memories WHERE id=?", (i,))
            self.x("DELETE FROM memories_fts WHERE rowid=?", (i,))
            self.x("DELETE FROM synapses WHERE a=? OR b=?", (i, i))
            self.x("DELETE FROM memory_concepts WHERE memory_id=?", (i,))
            self.x("DELETE FROM relations WHERE memory_id=?", (i,))
            self.x("DELETE FROM experiences WHERE memory_id=?", (i,))
        self.x("DELETE FROM concepts WHERE id NOT IN (SELECT concept_id FROM memory_concepts)")
        self._load_vectors()
        return len(ids)

    def archive(self, mid: int) -> None:
        self.x("UPDATE memories SET archived=1 WHERE id=?", (mid,))
        self._load_vectors()

    def vector(self, mid: int) -> np.ndarray | None:
        p = self._pos.get(mid)
        return None if p is None else self.mat[p]

    # ---------------------------------------------------------------- synapses
    def link(self, a: int, b: int, weight: float, kind: str = "similar", add: bool = False) -> None:
        if a == b:
            return
        a, b = (a, b) if a < b else (b, a)
        w = max(0.0, min(1.0, weight))
        if add:
            self.x("INSERT INTO synapses(a,b,weight,kind,updated) VALUES(?,?,?,?,?) "
                   "ON CONFLICT(a,b) DO UPDATE SET weight=MIN(1.0, weight+?), updated=excluded.updated",
                   (a, b, max(w, 0.3), kind, time.time(), w))
        else:
            self.x("INSERT INTO synapses(a,b,weight,kind,updated) VALUES(?,?,?,?,?) "
                   "ON CONFLICT(a,b) DO UPDATE SET weight=MAX(weight, excluded.weight), updated=excluded.updated",
                   (a, b, w, kind, time.time()))

    def neighbors(self, mid: int, limit: int = 12) -> list[tuple[int, float, str]]:
        rows = self.q("SELECT CASE WHEN a=? THEN b ELSE a END AS n, weight, kind FROM synapses "
                      "WHERE a=? OR b=? ORDER BY weight DESC LIMIT ?", (mid, mid, mid, limit))
        return [(r["n"], r["weight"], r["kind"]) for r in rows]

    # ---------------------------------------------------------------- concepts
    def add_concepts(self, mid: int, names: list[str]) -> None:
        for raw in names[:8]:
            name = re.sub(r"\s+", " ", str(raw).strip().lower())[:60]
            if len(name) < 2:
                continue
            self.x("INSERT INTO concepts(name, mentions) VALUES(?,0) ON CONFLICT(name) DO NOTHING", (name,))
            cid = self.q("SELECT id FROM concepts WHERE name=?", (name,))[0]["id"]
            cur = self.x("INSERT OR IGNORE INTO memory_concepts(memory_id, concept_id) VALUES(?,?)", (mid, cid))
            if cur.rowcount:
                self.x("UPDATE concepts SET mentions=mentions+1 WHERE id=?", (cid,))

    def add_relations(self, mid: int, triples: list[dict]) -> None:
        for t in triples[:6]:
            s, r, d = (str(t.get(k, "")).strip().lower()[:60] for k in ("subject", "relation", "object"))
            if s and r and d:
                self.x("INSERT INTO relations(src,rel,dst,memory_id) VALUES(?,?,?,?)", (s, r, d, mid))

    def concepts_of(self, mid: int) -> list[str]:
        return [r["name"] for r in self.q(
            "SELECT c.name FROM concepts c JOIN memory_concepts mc ON mc.concept_id=c.id WHERE mc.memory_id=?", (mid,))]

    def top_concepts(self, limit: int = 30) -> list[dict]:
        return [dict(r) for r in self.q("SELECT name, mentions FROM concepts ORDER BY mentions DESC, id DESC LIMIT ?", (limit,))]

    # ------------------------------------------------------------------ recall
    def similar(self, emb: np.ndarray, k: int = 8, exclude: int | None = None) -> list[tuple[int, float]]:
        if not self.mat.size or self.mat.shape[1] != emb.shape[0]:
            return []
        sims = self.mat @ emb
        order = np.argsort(-sims)[: k + 1]
        out = [(int(self.ids[i]), float(sims[i])) for i in order if int(self.ids[i]) != exclude]
        return out[:k]

    def _fts(self, text: str, limit: int = 25) -> list[int]:
        toks = [t for t in re.findall(r"[\w']+", text.lower()) if t not in STOP and len(t) > 1][:16]
        if not toks:
            return []
        match = " OR ".join('"' + t.replace('"', "") + '"' for t in toks)
        try:
            rows = self.q("SELECT rowid FROM memories_fts WHERE memories_fts MATCH ? ORDER BY bm25(memories_fts) LIMIT ?",
                          (match, limit))
        except sqlite3.OperationalError:
            return []
        return [r["rowid"] for r in rows]

    def recall(self, text: str, emb: np.ndarray, k: int = 8, *, reinforce: bool = True,
               min_rel: float = 0.0, allow: set[int] | None = None) -> list[dict]:
        """Return the k most activated memories for a cue."""
        if not self.mat.size or self.mat.shape[1] != emb.shape[0]:
            return []
        sims = self.mat @ emb
        if allow is not None:      # recall restricted to chosen sources
            sims = np.where(np.fromiter((int(i) in allow for i in self.ids), dtype=bool, count=len(self.ids)), sims, -1.0)
        vec_top = np.argsort(-sims)[:40]
        cand: dict[int, float] = {int(self.ids[i]): float(sims[i]) for i in vec_top if sims[i] > -1.0}
        fts = [i for i in self._fts(text) if i in self._pos and (allow is None or i in allow)]
        lex = {mid: 1.0 - n / max(len(fts), 1) for n, mid in enumerate(fts)}
        for mid in fts:
            cand.setdefault(mid, float(sims[self._pos[mid]]))

        rows = {m["id"]: m for m in self.get_many(list(cand))}
        now = time.time()
        act: dict[int, float] = {}
        rel: dict[int, float] = {}
        for mid, sim in cand.items():
            m = rows.get(mid)
            if not m or m["archived"]:
                continue
            r = sim + 0.12 * lex.get(mid, 0.0)
            age_days = (now - m["last_access"]) / 86400
            mod = (1.0 + 0.15 * m["importance"] + 0.06 * math.log1p(m["strength"])
                   + 0.06 * math.exp(-age_days / 30))
            if m["meta"].get("self_generated"):
                mod *= 0.88  # trust what was perceived more than what the brain itself said
            rel[mid] = r
            act[mid] = r * mod

        # Spreading activation: strongly activated memories excite their neighbours, so a
        # memory can be recalled by association even when it does not match the cue itself.
        seeds = sorted(act, key=act.get, reverse=True)[:6]
        pulled: set[int] = set()
        for rank, s in enumerate(seeds):
            for n, w, kind in self.neighbors(s, 8):
                if n not in self._pos or (allow is not None and n not in allow):
                    continue
                if n not in act:
                    rel[n] = act[n] = float(sims[self._pos[n]])
                gain = 0.38 if rank < 3 and w >= 0.6 else 0.2
                act[n] += gain * act[s] * w
                if rank < 3 and w >= 0.6 and rel[s] >= 0.6:
                    pulled.add(n)

        missing = [i for i in act if i not in rows]
        rows.update({m["id"]: m for m in self.get_many(missing)})
        ranked = sorted((i for i in act if i in rows and not rows[i]["archived"]), key=act.get, reverse=True)
        if not ranked:
            return []
        top = act[ranked[0]]
        out = []
        for mid in ranked[:k]:
            if act[mid] < 0.62 * top or (rel[mid] < min_rel and mid not in pulled):
                continue
            m = rows[mid]
            m["activation"] = round(act[mid], 4)
            m["relevance"] = round(rel[mid], 4)
            m["pulled"] = mid in pulled
            out.append(m)

        if reinforce and out:
            ids = [m["id"] for m in out]
            marks = ",".join("?" * len(ids))
            # Retrieval practice: remembering something makes it stronger.
            self.x(f"UPDATE memories SET access_count=access_count+1, last_access=?, "
                   f"strength=MIN(5.0, strength+0.12) WHERE id IN ({marks})", (now, *ids))
            # Hebbian learning: memories that fire together wire together.
            for i, a in enumerate(ids[:5]):
                for b in ids[i + 1 : 5]:
                    self.link(a, b, 0.04, "hebbian", add=True)
        return out

    # ------------------------------------------------------------------ layout
    def layout(self) -> dict[int, list[float]]:
        """3-D coordinates from PCA of embeddings, so related memories sit together."""
        n = len(self.ids)
        if self._layout_cache and self._layout_cache[0] == n:
            return self._layout_cache[1]
        coords: dict[int, list[float]] = {}
        if n >= 4:
            x = self.mat - self.mat.mean(axis=0)
            try:
                _, _, vt = np.linalg.svd(x, full_matrices=False)
                p = x @ vt[:3].T
                p = p / (np.abs(p).max(axis=0) + 1e-9)
                coords = {int(i): [round(float(v), 3) for v in row] for i, row in zip(self.ids, p)}
            except np.linalg.LinAlgError:
                coords = {}
        if not coords:
            rng = np.random.default_rng(7)
            coords = {int(i): [round(float(v), 3) for v in rng.uniform(-1, 1, 3)] for i in self.ids}
        self._layout_cache = (n, coords)
        return coords

    def graph(self, limit: int = 1500) -> dict:
        rows = self.q("SELECT id,kind,modality,gist,substr(content,1,160) AS preview,importance,strength,valence,source,created "
                      "FROM memories WHERE archived=0 ORDER BY id DESC LIMIT ?", (limit,))
        lay = self.layout()
        nodes, keep = [], set()
        for r in rows:
            keep.add(r["id"])
            nodes.append({"id": r["id"], "region": region_of(r["kind"], r["modality"]), "kind": r["kind"],
                          "modality": r["modality"], "label": r["gist"] or r["preview"],
                          "importance": r["importance"], "strength": r["strength"], "valence": r["valence"],
                          "source": r["source"], "p": lay.get(r["id"], [0, 0, 0])})
        edges = [[r["a"], r["b"], round(r["weight"], 3), r["kind"]] for r in
                 self.q("SELECT a,b,weight,kind FROM synapses ORDER BY weight DESC LIMIT ?", (limit * 4,))
                 if r["a"] in keep and r["b"] in keep]
        return {"nodes": nodes, "edges": edges}

    def stats(self) -> dict:
        one = lambda sql: self.q(sql)[0][0]
        by_region: dict[str, int] = {}
        for r in self.q("SELECT kind, modality, COUNT(*) c FROM memories WHERE archived=0 GROUP BY kind, modality"):
            reg = region_of(r["kind"], r["modality"])
            by_region[reg] = by_region.get(reg, 0) + r["c"]
        size = sum(f.stat().st_size for f in MEMORY.rglob("*") if f.is_file() and "models" not in f.parts and "voices" not in f.parts)
        return {
            "memories": one("SELECT COUNT(*) FROM memories WHERE archived=0"),
            "archived": one("SELECT COUNT(*) FROM memories WHERE archived=1"),
            "synapses": one("SELECT COUNT(*) FROM synapses"),
            "concepts": one("SELECT COUNT(*) FROM concepts"),
            "relations": one("SELECT COUNT(*) FROM relations"),
            "pending": one("SELECT COUNT(*) FROM memories WHERE enriched=0 AND archived=0"),
            "unconsolidated": one("SELECT COUNT(*) FROM memories WHERE consolidated=0 AND kind='episodic' AND archived=0"),
            "detections": one("SELECT COUNT(*) FROM detections WHERE resolved=0"),
            "suggestions": one("SELECT COUNT(*) FROM suggestions WHERE status='open'"),
            "by_region": by_region,
            "bytes": size,
            "path": str(MEMORY),
        }


store = Store()
