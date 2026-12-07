"""The image library: openly licensed pathology, clinical and radiology images with their source captions.

Captions come from the image's source page, never from a model. Every image carries a review status
(unreviewed / approved / rejected) so a teacher decides what students can rely on.
"""
from __future__ import annotations

import re

from .config import MEMORY
from .memory import store

DIR = MEMORY / "library"
store.x("""CREATE TABLE IF NOT EXISTS images(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, subject TEXT, section TEXT, topic TEXT,
  title TEXT, caption TEXT, licence TEXT, author TEXT, source_url TEXT, file TEXT, status TEXT DEFAULT 'unreviewed', note TEXT DEFAULT '', added REAL,
  UNIQUE(source_url))""")
_STOP = set("of the and with in on for a an to show me image picture photo slide histology histopathology specimen gross clinical "
            "xray x ray radiograph what does look like please see explain describe tell about is are how why causes cause types type features feature "
            "management treatment diagnosis pathology pathogenesis disease syndrome sign signs draw write short note notes define definition".split())


def _tokens(text: str) -> list[str]:
    return [t for t in re.findall(r"[a-z]+", text.lower()) if t not in _STOP and len(t) > 2]


def listing(q: str = "", kind: str = "", subject: str = "", status: str = "", limit: int = 150) -> list[dict]:
    sql, args = "SELECT * FROM images WHERE 1=1", []
    for col, val in (("kind", kind), ("subject", subject), ("status", status)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    rows = [dict(r) for r in store.q(sql + " ORDER BY subject, section, topic, id", args)]
    if q.strip():
        scored = [(score(q, r), r) for r in rows]
        rows = [r for sc, r in sorted((x for x in scored if x[0] > 0), key=lambda x: -x[0])]
    return rows[:limit]


def score(q: str, r: dict) -> float:
    want = _tokens(q)
    if not want:
        return 0.0
    topic, rest = (r["topic"] or "").lower(), ((r["title"] or "") + " " + (r["caption"] or "")).lower()
    hit = sum(2.0 if w[:6] in topic else 1.0 if w[:6] in rest else 0.0 for w in want)
    full = sum(1 for w in want if w[:6] in topic or w[:6] in rest) / len(want)
    return hit * full if full >= 0.6 else 0.0


def find(q: str, n: int = 3) -> list[dict]:
    """Best images for a topic: approved first, rejected never."""
    rows = [dict(r) for r in store.q("SELECT * FROM images WHERE status!='rejected'")]
    ranked = sorted(((score(q, r) + (0.5 if r["status"] == "approved" else 0), r) for r in rows), key=lambda x: -x[0])
    return [r for s, r in ranked if s >= 2][:n]


def _same(w: str, t: str) -> bool:
    """Whole-word match that forgives plurals and endings ("lung" ~ "lungs") but not look-alikes ("thalassemia" is not "thalamus")."""
    if w == t:
        return True
    if min(len(w), len(t)) < 4 or abs(len(w) - len(t)) > 3:
        return False
    k = max(4, min(len(w), len(t)) - 1)
    return w[:k] == t[:k]


def find_uploads(q: str, n: int = 6) -> list[dict]:
    """The pictures the faculty uploaded whose name or description fit the question. Nothing else is ever shown on the board."""
    want = _tokens(q)
    if not want:
        return []
    out = []
    for r in store.q("SELECT * FROM images WHERE source_url LIKE 'upload:%' AND status!='rejected'"):
        r = dict(r)
        topic, rest = set(_tokens(r["topic"] or "")), set(_tokens((r["title"] or "") + " " + (r["caption"] or "")))
        in_topic = [any(_same(w, t) for t in topic) for w in want]
        in_rest = [any(_same(w, t) for t in rest) for w in want]
        hit = sum(2.0 if a else 1.0 if b else 0.0 for a, b in zip(in_topic, in_rest))
        cover = sum(1 for a, b in zip(in_topic, in_rest) if a or b) / len(want)
        if hit and cover >= 0.5:
            out.append((hit * cover, r))
    return [r for _, r in sorted(out, key=lambda x: -x[0])][:n]


def review(image_id: int, status: str, note: str = "") -> None:
    store.x("UPDATE images SET status=?, note=? WHERE id=?", (status, note[:500], image_id))


def place(image_id: int, subject: str, section: str, topic: str) -> None:
    """File an image under Subject > Topic (section) > Subtopic (topic)."""
    store.x("UPDATE images SET subject=?, section=?, topic=? WHERE id=?", (subject.strip()[:60], section.strip()[:120], topic.strip()[:120], image_id))


def outline() -> list[dict]:
    """Subject > Topic > Subtopic with image counts, for the browser and for the admin's pickers."""
    out: dict[str, dict[str, dict[str, int]]] = {}
    for r in store.q("SELECT subject, section, topic, COUNT(*) n FROM images WHERE status!='rejected' GROUP BY subject, section, topic ORDER BY subject, section, topic"):
        out.setdefault(r["subject"] or "Unfiled", {}).setdefault(r["section"] or "General", {})[r["topic"] or "General"] = r["n"]
    return [{"subject": s, "topics": [{"topic": t, "subtopics": [{"subtopic": st, "n": n} for st, n in sts.items()]} for t, sts in ts.items()]} for s, ts in out.items()]


def summary() -> dict:
    by = {r["status"]: r["c"] for r in store.q("SELECT status, COUNT(*) c FROM images GROUP BY status")}
    kinds = {r["kind"]: r["c"] for r in store.q("SELECT kind, COUNT(*) c FROM images GROUP BY kind")}
    return {"total": sum(by.values()), "by_status": by, "by_kind": kinds,
            "topics": store.q("SELECT COUNT(DISTINCT topic||kind) FROM images")[0][0]}
