"""Student chat history and projects. A student has an anonymous browser id (no login); chats are kept per id."""
from __future__ import annotations

import json
import re
import time
import uuid

from .memory import store

store.x("CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY, owner TEXT, name TEXT, notes TEXT DEFAULT '', created REAL, updated REAL)")
store.x("CREATE TABLE IF NOT EXISTS chats(id TEXT PRIMARY KEY, owner TEXT, project_id TEXT DEFAULT '', title TEXT DEFAULT '', messages TEXT DEFAULT '[]', body TEXT DEFAULT '', updated REAL, created REAL)")
store.x("CREATE INDEX IF NOT EXISTS chats_owner ON chats(owner, updated)")


def _plain(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _owner(o: str) -> str:
    o = re.sub(r"[^A-Za-z0-9_-]", "", o or "")[:64]
    if not o:
        raise ValueError("Missing student id.")
    return o


def save(owner: str, chat_id: str, messages: list[dict], project_id: str | None = None, title: str = "") -> dict:
    owner = _owner(owner)
    chat_id = re.sub(r"[^A-Za-z0-9_-]", "", chat_id)[:40] or uuid.uuid4().hex[:12]
    msgs = [{"cls": str(m.get("cls", ""))[:12], "html": str(m.get("html", ""))[:40000]} for m in messages if m.get("cls") in ("user", "brain", "note")][:400]
    body = " ".join(_plain(m["html"]) for m in msgs)[:60000]
    if not title:
        first = next((_plain(m["html"]) for m in msgs if m["cls"] == "user"), "")
        title = first[:70] or "New chat"
    old = store.q("SELECT owner, project_id, title FROM chats WHERE id=?", (chat_id,))
    if old and old[0]["owner"] != owner:
        raise PermissionError("Not your chat.")
    now = time.time()
    if old:
        keep = old[0]["title"] if old[0]["title"] and old[0]["title"] != "New chat" else title
        store.x("UPDATE chats SET messages=?, body=?, title=?, updated=?, project_id=COALESCE(?, project_id) WHERE id=?", (json.dumps(msgs), body, keep, now, project_id, chat_id))
    else:
        store.x("INSERT INTO chats(id,owner,project_id,title,messages,body,updated,created) VALUES(?,?,?,?,?,?,?,?)", (chat_id, owner, project_id or "", title, json.dumps(msgs), body, now, now))
    return {"id": chat_id}


def listing(owner: str, q: str = "", project: str | None = None) -> list[dict]:
    owner = _owner(owner)
    sql, args = "SELECT id, title, project_id, updated, body FROM chats WHERE owner=?", [owner]
    if project is not None:
        sql += " AND project_id=?"; args.append(project)
    q = q.strip()
    if q:
        for w in re.findall(r"\w+", q.lower())[:6]:
            sql += " AND (LOWER(body) LIKE ? OR LOWER(title) LIKE ?)"; args += [f"%{w}%", f"%{w}%"]
    out = []
    for r in store.q(sql + " ORDER BY updated DESC LIMIT 200", args):
        snippet = ""
        if q:
            w = re.findall(r"\w+", q.lower())[0] if re.findall(r"\w+", q.lower()) else ""
            i = r["body"].lower().find(w) if w else -1
            if i >= 0:
                snippet = ("…" if i > 40 else "") + r["body"][max(0, i - 40): i + 90] + "…"
        out.append({"id": r["id"], "title": r["title"], "project_id": r["project_id"], "updated": r["updated"], "snippet": snippet})
    return out


def get(owner: str, chat_id: str) -> dict | None:
    r = store.q("SELECT * FROM chats WHERE id=? AND owner=?", (chat_id, _owner(owner)))
    return {"id": r[0]["id"], "title": r[0]["title"], "project_id": r[0]["project_id"], "messages": json.loads(r[0]["messages"])} if r else None


def patch(owner: str, chat_id: str, title: str | None = None, project_id: str | None = None) -> bool:
    owner = _owner(owner)
    if title is not None:
        store.x("UPDATE chats SET title=? WHERE id=? AND owner=?", (title.strip()[:100] or "Chat", chat_id, owner))
    if project_id is not None:
        store.x("UPDATE chats SET project_id=? WHERE id=? AND owner=?", (project_id, chat_id, owner))
    return True


def remove(owner: str, chat_id: str) -> None:
    store.x("DELETE FROM chats WHERE id=? AND owner=?", (chat_id, _owner(owner)))


def projects(owner: str) -> list[dict]:
    owner = _owner(owner)
    return [{"id": r["id"], "name": r["name"], "notes": r["notes"], "chats": r["n"]} for r in store.q(
        "SELECT p.id, p.name, p.notes, (SELECT COUNT(*) FROM chats c WHERE c.project_id=p.id AND c.owner=p.owner) n FROM projects p WHERE p.owner=? ORDER BY p.updated DESC", (owner,))]


def add_project(owner: str, name: str, notes: str = "") -> dict:
    owner = _owner(owner)
    if not name.strip():
        raise ValueError("Give the project a name.")
    pid = uuid.uuid4().hex[:10]
    store.x("INSERT INTO projects(id,owner,name,notes,created,updated) VALUES(?,?,?,?,?,?)", (pid, owner, name.strip()[:80], notes.strip()[:2000], time.time(), time.time()))
    return {"id": pid}


def edit_project(owner: str, pid: str, name: str, notes: str) -> None:
    store.x("UPDATE projects SET name=?, notes=?, updated=? WHERE id=? AND owner=?", (name.strip()[:80] or "Project", notes.strip()[:2000], time.time(), pid, _owner(owner)))


def remove_project(owner: str, pid: str) -> None:
    owner = _owner(owner)
    store.x("UPDATE chats SET project_id='' WHERE project_id=? AND owner=?", (pid, owner))
    store.x("DELETE FROM projects WHERE id=? AND owner=?", (pid, owner))
