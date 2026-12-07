"""Picture questions made from the labelled figures in the verified books.

A figure is shown with one of its printed labels covered; the student says what is labelled there. The figure, the label and the
other choices all come from the book itself (the labels were read off the page, and may have been corrected by a person in
Admin → Labelled pictures). No language model is involved, so nothing here can be invented.

Only labels made of real words are used (words that occur in the books' own text), so a misread label is never asked or offered.
"""
from __future__ import annotations

import json
import random
import re
import time
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import adaptive, kb, migrate
from .memory import store
from .tests import _owner

migrate.run()
store.x("""CREATE TABLE IF NOT EXISTS iq_item(token TEXT PRIMARY KEY, owner TEXT, chunk_id INTEGER, subject TEXT, skill TEXT DEFAULT '', answer TEXT, options TEXT, box TEXT,
    created REAL, pick TEXT DEFAULT '', ok INTEGER DEFAULT -1, answered REAL DEFAULT 0)""")
store.x("CREATE INDEX IF NOT EXISTS iq_owner ON iq_item(owner, created)")
_vocab: set[str] | None = None
_figs: dict[str, tuple[float, list[dict]]] = {}
_WORD = re.compile(r"[A-Za-z][A-Za-z\-']+")
_PLAIN = {"figure", "fig", "view", "anterior", "posterior", "lateral", "medial", "right", "left", "upper", "lower", "superior", "inferior", "section", "level", "part", "line", "site", "area", "normal", "common", "target", "linea", "major", "minor", "deep", "external", "internal", "long", "short", "body", "head"}


def _words() -> set[str]:
    """Words that occur at least three times in the exam question bank. The bank is typed text, so a word misread off a scanned page
    (which the scanned books would vouch for themselves) is not in it."""
    global _vocab
    if _vocab is None:
        from collections import Counter
        c: Counter = Counter()
        for r in store.q("SELECT stem || ' ' || explanation || ' ' || options AS t FROM questions WHERE quality=''"):
            c.update(re.findall(r"[a-z]{4,}", r["t"].lower()))
        _vocab = {w for w, n in c.items() if n >= 3}
    return _vocab


def _clean(label: str) -> str:
    """The label as it can be shown, or '' if it does not read as a real, complete label."""
    t = re.sub(r"\s*\|\s*", " ", label or "").strip()
    if not t or not t[0].isupper() or t.isupper() or re.search(r"[^A-Za-z \-'().,]", t):
        return ""                                     # a fragment (starts mid-word), a heading in capitals, or stray marks
    t = t.strip(" .,:;-")
    words = _WORD.findall(t)
    if not (4 <= len(t) <= 44) or not words or len(" ".join(words)) < len(t) - 3 or len(t.split()[-1]) < 3:
        return ""
    vocab = _words()
    longer = [w for w in words if len(w) >= 4]
    if not longer or any(w.lower() not in vocab for w in longer) or any(len(w) < 3 and w.lower() not in ("of", "in", "to") for w in words):
        return ""                                     # every longer word must be one the question bank uses
    if all(w.lower() in _PLAIN for w in words) or t.count("(") != t.count(")"):
        return ""
    if len(words) == 1 and (len(t) < 5 or t.lower() in _PLAIN or re.search(r"(al|ic|ous|ive|ary|ior|ed|ing)$", t.lower())):
        return ""                                     # a lone describing word is usually half of a two-line label ("Internal", "Common")
    return t


def _figures(subject: str) -> list[dict]:
    """Figures of verified books in a subject that have at least four usable labels."""
    hit = _figs.get(subject)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    out = []
    for r in store.q("SELECT c.id, c.doc_id, c.loc, c.img, c.ann, d.name doc, COALESCE(k.skill,'') skill FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id LEFT JOIN kb_topic k ON k.chunk_id=c.id "
                     "WHERE c.img<>'' AND c.ann<>'' AND d.verified=1 AND d.status='ready' AND c.subject=?", (subject,)):
        try:
            ann = json.loads(r["ann"])
        except ValueError:
            continue
        labs, seen = [], set()
        for l in ann.get("labels") or []:
            t = _clean(l.get("t", ""))
            if t and t.lower() not in seen and all(k in l for k in ("x", "y", "w", "h")) and 0 < l["w"] < 0.7 and 0 < l["h"] < 0.3:
                seen.add(t.lower()); labs.append({"t": t, "x": l["x"], "y": l["y"], "w": l["w"], "h": l["h"]})
        if len(labs) >= 4 and re.match(r"\s*fig", ann.get("caption") or "", re.I):      # a real captioned figure, not a table or an index page
            out.append({"id": r["id"], "image": f"/kbimg/{r['doc_id']}/{r['img']}", "caption": ann.get("caption") or "", "doc": r["doc"], "loc": r["loc"], "labels": labs, "skill": r["skill"], "edited": bool(ann.get("edited"))})
    _figs[subject] = (time.time(), out)
    return out


