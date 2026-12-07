"""Courses and their structure: course > year (or group) > subject > topic, with the modules under each topic.

The structure lives in the database so an admin can create, rename and remove any level from the Content Studio.
It is seeded once: MBBS from content/syllabus.json (a draft that follows the medical council curriculum headings),
and NEET PG and Residency as ready-to-fill courses. Modules are filed by course, subject and topic name.
"""
from __future__ import annotations

import json
import re

from . import modules
from .bank import tokens
from .config import ROOT
from .memory import store

_FILE = ROOT / "content" / "syllabus.json"
_GENERIC = {"system", "systems", "disorders", "disorder", "diseases", "disease", "general", "drugs", "and", "the", "tract", "problems", "management", "clinical"}
KINDS = ("year", "subject", "topic")

store.x("CREATE TABLE IF NOT EXISTS courses(slug TEXT PRIMARY KEY, name TEXT, blurb TEXT DEFAULT '', level1 TEXT DEFAULT 'Year', pos INTEGER DEFAULT 0)")
store.x("CREATE TABLE IF NOT EXISTS nodes(id INTEGER PRIMARY KEY, course TEXT, kind TEXT, parent INTEGER DEFAULT 0, name TEXT, sub TEXT DEFAULT '', slug TEXT DEFAULT '', pos INTEGER DEFAULT 0)")
store.x("CREATE INDEX IF NOT EXISTS nodes_c ON nodes(course, kind, parent)")


def _file() -> dict:
    try:
        return json.loads(_FILE.read_text())
    except (OSError, ValueError):
        return {"phases": []}


def _add(course: str, kind: str, parent: int, name: str, sub: str = "", slug: str = "", pos: int = 0) -> int:
    return int(store.x("INSERT INTO nodes(course,kind,parent,name,sub,slug,pos) VALUES(?,?,?,?,?,?,?)", (course, kind, parent, name, sub, slug, pos)).lastrowid)


def _seed() -> None:
    if store.q("SELECT 1 FROM courses LIMIT 1"):
        return
    phases = _file().get("phases", [])
    store.x("INSERT INTO courses VALUES(?,?,?,?,?)", ("mbbs", "MBBS", "The four years of MBBS: notes, diagrams and questions, topic by topic.", "Year", 0))
    store.x("INSERT INTO courses VALUES(?,?,?,?,?)", ("neetpg", "NEET PG", "Revision by subject, with real exam questions solved to the key.", "Group", 1))
    store.x("INSERT INTO courses VALUES(?,?,?,?,?)", ("residency", "Residency", "Solve case and revision by super-speciality.", "Group", 2))
    for i, ph in enumerate(phases):
        y = _add("mbbs", "year", 0, ph["year"], ph["name"], ph["id"], i)
        for j, s in enumerate(ph["subjects"]):
            sid = _add("mbbs", "subject", y, s["name"], pos=j)
            for k, t in enumerate(s["topics"]):
                _add("mbbs", "topic", sid, t, pos=k)
    y = _add("neetpg", "year", 0, "All subjects", "Revision by subject", "all", 0)
    n = 0
    for ph in phases:
        for s in ph["subjects"]:
            sid = _add("neetpg", "subject", y, s["name"], pos=n)
            n += 1
            for k, t in enumerate(s["topics"]):
                _add("neetpg", "topic", sid, t, pos=k)
    from .cases import SPECIALITIES
    y = _add("residency", "year", 0, "Super-specialities", "", "all", 0)
    for j, s in enumerate(SPECIALITIES):
        _add("residency", "subject", y, s, pos=j)


_seed()


# ------------------------------------------------------------------ reading
def courses() -> list[dict]:
    out = []
    for c in store.q("SELECT * FROM courses ORDER BY pos, slug"):
        yrs = [{"id": r["slug"] or f"n{r['id']}", "nid": r["id"], "year": r["name"], "name": r["sub"]}
               for r in store.q("SELECT * FROM nodes WHERE course=? AND kind='year' ORDER BY pos, id", (c["slug"],))]
        out.append({**dict(c), "years": yrs, "modules": store.q("SELECT COUNT(*) n FROM subtopics WHERE course=? AND status='published'", (c["slug"],))[0]["n"]})
    return out


