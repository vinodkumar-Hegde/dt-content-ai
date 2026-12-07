"""Timed tests a student builds from the exam question bank: Grand Test, Part Test, Subject test, Topic test, Quick revision.

Answers stay on the server until the test is submitted. Marking is configurable (+4/-1 as in NEET PG by default).
"""
from __future__ import annotations

import json
import math
import random
import re
import time
import uuid

from . import bank
from .memory import store

store.x("""CREATE TABLE IF NOT EXISTS tests(id TEXT PRIMARY KEY, owner TEXT, kind TEXT, title TEXT, spec TEXT, qids TEXT, minutes INTEGER, mode TEXT,
    marks TEXT, created REAL, submitted REAL DEFAULT 0, result TEXT DEFAULT '')""")

KINDS = {
    "gt": {"name": "Grand Test", "short": "GT", "blurb": "Full length, every subject, as in the exam.", "count": 200, "minutes": 210},
    "pt": {"name": "Part Test", "short": "PT", "blurb": "Several subjects of your choice.", "count": 50, "minutes": 55},
    "subject": {"name": "Subject Test", "short": "ST", "blurb": "One subject.", "count": 30, "minutes": 32},
    "topic": {"name": "Topic Test", "short": "TT", "blurb": "One topic, found by name.", "count": 20, "minutes": 21},
    "qrp": {"name": "Quick Revision", "short": "QRP", "blurb": "A short mixed set for a quick check.", "count": 15, "minutes": 16},
}
MARKING = {"neet": (4, -1), "plain": (1, 0), "quarter": (1, -0.25)}


def _owner(o: str) -> str:
    o = re.sub(r"[^A-Za-z0-9_-]", "", o or "")[:64]
    if not o:
        raise ValueError("Missing student id.")
    return o


def _good(r: dict) -> bool:
    opts = r["options"]
    if len(opts) < 3 or not r["answer"] or len(r["stem"]) < 25:
        return False
    return sum(len(o[1]) for o in opts) / len(opts) >= 4          # drops "a / b / ab / ae" items that depend on a missing matching list


def _pick(subject: str, n: int, topic: str = "") -> list[dict]:
    rows: list[dict] = []
    if topic.strip():
        for r in bank.search(topic, n * 6, subject=subject, need_explanation=False):
            rows.append(r)
    else:
        sql = "SELECT * FROM questions WHERE kind='mcq' AND answer<>'' " + ("AND subject=? " if subject else "")
        sql += "ORDER BY (source LIKE 'NEET PG exam%') DESC, (length(explanation)>60) DESC, RANDOM() LIMIT ?"
        args = ((subject, n * 8) if subject else (n * 8,))
        rows = [bank.row(r) for r in store.q(sql, args)]
    good = [r for r in rows if _good(r) and r["kind"] == "mcq"]
    return good[:n]


def build(owner: str, kind: str, subjects: list[str], topic: str, count: int, minutes: int, marking: str, mode: str) -> dict:
    owner = _owner(owner)
    if kind not in KINDS:
        raise ValueError("Unknown test type.")
    k = KINDS[kind]
    count = max(5, min(int(count or k["count"]), 200))
    minutes = max(5, min(int(minutes or math.ceil(count * 1.05)), 240))
    allsub = [s for s in bank_subjects()]
    subs = [s for s in subjects if s in allsub] or ([] if kind in ("gt", "qrp", "topic") else [])
    if kind == "subject" and not subs:
        raise ValueError("Choose a subject.")
    if kind == "pt" and not subs:
        raise ValueError("Choose at least one subject.")
    if kind == "topic" and not topic.strip():
        raise ValueError("Type the topic.")
    pool = subs or allsub
    qs: list[dict] = []
    if kind == "topic":
        qs = _pick(subs[0] if subs else "", count, topic)
    else:
        per, extra = divmod(count, len(pool))
        order = random.sample(pool, len(pool))
        for i, s in enumerate(order):
            qs += _pick(s, per + (1 if i < extra else 0))
        if len(qs) < count:                                   # a subject ran short: fill from the rest
            have = {q["id"] for q in qs}
            for s in order:
                for q in _pick(s, count):
                    if q["id"] not in have and len(qs) < count:
                        qs.append(q); have.add(q["id"])
    if len(qs) < 5:
        raise ValueError("Not enough questions match that choice. Try another subject or topic.")
    random.shuffle(qs)
    tid = uuid.uuid4().hex[:12]
    title = f"{k['name']}" + (f" · {', '.join(subs[:2])}{'…' if len(subs) > 2 else ''}" if subs else "") + (f" · {topic.strip()}" if topic.strip() else "")
    store.x("INSERT INTO tests(id,owner,kind,title,spec,qids,minutes,mode,marks,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (tid, owner, kind, title, json.dumps({"subjects": subs, "topic": topic}), json.dumps([q["id"] for q in qs]), minutes if mode == "exam" else 0, mode, json.dumps(MARKING.get(marking, MARKING["neet"])), time.time()))
    return public(tid, owner)


def public(tid: str, owner: str) -> dict:
    r = store.q("SELECT * FROM tests WHERE id=? AND owner=?", (tid, _owner(owner)))
    if not r:
        raise LookupError("Test not found.")
    t = r[0]
    ids = json.loads(t["qids"])
    by = {q["id"]: bank.row(q) for q in store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids)}
    return {"id": t["id"], "title": t["title"], "kind": t["kind"], "mode": t["mode"], "minutes": t["minutes"], "marks": json.loads(t["marks"]), "submitted": bool(t["submitted"]),
            "questions": [{"n": i + 1, "id": q, "subject": by[q]["subject"], "stem": by[q]["stem"], "options": by[q]["options"]} for i, q in enumerate(ids) if q in by]}