def subjects() -> list[dict]:
    names = [s["subject"] for s in adaptive.tree()["subjects"]]
    have = {r["subject"] for r in store.q("SELECT DISTINCT c.subject FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.img<>'' AND d.verified=1")}
    return [{"subject": s, "figures": len(_figures(s))} for s in names if s in have and _figures(s)]


def make(owner: str, subject: str = "", skill: str = "") -> dict:
    owner = _owner(owner)
    if skill:
        subject = adaptive._skill(skill)["subject"]
    if not subject:
        subs = subjects()
        if not subs:
            raise LookupError("No verified book has labelled figures yet.")
        subject = subs[0]["subject"]
    figs = _figures(subject)
    pool = [f for f in figs if f["skill"] == skill] if skill else figs
    if skill and len(pool) < 3:
        pool = figs                                   # too few figures filed under that topic: use the subject's
    if not pool:
        raise LookupError("The verified books for this subject have no figure with enough readable labels.")
    recent = {r[0] for r in store.q("SELECT chunk_id FROM iq_item WHERE owner=? ORDER BY created DESC LIMIT 40", (owner,))}
    fresh = [f for f in pool if f["id"] not in recent] or pool
    fig = random.choice(fresh)
    target = random.choice(fig["labels"])
    others = [l["t"] for l in fig["labels"] if l["t"] != target["t"]]
    random.shuffle(others)
    opts = [target["t"]] + others[:3]
    random.shuffle(opts)
    letters = "ABCD"
    token = uuid.uuid4().hex[:18]
    answer = letters[opts.index(target["t"])]
    box = {k: target[k] for k in ("x", "y", "w", "h")}
    store.x("INSERT INTO iq_item(token,owner,chunk_id,subject,skill,answer,options,box,created) VALUES(?,?,?,?,?,?,?,?,?)",
            (token, owner, fig["id"], subject, fig["skill"], answer, json.dumps(opts), json.dumps(box), time.time()))
    return {"token": token, "image": fig["image"], "box": box, "options": [[letters[i], o] for i, o in enumerate(opts)], "caption_hidden": True, "subject": subject,
            "source": f"{fig['doc'].replace('_', ' ')[:60]}, {fig['loc']}", "stats": stats(owner)}


def answer(owner: str, token: str, pick: str) -> dict:
    owner = _owner(owner)
    r = store.q("SELECT * FROM iq_item WHERE token=? AND owner=?", (token, owner))
    if not r:
        raise LookupError("That picture question was not found.")
    r = dict(r[0])
    pick = (pick or "").strip().upper()[:1]
    if r["ok"] < 0:                                   # the first answer stands; asking again returns the same result
        ok = int(pick == r["answer"])
        store.x("UPDATE iq_item SET pick=?, ok=?, answered=? WHERE token=?", (pick, ok, time.time(), token))
        r.update(pick=pick, ok=ok)
    fig = next((f for f in _figures(r["subject"]) if f["id"] == r["chunk_id"]), None)
    opts = json.loads(r["options"])
    return {"ok": bool(r["ok"]), "answer": r["answer"], "pick": r["pick"], "label": opts["ABCD".index(r["answer"])], "caption": fig["caption"] if fig else "",
            "labels": fig["labels"] if fig else [], "stats": stats(owner)}


def stats(owner: str) -> dict:
    s = store.q("SELECT COUNT(*) n, COALESCE(SUM(ok),0) r FROM iq_item WHERE owner=? AND ok>=0", (owner,))[0]
    return {"answered": s["n"], "right": s["r"]}


router = APIRouter()


class MakeIn(BaseModel):
    owner: str
    subject: str = ""
    skill: str = ""


class AnsIn(BaseModel):
    owner: str
    token: str
    pick: str


def _g(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/picture/subjects")
def r_subjects():
    return subjects()


@router.post("/api/picture/next")
def r_next(body: MakeIn):
    return _g(make, body.owner, body.subject, body.skill)


@router.post("/api/picture/answer")
def r_answer(body: AnsIn):
    return _g(answer, body.owner, body.token, body.pick)
