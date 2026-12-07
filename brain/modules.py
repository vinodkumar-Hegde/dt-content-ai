"""Study modules: the content the admin writes under each syllabus topic.

course > year > subject > topic > SUBTOPIC > blocks, where a block is a piece of text, an image with
annotation pins, a video snippet, or a question with its answer. A student works through a topic's published
subtopics in order, one module after the next.
"""
from __future__ import annotations

import hashlib
import json
import re
import time
import uuid

from .config import MEMORY
from .memory import store

MEDIA = MEMORY / "media"
MEDIA.mkdir(parents=True, exist_ok=True)
KINDS = ("text", "image", "video", "qa", "diagram")
_IMAGE, _VIDEO = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}, {".mp4", ".webm", ".mov", ".m4v"}

store.x("""CREATE TABLE IF NOT EXISTS subtopics(
    id INTEGER PRIMARY KEY, subject TEXT, topic TEXT, name TEXT, pos INTEGER DEFAULT 0, status TEXT DEFAULT 'draft',
    sources TEXT DEFAULT '[]', updated REAL DEFAULT 0)""")
try:
    store.x("ALTER TABLE subtopics ADD COLUMN course TEXT DEFAULT 'mbbs'")
except Exception:
    pass
for _c, _d in (("reviewed_by", "''"), ("reviewed_at", "0")):
    try:
        store.x(f"ALTER TABLE subtopics ADD COLUMN {_c} DEFAULT {_d}")
    except Exception:
        pass
store.x("CREATE TABLE IF NOT EXISTS blocks(id INTEGER PRIMARY KEY, subtopic_id INTEGER, pos INTEGER, kind TEXT, data TEXT)")
store.x("CREATE INDEX IF NOT EXISTS blocks_sub ON blocks(subtopic_id, pos)")


_hashes: dict[str, str] = {}            # file name -> content hash
_files: dict[str, str] = {}             # content hash -> file name


def _content_index() -> None:
    if _hashes:
        return
    for f in MEDIA.iterdir():
        if f.is_file():
            h = hashlib.sha1(f.read_bytes()).hexdigest()
            _hashes[f.name] = h
            _files.setdefault(h, f.name)


def content_hash(file: str) -> str:
    _content_index()
    if file not in _hashes and (MEDIA / file).is_file():
        _hashes[file] = hashlib.sha1((MEDIA / file).read_bytes()).hexdigest()
    return _hashes.get(file, "")


# set by sources.py: the labels saved with a picture in Memory, found by the picture's content
asset_labels = lambda file: []


def save_media(name: str, raw: bytes) -> dict:
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    kind = "image" if ext in _IMAGE else "video" if ext in _VIDEO else ""
    if not kind:
        raise ValueError("Upload an image (png, jpg, webp, gif, svg) or a video (mp4, webm, mov).")
    _content_index()
    h = hashlib.sha1(raw).hexdigest()
    if h in _files and (MEDIA / _files[h]).is_file():          # the same picture again: one file, so its labels are shared
        return {"file": _files[h], "kind": kind}
    stem = re.sub(r"[^a-z0-9]+", "-", name.rsplit(".", 1)[0].lower()).strip("-")[:40] or "file"
    file = f"{stem}-{uuid.uuid4().hex[:6]}{ext}"
    (MEDIA / file).write_bytes(raw)
    _hashes[file] = h
    _files[h] = file
    return {"file": file, "kind": kind}


def _clean(block: dict) -> dict | None:
    kind = block.get("kind")
    if kind not in KINDS:
        return None
    s = lambda k, n=4000: str(block.get(k) or "").strip()[:n]
    if kind == "text":
        d = {"title": s("title", 160), "body": s("body", 12000)}
        return d if d["body"] or d["title"] else None
    if kind == "image":
        pins = []
        for p in block.get("annotations") or []:
            try:
                x, y = max(0.0, min(100.0, float(p.get("x")))), max(0.0, min(100.0, float(p.get("y"))))
            except (TypeError, ValueError):
                continue
            if str(p.get("label") or "").strip():
                pins.append({"x": round(x, 1), "y": round(y, 1), "label": str(p["label"]).strip()[:80], "note": str(p.get("note") or "").strip()[:300]})
        d = {"file": s("file", 200), "caption": s("caption", 400), "credit": s("credit", 300), "source_url": s("source_url", 500), "annotations": pins[:24]}
        return d if d["file"] else None
    if kind == "diagram":
        d = {"type": "mind" if block.get("type") == "mind" else "flow", "title": s("title", 120), "text": s("text", 8000), "caption": s("caption", 300)}
        return d if d["text"] else None
    if kind == "video":
        d = {"file": s("file", 200), "caption": s("caption", 400)}
        return d if d["file"] else None
    d = {"type": "mcq" if block.get("type") == "mcq" else "short", "q": s("q", 1200)}
    if not d["q"]:
        return None
    if d["type"] == "mcq":
        d["options"] = [str(o).strip()[:400] for o in (block.get("options") or []) if str(o).strip()][:6]
        try:
            d["answer"] = max(0, min(len(d["options"]) - 1, int(block.get("answer") or 0)))
        except (TypeError, ValueError):
            d["answer"] = 0
        d["explain"] = s("explain", 1500)
        if len(d["options"]) < 2:
            return None
    else:
        d["a"] = s("a", 3000)
    return d