def check(tid: str, owner: str, qid: int, pick: str) -> dict:
    """Practice mode: the answer and explanation for one question, once the student has chosen."""
    t = store.q("SELECT mode, qids FROM tests WHERE id=? AND owner=?", (tid, _owner(owner)))
    if not t or t[0]["mode"] != "practice" or qid not in json.loads(t[0]["qids"]):
        raise PermissionError("Answers are shown during the test only in practice mode.")
    q = bank.row(store.q("SELECT * FROM questions WHERE id=?", (qid,))[0])
    return {"correct": q["answer"], "right": pick == q["answer"], "explanation": q["explanation"]}


def submit(tid: str, owner: str, answers: dict, seconds: int) -> dict:
    owner = _owner(owner)
    r = store.q("SELECT * FROM tests WHERE id=? AND owner=?", (tid, owner))
    if not r:
        raise LookupError("Test not found.")
    t = r[0]
    plus, minus = json.loads(t["marks"])
    ids = json.loads(t["qids"])
    by = {q["id"]: bank.row(q) for q in store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids)}
    correct = wrong = skipped = 0
    subj: dict[str, dict] = {}
    review = []
    for i, qid in enumerate(ids):
        q = by.get(qid)
        if not q:
            continue
        pick = str(answers.get(str(qid), "")).strip()
        s = subj.setdefault(q["subject"] or "General", {"correct": 0, "wrong": 0, "skipped": 0})
        if not pick:
            skipped += 1; s["skipped"] += 1; state = "skipped"
        elif pick == q["answer"]:
            correct += 1; s["correct"] += 1; state = "correct"
        else:
            wrong += 1; s["wrong"] += 1; state = "wrong"
        review.append({"n": i + 1, "id": qid, "subject": q["subject"], "stem": q["stem"], "options": q["options"], "yours": pick, "answer": q["answer"], "state": state, "explanation": q["explanation"]})
    total = len(ids) * plus
    score = correct * plus + wrong * minus
    res = {"score": score, "total": total, "correct": correct, "wrong": wrong, "skipped": skipped, "seconds": int(seconds), "accuracy": round(100 * correct / max(1, correct + wrong)),
           "percent": round(100 * score / max(1, total)), "subjects": subj, "review": review, "title": t["title"], "kind": t["kind"]}
    store.x("UPDATE tests SET submitted=?, result=? WHERE id=?", (time.time(), json.dumps(res), tid))
    return res


def history(owner: str) -> list[dict]:
    out = []
    for r in store.q("SELECT id, title, kind, created, submitted, result, qids, minutes, mode FROM tests WHERE owner=? ORDER BY created DESC LIMIT 60", (_owner(owner),)):
        d = {"id": r["id"], "title": r["title"], "kind": r["kind"], "created": r["created"], "submitted": bool(r["submitted"]), "count": len(json.loads(r["qids"])), "minutes": r["minutes"], "mode": r["mode"]}
        if r["result"]:
            x = json.loads(r["result"]); d.update(score=x["score"], total=x["total"], percent=x["percent"])
        out.append(d)
    return out


def result(tid: str, owner: str) -> dict | None:
    r = store.q("SELECT result FROM tests WHERE id=? AND owner=?", (tid, _owner(owner)))
    return json.loads(r[0]["result"]) if r and r[0]["result"] else None


def bank_subjects() -> list[str]:
    return [r["subject"] for r in store.q("SELECT subject, COUNT(*) c FROM questions WHERE kind='mcq' AND subject<>'' GROUP BY subject HAVING c>150 ORDER BY c DESC")]
