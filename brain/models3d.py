"""3-D anatomy models: a small library the student can turn around and look at.

Seeded from BodyParts3D (an open anatomical model set, CC BY-SA 2.1 Japan: the credit must be shown wherever a model is shown).
An admin can add more (.stl, .glb, .gltf, .obj), rename, describe, hide or remove any of them.
A model is offered under a chat answer when the question names the structure.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from .bank import tokens
from .config import MEMORY
from .memory import store

DIR = Path(MEMORY) / "kb3d"
DIR.mkdir(parents=True, exist_ok=True)
KINDS = ("stl", "glb", "gltf", "obj")
BP3D = {"source": "BodyParts3D", "license": "CC BY-SA 2.1 JP",
        "credit": "BodyParts3D, © The Database Center for Life Science, licensed under CC Attribution-Share Alike 2.1 Japan"}

store.x("""CREATE TABLE IF NOT EXISTS kb_models(id INTEGER PRIMARY KEY, subject TEXT, name TEXT, file TEXT UNIQUE, bytes INTEGER DEFAULT 0, source TEXT DEFAULT '', license TEXT DEFAULT '',
  credit TEXT DEFAULT '', description TEXT DEFAULT '', status TEXT DEFAULT 'live', added REAL)""")

_SIDE = {"right", "left", "of", "the", "nsn", "wall", "body"}
try:                                                                     # the assembled atlases that ship with the app (every part in its true place)
    ATLAS = json.loads((Path(__file__).resolve().parent.parent / "web" / "models" / "anatomy" / "manifest.json").read_text())
except (OSError, ValueError):
    ATLAS = {}


def seed() -> int:
    """Registers the open models that are on disk but not yet listed (names come from the data set's own parts list)."""
    listing = DIR / "bodyparts3d.json"
    if not listing.exists():
        return 0
    added = 0
    for name, fid in json.loads(listing.read_text()):
        f = DIR / f"{fid}.stl"
        if f.exists() and f.stat().st_size > 1000 and not store.q("SELECT 1 FROM kb_models WHERE file=?", (f.name,)):
            store.x("INSERT INTO kb_models(subject,name,file,bytes,source,license,credit,added) VALUES(?,?,?,?,?,?,?,?)",
                    ("Anatomy", name[:1].upper() + name[1:], f.name, f.stat().st_size, BP3D["source"], BP3D["license"], BP3D["credit"], time.time()))
            added += 1
    return added


def _row(r) -> dict:
    d = dict(r)
    d["url"] = f"/kb3d/{d['file']}"
    d["format"] = d["file"].rsplit(".", 1)[-1].lower()
    return d


def listing(q: str = "", subject: str = "", live_only: bool = True) -> list[dict]:
    where, args = [], []
    if live_only:
        where.append("status='live'")
    if subject:
        where.append("subject=?"); args.append(subject)
    if q.strip():
        where.append("(name LIKE ? OR description LIKE ?)"); args += [f"%{q.strip()}%"] * 2
    return [_row(r) for r in store.q("SELECT * FROM kb_models" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY name", args)]


def add(subject: str, name: str, filename: str, size: int) -> int:
    return store.x("INSERT INTO kb_models(subject,name,file,bytes,source,added) VALUES(?,?,?,?,?,?)", (subject, name, filename, size, "uploaded", time.time())).lastrowid


def update(mid: int, name: str | None = None, description: str | None = None, status: str | None = None, credit: str | None = None) -> bool:
    if not store.q("SELECT 1 FROM kb_models WHERE id=?", (mid,)):
        return False
    for col, val in (("name", name), ("description", description), ("status", status if status in ("live", "hidden") else None), ("credit", credit)):
        if val is not None:
            store.x(f"UPDATE kb_models SET {col}=? WHERE id=?", (val.strip()[:1500], mid))
    return True


def remove(mid: int) -> bool:
    r = store.q("SELECT file FROM kb_models WHERE id=?", (mid,))
    if not r:
        return False
    store.x("DELETE FROM kb_models WHERE id=?", (mid,))
    p = DIR / Path(r[0]["file"]).name
    if p.exists() and p.resolve().is_relative_to(DIR.resolve()):
        p.unlink()
    return True


def find(question: str, limit: int = 3) -> list[dict]:
    """Models whose structure is named in the question: every real word of the model's name must be in it ("liver", "right femur" for "femur")."""
    want = set(re.findall(r"[a-z]+", question.lower())) | set(tokens(question))
    want |= {w[:-1] for w in want if w.endswith("s")} | {w + "s" for w in want}
    out = []
    for m in listing():
        words = [w for w in re.findall(r"[a-z]+", m["name"].lower()) if w not in _SIDE]
        if words and all(w in want for w in words):
            out.append((len(words), m))
    out.sort(key=lambda x: -x[0])
    return [m for _, m in out[:limit]]


def atlas_find(question: str, atlas: dict | None = None, limit: int = 2) -> list[dict]:
    """Structures of the assembled 3-D atlas that a question names: the student is taken to the body with that structure picked out."""
    atlas = ATLAS if atlas is None else atlas
    want = set(re.findall(r"[a-z]+", question.lower()))
    want |= {w[:-1] for w in want if w.endswith("s")} | {w + "s" for w in want}
    hits, seen = [], set()
    for key, m in atlas.items():
        for part in m.get("parts", []):
            words = [w for w in re.findall(r"[a-z]+", part.lower()) if w not in _SIDE]
            base = " ".join(words)
            if words and base not in seen and all(w in want for w in words):
                side = re.match(r"(right|left) ", part.lower())
                if side and side.group(1) not in want and ("right" in want or "left" in want):
                    continue                                              # asked about the other side
                seen.add(base); hits.append((len(words), {"model": key, "part": part, "label": base.capitalize(), "title": m.get("title", key)}))
    hits.sort(key=lambda x: -x[0])
    out = [h for _, h in hits[:limit]]
    if not out:                                                           # no single structure named, but a whole system is ("the heart", "the skull")
        for key, m in atlas.items():
            words = [w for w in re.findall(r"[a-z]+", m.get("title", "").lower()) if w not in ("and", "of", "the", "system", "major", "deep", "structures")]
            if words and words[0] in want and not key.startswith("muscles"):
                out.append({"model": key, "part": "", "label": m.get("title", key), "title": m.get("title", key)})
                break
    return out