def _keys(name: str) -> set[str]:
    return {t[:-1] if t.endswith("s") and len(t) > 4 else t for t in tokens(name) if t not in _GENERIC and len(t) > 3}


def tree(course: str = "mbbs") -> dict:
    """The course with, for every topic, the modules filed under it and what exists around it."""
    c = store.q("SELECT * FROM courses WHERE slug=?", (course,)) or store.q("SELECT * FROM courses ORDER BY pos LIMIT 1")
    info = dict(c[0]) if c else {"slug": course, "name": course, "level1": "Year", "blurb": ""}
    course = info["slug"]
    nodes = [dict(r) for r in store.q("SELECT * FROM nodes WHERE course=? ORDER BY pos, id", (course,))]
    approved = [dict(r) for r in store.q("SELECT id, title, subject, chapter FROM topics WHERE status='approved'")]
    waiting = [dict(r) for r in store.q("SELECT subject, chapter FROM topics WHERE status='in_review'")]
    images: dict[str, list[set[str]]] = {}
    for r in store.q("SELECT subject, topic FROM images WHERE status!='rejected'"):
        images.setdefault(r["subject"], []).append(_keys(r["topic"]))
    subs = modules.outline(course)
    phases = []
    for y in (n for n in nodes if n["kind"] == "year"):
        ph = {"id": y["slug"] or f"n{y['id']}", "nid": y["id"], "year": y["name"], "name": y["sub"], "subjects": []}
        for s in (n for n in nodes if n["kind"] == "subject" and n["parent"] == y["id"]):
            sub = {"nid": s["id"], "name": s["name"], "topics": []}
            for t in (n for n in nodes if n["kind"] == "topic" and n["parent"] == s["id"]):
                name = t["name"]
                low, keys = name.lower(), _keys(name)
                mine = [{"id": a["id"], "title": a["title"]} for a in approved if a["subject"] == s["name"]
                        and ((a["chapter"] or "").lower() == low or (keys and keys <= _keys(a["title"])) or (_keys(a["title"]) and _keys(a["title"]) <= keys))]
                sub["topics"].append({"nid": t["id"], "name": name, "validated": mine, "subtopics": subs.get((s["name"], name), []),
                                      "in_review": sum(1 for a in waiting if a["subject"] == s["name"] and (a["chapter"] or "").lower() == low),
                                      "images": sum(1 for k in images.get(s["name"], []) if keys and k & keys)})
            sub["covered"] = sum(1 for r in sub["topics"] if r["validated"] or any(x["status"] == "published" for x in r["subtopics"]))
            ph["subjects"].append(sub)
        phases.append(ph)
    return {"course": info, "note": "", "phases": phases}


# ------------------------------------------------------------------ editing
def _slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30] or "course"
    slug, n = base, 2
    while store.q("SELECT 1 FROM courses WHERE slug=?", (slug,)):
        slug, n = f"{base}-{n}", n + 1
    return slug


def add_course(name: str, level1: str = "Year", blurb: str = "") -> str:
    name = name.strip()[:60]
    if not name:
        raise ValueError("Give the course a name.")
    if store.q("SELECT 1 FROM courses WHERE lower(name)=?", (name.lower(),)):
        raise ValueError("A course with that name already exists.")
    slug = _slug(name)
    pos = store.q("SELECT COALESCE(MAX(pos), -1) + 1 p FROM courses")[0]["p"]
    store.x("INSERT INTO courses VALUES(?,?,?,?,?)", (slug, name, blurb.strip()[:200], (level1.strip() or "Year")[:20], pos))
    return slug


def edit_course(slug: str, name: str | None, level1: str | None, blurb: str | None) -> None:
    for col, val in (("name", name), ("level1", level1), ("blurb", blurb)):
        if val is not None and (val.strip() or col == "blurb"):
            store.x(f"UPDATE courses SET {col}=? WHERE slug=?", (val.strip()[:200], slug))


