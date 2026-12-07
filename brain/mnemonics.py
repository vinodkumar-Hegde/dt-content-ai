"""Mnemonics, subject by subject.

- A seed set of standard textbook mnemonics (content/mnemonics.json) is loaded once and shown to students.
- generate(): the admin names a subject and topic; the model builds mnemonics ONLY from that topic's own text (the module's
  blocks, the admin's uploaded sources, or the matching open-licensed Wikipedia article). A mnemonic is kept only if the
  program can check it: every item must appear in the source text, and the letters of the phrase must match the items.
  Generated mnemonics are saved as drafts; nothing reaches students until a named reviewer publishes it.
"""
from __future__ import annotations

import json
import re
import time

from . import llm, medboard, modules, sources, validated, webdraft
from .config import CFG, ROOT
from .memory import store

store.x("""CREATE TABLE IF NOT EXISTS mnemonics(id INTEGER PRIMARY KEY, subject TEXT, topic TEXT, title TEXT, phrase TEXT, items TEXT, note TEXT DEFAULT '',
  origin TEXT DEFAULT 'standard', basis TEXT DEFAULT '', status TEXT DEFAULT 'draft', reviewed_by TEXT DEFAULT '', created REAL)""")


def _seed() -> None:
    if store.q("SELECT 1 FROM mnemonics LIMIT 1"):
        return
    try:
        rows = json.loads((ROOT / "content" / "mnemonics.json").read_text())["mnemonics"]
    except (OSError, ValueError, KeyError):
        return
    for r in rows:
        store.x("INSERT INTO mnemonics(subject, topic, title, phrase, items, note, origin, status, reviewed_by, created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (r["subject"], r.get("topic", ""), r["title"], r["phrase"], json.dumps(r["items"]), r.get("note", ""), "standard", "published", "", time.time()))


_seed()


def _row(r) -> dict:
    d = dict(r)
    d["items"] = json.loads(d["items"] or "[]")
    return d


def listing(subject: str = "", q: str = "", published_only: bool = True) -> list[dict]:
    sql, args = "SELECT * FROM mnemonics WHERE 1=1", []
    if published_only:
        sql += " AND status='published'"
    if subject:
        sql += " AND subject=?"; args.append(subject)
    rows = [_row(r) for r in store.q(sql + " ORDER BY subject, topic, title", args)]
    want = {t for t in re.findall(r"[a-z0-9]{3,}", q.lower())}
    if want:
        rows = [r for r in rows if want & set(re.findall(r"[a-z0-9]{3,}", f"{r['title']} {r['topic']} {r['phrase']} {' '.join(i[1] for i in r['items'])}".lower()))]
    return rows


def subjects(published_only: bool = True) -> list[dict]:
    return [{"subject": r["subject"], "n": r["n"]} for r in store.q(
        "SELECT subject, COUNT(*) n FROM mnemonics" + (" WHERE status='published'" if published_only else "") + " GROUP BY subject ORDER BY subject")]


def save(data: dict, mid: int = 0, reviewer: str = "") -> dict:
    items = [[str(i[0]).strip()[:40], str(i[1]).strip()[:200]] for i in (data.get("items") or []) if len(i) == 2 and str(i[0]).strip() and str(i[1]).strip()]
    vals = {k: str(data.get(k) or "").strip() for k in ("subject", "topic", "title", "phrase", "note")}
    if not (vals["subject"] and vals["title"] and vals["phrase"] and items):
        raise ValueError("A mnemonic needs a subject, a title, the phrase and at least one item.")
    status = data.get("status") or "draft"
    if status == "published" and not reviewer.strip():
        raise ValueError("Enter the reviewer's name: publishing records who verified it.")
    if mid:
        old = store.q("SELECT * FROM mnemonics WHERE id=?", (mid,))
        if not old:
            raise KeyError(mid)
        edited = old[0]["status"] == "published" and status == "published" and (old[0]["phrase"] != vals["phrase"] or json.loads(old[0]["items"]) != items)
        store.x("UPDATE mnemonics SET subject=?, topic=?, title=?, phrase=?, items=?, note=?, status=?, reviewed_by=? WHERE id=?",
                (vals["subject"], vals["topic"], vals["title"], vals["phrase"], json.dumps(items), vals["note"], status,
                 (reviewer.strip() if status == "published" and (reviewer.strip() or edited) else old[0]["reviewed_by"] if status == "published" else ""), mid))
    else:
        mid = store.x("INSERT INTO mnemonics(subject, topic, title, phrase, items, note, origin, status, reviewed_by, created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (vals["subject"], vals["topic"], vals["title"], vals["phrase"], json.dumps(items), vals["note"], "admin", status,
                       reviewer.strip() if status == "published" else "", time.time())).lastrowid
    return _row(store.q("SELECT * FROM mnemonics WHERE id=?", (mid,))[0])


def remove(mid: int) -> None:
    store.x("DELETE FROM mnemonics WHERE id=?", (mid,))


# ---- generation, grounded in the topic's own text
SCHEMA = {"type": "object", "properties": {"mnemonics": {"type": "array", "items": {"type": "object", "properties": {
    "title": {"type": "string"}, "phrase": {"type": "string"},
    "items": {"type": "array", "items": {"type": "object", "properties": {"key": {"type": "string"}, "meaning": {"type": "string"}}, "required": ["key", "meaning"]}},
    "tip": {"type": "string"}}, "required": ["title", "phrase", "items", "tip"]}}}, "required": ["mnemonics"]}