def _sub(r, with_blocks: bool = False) -> dict:
    d = dict(r)
    d["sources"] = json.loads(d.get("sources") or "[]")
    if with_blocks:
        d["blocks"] = [{"id": b["id"], "kind": b["kind"], **json.loads(b["data"])} for b in store.q("SELECT * FROM blocks WHERE subtopic_id=? ORDER BY pos, id", (d["id"],))]
        for b in d["blocks"]:                                  # a picture labelled in Memory carries its labels into every module that uses it
            if b["kind"] == "image" and not b.get("annotations"):
                labels = asset_labels(b.get("file", ""))
                if labels:
                    b["annotations"], b["labels_from"] = [dict(p) for p in labels], "memory"
    return d


def listing(subject: str = "", topic: str = "", published_only: bool = True, course: str = "") -> list[dict]:
    sql, args = "SELECT s.*, (SELECT COUNT(*) FROM blocks b WHERE b.subtopic_id=s.id) AS n FROM subtopics s WHERE 1=1", []
    for col, val in (("subject", subject), ("topic", topic), ("course", course)):
        if val:
            sql += f" AND s.{col}=?"
            args.append(val)
    if published_only:
        sql += " AND s.status='published'"
    return [_sub(r) for r in store.q(sql + " ORDER BY s.subject, s.topic, s.pos, s.id", args)]


def get(sub_id: int, published_only: bool = False) -> dict | None:
    r = store.q("SELECT * FROM subtopics WHERE id=?", (sub_id,))
    if not r or (published_only and r[0]["status"] != "published"):
        return None
    return _sub(r[0], with_blocks=True)


def create(subject: str, topic: str, name: str, course: str = "mbbs") -> dict:
    pos = store.q("SELECT COALESCE(MAX(pos), -1) + 1 AS p FROM subtopics WHERE course=? AND subject=? AND topic=?", (course, subject, topic))[0]["p"]
    cur = store.x("INSERT INTO subtopics(subject,topic,name,pos,updated,course) VALUES(?,?,?,?,?,?)", (subject, topic, name.strip()[:140], pos, time.time(), course))
    return get(int(cur.lastrowid))


def save(sub_id: int, name: str | None = None, status: str | None = None, pos: int | None = None,
         blocks: list[dict] | None = None, sources: list | None = None, reviewer: str | None = None) -> dict | None:
    if not store.q("SELECT id FROM subtopics WHERE id=?", (sub_id,)):
        return None
    if name is not None and name.strip():
        store.x("UPDATE subtopics SET name=? WHERE id=?", (name.strip()[:140], sub_id))
    if status in ("draft", "published"):
        store.x("UPDATE subtopics SET status=? WHERE id=?", (status, sub_id))
    if pos is not None:
        store.x("UPDATE subtopics SET pos=? WHERE id=?", (int(pos), sub_id))
    if sources is not None:
        store.x("UPDATE subtopics SET sources=? WHERE id=?", (json.dumps(sources[:20]), sub_id))
    if blocks is not None:                                   # changed content is no longer what was reviewed
        store.x("UPDATE subtopics SET reviewed_by='', reviewed_at=0 WHERE id=?", (sub_id,))
    if status == "published" and reviewer and reviewer.strip():
        store.x("UPDATE subtopics SET reviewed_by=?, reviewed_at=? WHERE id=?", (reviewer.strip()[:80], time.time(), sub_id))
    if blocks is not None:
        clean = [(b.get("kind"), c) for b in blocks if (c := _clean(b))]
        store.x("DELETE FROM blocks WHERE subtopic_id=?", (sub_id,))
        for i, (kind, data) in enumerate(clean):
            store.x("INSERT INTO blocks(subtopic_id,pos,kind,data) VALUES(?,?,?,?)", (sub_id, i, kind, json.dumps(data)))
    store.x("UPDATE subtopics SET updated=? WHERE id=?", (time.time(), sub_id))
    return get(sub_id)


def remove(sub_id: int) -> None:
    store.x("DELETE FROM blocks WHERE subtopic_id=?", (sub_id,))
    store.x("DELETE FROM subtopics WHERE id=?", (sub_id,))


def outline(course: str = "") -> dict:
    """{(subject, topic): [subtopic rows]} for the syllabus pages."""
    out: dict[tuple[str, str], list[dict]] = {}
    for r in listing(published_only=False, course=course):
        out.setdefault((r["subject"], r["topic"]), []).append({"id": r["id"], "name": r["name"], "status": r["status"], "blocks": r["n"], "updated": r["updated"], "reviewed_by": r["reviewed_by"] or ""})
    return out