def delete_course(slug: str) -> None:
    n = store.q("SELECT COUNT(*) n FROM subtopics WHERE course=?", (slug,))[0]["n"]
    if n:
        raise ValueError(f"This course still has {n} module(s). Delete them first.")
    store.x("DELETE FROM nodes WHERE course=?", (slug,))
    store.x("DELETE FROM courses WHERE slug=?", (slug,))


def _node(nid: int) -> dict:
    r = store.q("SELECT * FROM nodes WHERE id=?", (nid,))
    if not r:
        raise ValueError("That item no longer exists.")
    return dict(r[0])


def add_node(course: str, kind: str, parent: int, name: str, sub: str = "") -> int:
    name = name.strip()[:120]
    if kind not in KINDS or not name:
        raise ValueError("Give it a name.")
    if kind != "year":
        up = _node(parent)
        if up["course"] != course or KINDS.index(up["kind"]) != KINDS.index(kind) - 1:
            raise ValueError("It cannot be added there.")
    else:
        parent = 0
    if kind == "subject" and store.q("SELECT 1 FROM nodes WHERE course=? AND kind='subject' AND lower(name)=?", (course, name.lower())):
        raise ValueError("This course already has a subject with that name.")
    if kind != "subject" and store.q("SELECT 1 FROM nodes WHERE course=? AND kind=? AND parent=? AND lower(name)=?", (course, kind, parent, name.lower())):
        raise ValueError("That name is already used here.")
    pos = store.q("SELECT COALESCE(MAX(pos), -1) + 1 p FROM nodes WHERE course=? AND kind=? AND parent=?", (course, kind, parent))[0]["p"]
    return _add(course, kind, parent, name, sub.strip()[:80], "", pos)


def rename_node(nid: int, name: str, sub: str | None = None) -> None:
    n, name = _node(nid), name.strip()[:120]
    if not name:
        raise ValueError("Give it a name.")
    if name != n["name"]:
        if n["kind"] == "subject" and store.q("SELECT 1 FROM nodes WHERE course=? AND kind='subject' AND lower(name)=? AND id!=?", (n["course"], name.lower(), nid)):
            raise ValueError("This course already has a subject with that name.")
        if n["kind"] != "subject" and store.q("SELECT 1 FROM nodes WHERE course=? AND kind=? AND parent=? AND lower(name)=? AND id!=?", (n["course"], n["kind"], n["parent"], name.lower(), nid)):
            raise ValueError("That name is already used here.")
        if n["kind"] == "subject":                       # modules are filed by name, so they follow the rename
            store.x("UPDATE subtopics SET subject=? WHERE course=? AND subject=?", (name, n["course"], n["name"]))
        elif n["kind"] == "topic":
            subj = _node(n["parent"])["name"]
            store.x("UPDATE subtopics SET topic=? WHERE course=? AND subject=? AND topic=?", (name, n["course"], subj, n["name"]))
    store.x("UPDATE nodes SET name=?, sub=COALESCE(?, sub) WHERE id=?", (name, sub.strip()[:80] if sub is not None else None, nid))


def _modules_under(n: dict) -> int:
    if n["kind"] == "topic":
        subj = _node(n["parent"])["name"]
        return store.q("SELECT COUNT(*) c FROM subtopics WHERE course=? AND subject=? AND topic=?", (n["course"], subj, n["name"]))[0]["c"]
    if n["kind"] == "subject":
        return store.q("SELECT COUNT(*) c FROM subtopics WHERE course=? AND subject=?", (n["course"], n["name"]))[0]["c"]
    return sum(_modules_under(_node(r["id"])) for r in store.q("SELECT id FROM nodes WHERE parent=? AND kind='subject'", (n["id"],)))


def delete_node(nid: int) -> None:
    n = _node(nid)
    left = _modules_under(n)
    if left:
        raise ValueError(f"It still has {left} module(s) under it. Delete or move them first.")
    kids = [n["id"]]
    for _ in range(2):
        kids += [r["id"] for r in store.q(f"SELECT id FROM nodes WHERE parent IN ({','.join('?' * len(kids))})", kids)]
    store.x(f"DELETE FROM nodes WHERE id IN ({','.join('?' * len(set(kids)))})", list(set(kids)))