PROMPT = """You are a senior medical teacher making memory aids for MBBS / NEET PG students on "{topic}" ({subject}).
Use ONLY the SOURCE below. Find up to {n} lists in it that students must remember (causes, features, steps, drugs, stages, criteria).
For each list of 3 to 8 items, build one mnemonic:
- "meaning" is one item, copied in the source's own words (a short phrase that appears in the SOURCE).
- "key" is one word or letter of the mnemonic for that item.
- "phrase" is the mnemonic itself: either an acronym whose letters are the first letters of the items in order (e.g. SITS), or a short sentence whose words start with the items' first letters in order.
- The first letter of each key must be the first letter of its meaning.
- "title" says what is being remembered. "tip" is one line on how to use it.
Do not invent items. If the SOURCE has no list worth a mnemonic, return an empty list.
{avoid}
SOURCE:
{source}"""


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))


def _check(m: dict, source: str) -> str:
    """'' when the mnemonic is sound, else the reason it is rejected."""
    items = [(str(i.get("key", "")).strip(), str(i.get("meaning", "")).strip()) for i in m.get("items", [])]
    if not 3 <= len(items) <= 10:
        return "needs 3 to 10 items"
    src = _norm(source)
    for key, meaning in items:
        if not key or not meaning:
            return "empty item"
        if key[0].lower() != meaning[0].lower():
            return f"'{key}' does not start like '{meaning}'"
        if _norm(meaning) not in src:
            return f"'{meaning}' is not in the source text"
    letters = "".join(k[0].lower() for k, _ in items)
    phrase = str(m.get("phrase", ""))
    initials = "".join(w[0].lower() for w in re.findall(r"[A-Za-z0-9']+", phrase))
    squashed = re.sub(r"[^a-z0-9]", "", phrase.lower())
    if letters not in (initials, squashed):
        return "the phrase does not spell the items"
    return ""


async def source_text(subject: str, topic: str, module_id: int = 0) -> tuple[str, list[dict]]:
    """The text to build from: the module's own blocks, else the admin's uploaded sources, else the exact open-licensed article."""
    mod = modules.get(module_id) if module_id else None
    if not mod:
        mod = next((modules.get(m["id"]) for m in modules.listing(subject, "", published_only=False) if _norm(m["name"]) == _norm(topic) and m.get("n")), None) \
            or next((modules.get(m["id"]) for m in modules.listing(subject, "", published_only=False) if _norm(topic) in _norm(m["name"])), None)
    if mod and mod.get("blocks"):
        txt = "\n\n".join(f"{b.get('title', '')}\n{b.get('body', '')}" for b in mod["blocks"] if b.get("kind") == "text")
        if len(txt) > 300:
            return txt[:11000], [{"title": f"Module: {mod['name']}", "url": "", "licence": "this course's own content"}]
    hits = [h for h in await sources.search(subject, topic, 8) if h["score"] >= sources.MIN_SIM]
    if len(hits) >= 2:
        return "\n\n".join(h["text"] for h in hits)[:11000], [{"title": s, "url": "", "licence": "uploaded by admin"} for s in sorted({h["source"] for h in hits})]
    pages = await webdraft.wiki(f"{topic} {subject}", exact=topic)
    if pages:
        return pages[0]["text"][:11000], [{k: pages[0][k] for k in ("title", "url", "licence")}]
    raise ValueError("Nothing was found for this topic in the course content, your uploaded sources, or Wikipedia. Write the module or upload a source first.")


async def generate(subject: str, topic: str, n: int = 2, module_id: int = 0) -> dict:
    subject, topic = subject.strip(), topic.strip()
    if not subject or not topic:
        raise ValueError("Choose a subject and a topic.")
    source, basis = await source_text(subject, topic, module_id)
    model = await medboard.refresh()
    made, rejected, have = [], [], {_norm(r["phrase"]) for r in store.q("SELECT phrase FROM mnemonics WHERE subject=?", (subject,))}
    for _ in range(3):                                           # a few tries: the program rejects what it cannot verify
        avoid = ("Do not repeat these mnemonics: " + "; ".join(m["phrase"] for m in made)) if made else ""
        async with validated._pipeline:
            out = await llm.chat_json(PROMPT.format(topic=topic, subject=subject, n=n, source=source, avoid=avoid), SCHEMA, model=model, temperature=0.2, max_tokens=1800)
        for m in out.get("mnemonics", []):
            why = _check(m, source)
            if why:
                rejected.append(f"{m.get('phrase', '?')}: {why}")
            elif _norm(m["phrase"]) not in have:
                have.add(_norm(m["phrase"]))
                made.append(m)
        if len(made) >= n:
            break
    saved = []
    for m in made[:n]:
        mid = store.x("INSERT INTO mnemonics(subject, topic, title, phrase, items, note, origin, basis, status, created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                      (subject, topic, m["title"].strip()[:160], m["phrase"].strip()[:160], json.dumps([[i["key"].strip(), i["meaning"].strip()] for i in m["items"]]),
                       (m.get("tip") or "").strip()[:240], "generated", json.dumps(basis), "draft", time.time())).lastrowid
        saved.append(_row(store.q("SELECT * FROM mnemonics WHERE id=?", (mid,))[0]))
    return {"saved": saved, "rejected": rejected, "basis": basis}
