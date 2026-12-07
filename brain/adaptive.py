"""The learning engine: it works out what each student knows, topic by topic, and decides what they should do next.

Every topic of the syllabus is a skill. Each answer a student gives moves an estimate of how well they know that skill
(and, more gently, the whole subject), and moves an estimate of how hard that question is. From those estimates the
engine builds each day's list: revision that has come due, weak topics to repair, and the next new topic, in syllabus
order and only once the topics an admin marked as "needed first" are known. Nothing here is written by a language
model: questions and keys come from the exam bank, the sums are ordinary arithmetic, and every rule is an admin setting.
"""
from __future__ import annotations

import asyncio
import json
import math
import random
import re
import time
import uuid

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import bank, llm
from .memory import store
from .tests import _good, _owner

store.x("CREATE TABLE IF NOT EXISTS ad_label(subject TEXT, label TEXT, skill TEXT DEFAULT '', sim REAL DEFAULT 0, manual INTEGER DEFAULT 0, n INTEGER DEFAULT 0, PRIMARY KEY(subject,label))")
store.x("CREATE TABLE IF NOT EXISTS ad_qtopic(qid INTEGER PRIMARY KEY, subject TEXT, skill TEXT DEFAULT '', lead REAL DEFAULT 0)")
store.x("CREATE INDEX IF NOT EXISTS ad_qtopic_s ON ad_qtopic(skill)")
if "guess" not in {r["name"] for r in store.q("PRAGMA table_info(ad_label)")}:
    store.x("ALTER TABLE ad_label ADD COLUMN guess TEXT DEFAULT ''")          # the nearest topic, kept even when the match was too doubtful to file
store.x("CREATE TABLE IF NOT EXISTS ad_state(owner TEXT, skill TEXT, theta REAL DEFAULT 0, n INTEGER DEFAULT 0, right INTEGER DEFAULT 0, stage INTEGER DEFAULT 0, last REAL DEFAULT 0, due REAL DEFAULT 0, PRIMARY KEY(owner,skill))")
store.x("CREATE TABLE IF NOT EXISTS ad_subject(owner TEXT, subject TEXT, theta REAL DEFAULT 0, n INTEGER DEFAULT 0, checked REAL DEFAULT 0, PRIMARY KEY(owner,subject))")
store.x("CREATE TABLE IF NOT EXISTS ad_qstat(qid INTEGER PRIMARY KEY, n INTEGER DEFAULT 0, right INTEGER DEFAULT 0, flagged INTEGER DEFAULT 0)")
store.x("CREATE TABLE IF NOT EXISTS ad_log(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, skill TEXT, subject TEXT, qid INTEGER, pick TEXT, ok INTEGER, secs REAL, kind TEXT, xp INTEGER DEFAULT 0, ts REAL)")
store.x("CREATE INDEX IF NOT EXISTS ad_log_o ON ad_log(owner, ts)")
store.x("CREATE TABLE IF NOT EXISTS ad_prereq(skill TEXT, needs TEXT, PRIMARY KEY(skill,needs))")
store.x("CREATE TABLE IF NOT EXISTS ad_student(owner TEXT PRIMARY KEY, name TEXT DEFAULT '', course TEXT DEFAULT 'neetpg', focus TEXT DEFAULT '[]', exam_date TEXT DEFAULT '', created REAL)")
store.x("CREATE TABLE IF NOT EXISTS ad_session(sid TEXT PRIMARY KEY, owner TEXT, kind TEXT, subject TEXT, skill TEXT, total INTEGER, asked TEXT DEFAULT '[]', cur INTEGER DEFAULT 0, cur_skill TEXT DEFAULT '', created REAL, done REAL DEFAULT 0, summary TEXT DEFAULT '')")

GUESS = 0.25                                  # a four-option question answered blind
DAY = 86400.0
RULES = {                                      # every number an admin may change, with its plain-words meaning
    "mastery": {"label": "How sure the engine must be before a topic counts as known", "help": "Chance (in %) that the student really knows the topic. Higher means more questions before a topic is passed.", "default": 73, "min": 60, "max": 90},
    "min_answers": {"label": "Fewest answers before a topic can be passed", "help": "Stops a topic being passed on two lucky answers.", "default": 5, "min": 3, "max": 12},
    "learn_q": {"label": "Questions in a new-topic task", "help": "", "default": 6, "min": 3, "max": 15},
    "review_q": {"label": "Questions in a revision task", "help": "", "default": 3, "min": 2, "max": 8},
    "check_q": {"label": "Questions in a subject level check", "help": "Spread over the subject's topics.", "default": 10, "min": 6, "max": 30},
    "daily_xp": {"label": "Daily goal (points)", "help": "A right answer is worth 10 points, a wrong one 2, a finished task 20.", "default": 150, "min": 40, "max": 600},
    "target": {"label": "How hard the next question should be", "help": "The chance (in %) the engine aims for that the student gets it right. 70 keeps work challenging but not discouraging.", "default": 70, "min": 50, "max": 90},
    "first_gap": {"label": "Days until the first revision", "help": "Each revision passed roughly doubles the gap.", "default": 1, "min": 1, "max": 7},
}
GAPS = [1, 3, 7, 16, 35, 75, 150]              # days between revisions, by stage; stage 1 uses the admin's "first_gap"
_ABBR = {"c.v.s": "cardiovascular system", "cvs": "cardiovascular system", "c.n.s": "central nervous system", "cns": "central nervous system",
         "a.n.s": "autonomic nervous system", "ans": "autonomic nervous system", "g.i.t": "gastrointestinal tract", "git": "gastrointestinal tract",
         "r.s": "respiratory system", "g.u.t": "genitourinary tract", "cvs.": "cardiovascular system"}
_VAGUE = re.compile(r"all india|misc|other topics|none|previous year|aiims|neet|fmge|jipmer|pgi|upsc|null|mixed|qbank|special topics|\b(19|20)\d\d\b", re.I)

_tree_cache: tuple[float, dict] | None = None
_pool_cache: dict[str, list[int]] = {}
_sort = {"running": False, "subject": "", "done": 0, "total": 0, "error": "", "finished": 0.0}
_build = {"running": False, "done": 0, "total": 0, "error": "", "finished": 0.0}


# ---------------------------------------------------------------- rules
def rules() -> dict:
    saved = store.kv_get("adaptive_rules", {}) or {}
    return {k: saved.get(k, v["default"]) for k, v in RULES.items()}


def set_rules(vals: dict) -> dict:
    cur = rules()
    for k, v in (vals or {}).items():
        if k in RULES:
            cur[k] = int(min(RULES[k]["max"], max(RULES[k]["min"], int(v))))
    store.kv_set("adaptive_rules", cur)
    return cur


def _bar() -> float:
    """The mastery bar as a point on the ability scale."""
    p = rules()["mastery"] / 100
    return math.log(p / (1 - p))


# ---------------------------------------------------------------- the map of skills (from the syllabus)
def _key(subject: str, topic: str) -> str:
    return f"{subject.strip()}|{topic.strip()}".lower()


def tree(fresh: bool = False) -> dict:
    """Subjects and their topics in teaching order, read from the syllabus an admin edits."""
    global _tree_cache
    if _tree_cache and not fresh and time.time() - _tree_cache[0] < 30:
        return _tree_cache[1]
    course = "neetpg" if store.q("SELECT 1 FROM nodes WHERE course='neetpg' AND kind='topic' LIMIT 1") else "mbbs"
    subs = store.q("SELECT id,name,pos FROM nodes WHERE course=? AND kind='subject' ORDER BY pos,id", (course,))
    out, skills = [], {}
    for s in subs:
        tops = []
        for t in store.q("SELECT name,sub FROM nodes WHERE course=? AND kind='topic' AND parent=? ORDER BY pos,id", (course, s["id"])):
            k = _key(s["name"], t["name"])
            if k in skills:
                continue
            skills[k] = {"key": k, "subject": s["name"], "topic": t["name"], "sub": t["sub"] or "", "order": len(skills)}
            tops.append(skills[k])
        if tops:
            out.append({"subject": s["name"], "topics": tops})
    _tree_cache = (time.time(), {"subjects": out, "skills": skills})
    return _tree_cache[1]


def _skill(key: str) -> dict:
    s = tree()["skills"].get(key)
    if not s:
        raise ValueError("That topic is no longer in the syllabus.")
    return s


# ---------------------------------------------------------------- sorting the bank's questions into topics
def _expand(label: str) -> str:
    low = label.strip().lower().rstrip(".")
    return _ABBR.get(low, label.strip())


async def build_labels(redo: bool = False) -> None:
    """Match each of the bank's own topic labels to the nearest syllabus topic of the same subject, by meaning.
    Labels an admin has set by hand are never touched."""
    if _build["running"]:
        return
    _build.update(running=True, done=0, total=0, error="")
    try:
        subs = tree(True)["subjects"]
        _build["total"] = len(subs)
        for s in subs:
            subject = s["subject"]
            rows = store.q("SELECT topic, COUNT(*) c FROM questions WHERE kind='mcq' AND quality='' AND subject=? AND answer<>'' GROUP BY topic", (subject,))
            have = {r["label"]: r for r in store.q("SELECT * FROM ad_label WHERE subject=?", (subject,))}
            todo = [r for r in rows if r["topic"].strip() and (redo or r["topic"] not in have) and not (have.get(r["topic"]) and have[r["topic"]]["manual"])]
            for r in rows:                      # keep the counts fresh for labels we are not re-matching
                if r["topic"] in have:
                    store.x("UPDATE ad_label SET n=? WHERE subject=? AND label=?", (r["c"], subject, r["topic"]))
            if todo:
                tv = await llm.embed([t["topic"] for t in s["topics"]])
                lv = await llm.embed([_expand(r["topic"]) for r in todo])
                sims = lv @ tv.T
                store.x("BEGIN")
                for i, r in enumerate(todo):
                    order = np.argsort(-sims[i])
                    j = int(order[0]); sim = float(sims[i, j])
                    lead = sim - float(sims[i, order[1]]) if len(order) > 1 else 1.0
                    lab_low, top_low = _expand(r["topic"]).lower(), s["topics"][j]["topic"].lower()
                    exact = lab_low == top_low or (len(lab_low) > 5 and (lab_low in top_low or top_low in lab_low))
                    # filed only when the match is close AND clearly ahead of the runner-up; a doubtful label waits for a person
                    ok = not _VAGUE.search(r["topic"]) and (exact or (sim >= 0.86 and lead >= 0.05) or (sim >= 0.88 and lead >= 0.03))
                    store.x("INSERT INTO ad_label(subject,label,skill,sim,manual,n,guess) VALUES(?,?,?,?,0,?,?) ON CONFLICT(subject,label) DO UPDATE SET skill=excluded.skill, sim=excluded.sim, n=excluded.n, guess=excluded.guess",
                            (subject, r["topic"], s["topics"][j]["key"] if ok else "", round(sim, 3), r["c"], "" if _VAGUE.search(r["topic"]) else s["topics"][j]["key"]))
                store.x("COMMIT")
            _build["done"] += 1
        _pool_cache.clear()
        store.kv_set("adaptive_labels_built", time.time())
    except Exception as e:                       # shown to the admin as it is
        _build["error"] = f"{e.__class__.__name__}: {e}"[:300]
        try:
            store.x("ROLLBACK")
        except Exception:
            pass
    finally:
        _build.update(running=False, finished=time.time())


def set_label(subject: str, label: str, skill: str) -> None:
    if skill:
        _skill(skill)
    store.x("UPDATE ad_label SET skill=?, manual=1 WHERE subject=? AND label=?", (skill, subject, label))
    store.x("DELETE FROM ad_qtopic WHERE qid IN (SELECT id FROM questions WHERE subject=? AND topic=?)", (subject, label))    # the person's choice replaces any one-by-one filing
    _pool_cache.clear()


def _by_label(skill: str) -> list[int]:
    s = _skill(skill)
    labels = [r["label"] for r in store.q("SELECT label FROM ad_label WHERE subject=? AND skill=?", (s["subject"], skill))]
    if not labels:
        return []
    return [r[0] for r in store.q(f"SELECT id FROM questions WHERE kind='mcq' AND quality='' AND answer<>'' AND subject=? AND topic IN ({','.join('?' * len(labels))}) "
                                  "AND length(stem)>=25", [s["subject"], *labels])]


def pool(skill: str) -> list[int]:
    """Ids of the bank questions filed under a topic: by the bank's own label, plus those filed one by one from their wording."""
    if skill not in _pool_cache:
        ids = set(_by_label(skill)) | {r[0] for r in store.q("SELECT qid FROM ad_qtopic WHERE skill=?", (skill,))}
        _pool_cache[skill] = sorted(ids)
    return _pool_cache[skill]


def _qtext(r) -> str:
    try:
        ans = next((o[1] for o in json.loads(r["options"] or "[]") if str(o[0]).upper() == (r["answer"] or "").upper()[:1]), "")
    except Exception:
        ans = ""
    return f"{r['stem'][:600]} Answer: {ans}"[:800]


def _vote(v: np.ndarray, train: np.ndarray, owner: np.ndarray, ntop: int, k: int = 12) -> tuple[np.ndarray, np.ndarray]:
    """For each question, the topic most of its nearest already-filed questions belong to, and how far ahead of the runner-up it is (0 to 1)."""
    sims = v @ train.T
    kk = min(k, train.shape[0])
    idx = np.argpartition(-sims, kk - 1, axis=1)[:, :kk]
    score = np.zeros((v.shape[0], ntop), dtype=np.float32)
    rows = np.arange(v.shape[0])[:, None]
    np.add.at(score, (rows, owner[idx]), np.maximum(sims[rows, idx], 0))
    order = np.argsort(-score, axis=1)
    best = order[:, 0]
    lead = (score[np.arange(len(best)), best] - (score[np.arange(len(best)), order[:, 1]] if ntop > 1 else 0)) / np.maximum(score.sum(1), 1e-6)
    return best, lead


async def sort_unfiled(only: list[str] | None = None, per_topic: int = 140) -> None:
    """Second pass: file the questions whose bank label was missing or vague, by comparing each one's wording with questions already filed.
    Before filing anything in a subject it tests itself on questions whose topic is known, and only files where that test says it is right 9 times in 10."""
    if _sort["running"]:
        return
    _sort.update(running=True, subject="", done=0, total=0, error="")
    try:
        report = store.kv_get("adaptive_sort", {}) or {}
        subs = [s for s in tree(True)["subjects"] if not only or s["subject"] in only]
        for s in subs:
            subject = s["subject"]; _sort.update(subject=subject, done=0, total=0)
            keys = [t["key"] for t in s["topics"]]
            rng = random.Random(11)
            tr_ids, tr_own = [], []
            for j, k in enumerate(keys):
                ids = _by_label(k)
                for i in rng.sample(ids, min(per_topic, len(ids))):
                    tr_ids.append(i); tr_own.append(j)
            taught = len({o for o in tr_own})
            if taught < 2 or len(tr_ids) < 60:
                report[subject] = {"tested": 0, "note": "Too few questions filed by label to learn from. File some labels by hand first."}
                continue
            rows = {r["id"]: r for r in store.q(f"SELECT id,stem,options,answer FROM questions WHERE id IN ({','.join('?' * len(tr_ids))})", tr_ids)}
            vec = await llm.embed([_qtext(rows[i]) for i in tr_ids])
            own = np.asarray(tr_own)
            test = np.asarray([rng.random() < 0.2 for _ in tr_ids])
            best, lead = _vote(vec[test], vec[~test], own[~test], len(keys))
            hit = best == own[test]
            bar, kept, prec = None, 0.0, float(hit.mean()) if len(hit) else 0.0
            for cut in [x / 100 for x in range(0, 60, 2)]:
                m = lead >= cut
                if m.sum() >= 20 and hit[m].mean() >= 0.90:
                    bar, kept, prec = cut, float(m.mean()), float(hit[m].mean()); break
            report[subject] = {"tested": int(test.sum()), "plain": round(float(hit.mean()), 3), "bar": bar, "kept": round(kept, 3), "precision": round(prec, 3),
                               "topics_taught": taught, "topics": len(keys), "when": time.time()}
            store.kv_set("adaptive_sort", report)
            if bar is None:
                continue
            filed = set()
            for k in keys:
                filed.update(_by_label(k))
            done = {r[0] for r in store.q("SELECT qid FROM ad_qtopic WHERE subject=? AND skill<>''", (subject,))}      # ones left unfiled last time get another try
            todo = [r for r in store.q("SELECT id,stem,options,answer FROM questions WHERE kind='mcq' AND quality='' AND answer<>'' AND subject=? AND length(stem)>=25", (subject,))
                    if r["id"] not in filed and r["id"] not in done]
            _sort["total"] = len(todo)
            for a in range(0, len(todo), 256):
                part = todo[a:a + 256]
                v = await llm.embed([_qtext(r) for r in part])
                b2, l2 = _vote(v, vec, own, len(keys))
                store.x("BEGIN")
                for r, bj, lj in zip(part, b2, l2):
                    store.x("INSERT OR REPLACE INTO ad_qtopic(qid,subject,skill,lead) VALUES(?,?,?,?)", (r["id"], subject, keys[int(bj)] if lj >= bar else "", float(lj)))
                store.x("COMMIT")
                _sort["done"] = a + len(part)
                await asyncio.sleep(0)
            for k in keys:                       # refresh only this subject's topics, once, so the app stays quick while sorting
                _pool_cache.pop(k, None)
            report[subject]["added"] = store.q("SELECT COUNT(*) FROM ad_qtopic WHERE subject=? AND skill<>''", (subject,))[0][0]
            store.kv_set("adaptive_sort", report)
    except Exception as e:
        _sort["error"] = f"{e.__class__.__name__}: {e}"[:300]
        try:
            store.x("ROLLBACK")
        except Exception:
            pass
    finally:
        _sort.update(running=False, finished=time.time())


def coverage() -> dict:
    """For the admin: how many questions each topic has, and which bank labels are still unsorted."""
    t = tree()
    out = []
    for s in t["subjects"]:
        tops = [{"key": x["key"], "topic": x["topic"], "questions": len(pool(x["key"]))} for x in s["topics"]]
        labs = [dict(r) for r in store.q("SELECT label,skill,sim,manual,n,guess FROM ad_label WHERE subject=? ORDER BY (skill='') DESC, n DESC", (s["subject"],))]
        total = store.q("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality='' AND answer<>'' AND subject=?", (s["subject"],))[0][0]
        filed = sum(x["questions"] for x in tops)
        out.append({"subject": s["subject"], "topics": tops, "labels": labs, "total": total, "filed": filed,
                    "thin": sum(1 for x in tops if x["questions"] < 15)})
    return {"subjects": out, "build": dict(_build), "built": store.kv_get("adaptive_labels_built", 0), "sort": dict(_sort), "sort_report": store.kv_get("adaptive_sort", {}) or {}}


# ---------------------------------------------------------------- the sums
def _sig(x: float) -> float:
    return 1 / (1 + math.exp(-max(-30.0, min(30.0, x))))


def _difficulty(qid: int) -> float:
    """How hard a question has proved, from everyone's answers. Unknown questions start in the middle."""
    r = store.q("SELECT n,right FROM ad_qstat WHERE qid=?", (qid,))
    n, right = (r[0]["n"], r[0]["right"]) if r else (0, 0)
    p = (right + 0.62 * 8) / (n + 8)                       # eight imaginary earlier answers at a typical 62 % keep early numbers calm
    known = min(0.98, max(0.02, (p - GUESS) / (1 - GUESS)))
    return max(-2.5, min(2.5, -math.log(known / (1 - known))))


def _p(theta: float, b: float) -> float:
    return GUESS + (1 - GUESS) * _sig(theta - b)


def _step(theta: float, b: float, ok: bool, n: int, gain: float = 1.6) -> float:
    """Move an estimate after one answer. Early answers move it a lot, later ones less; a surprise moves it more than the expected."""
    s = _sig(theta - b)
    k = max(0.35, gain / (1 + 0.15 * n))
    grad = (1 - GUESS) * s * (1 - s) / _p(theta, b) if ok else -s
    return max(-4.0, min(4.0, theta + k * grad))


def _state(owner: str, skill: str) -> dict:
    r = store.q("SELECT * FROM ad_state WHERE owner=? AND skill=?", (owner, skill))
    if r:
        return dict(r[0])
    sub = _subject(owner, _skill(skill)["subject"])
    return {"owner": owner, "skill": skill, "theta": 0.8 * sub["theta"], "n": 0, "right": 0, "stage": 0, "last": 0.0, "due": 0.0}


def _subject(owner: str, subject: str) -> dict:
    r = store.q("SELECT * FROM ad_subject WHERE owner=? AND subject=?", (owner, subject))
    return dict(r[0]) if r else {"owner": owner, "subject": subject, "theta": 0.0, "n": 0, "checked": 0.0}


def _save_state(s: dict) -> None:
    store.x("INSERT INTO ad_state(owner,skill,theta,n,right,stage,last,due) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(owner,skill) DO UPDATE SET "
            "theta=excluded.theta,n=excluded.n,right=excluded.right,stage=excluded.stage,last=excluded.last,due=excluded.due",
            (s["owner"], s["skill"], s["theta"], s["n"], s["right"], s["stage"], s["last"], s["due"]))


def _known(s: dict) -> bool:
    return s["n"] >= rules()["min_answers"] and s["theta"] >= _bar()


def _level(s: dict, sub: dict) -> str:
    if s["stage"] >= 1:
        return "known"
    if sub["checked"] and sub["theta"] >= _bar() + 0.3 and s["n"] == s["right"] and s["n"] < rules()["min_answers"]:
        return "likely"                         # a strong level check and no slip on this topic: offer to skip it with a two-question check
    if s["n"] == 0:
        return "new"
    return "weak" if s["n"] >= 3 and _sig(s["theta"]) < 0.45 else "learning"


def _gap(stage: int) -> float:
    return (rules()["first_gap"] if stage <= 1 else GAPS[min(stage, len(GAPS)) - 1]) * DAY


# ---------------------------------------------------------------- the student
def student(owner: str) -> dict:
    owner = _owner(owner)
    r = store.q("SELECT * FROM ad_student WHERE owner=?", (owner,))
    if not r:
        store.x("INSERT INTO ad_student(owner,created) VALUES(?,?)", (owner, time.time()))
        r = store.q("SELECT * FROM ad_student WHERE owner=?", (owner,))
    d = dict(r[0]); d["focus"] = json.loads(d["focus"] or "[]")
    return d


def set_student(owner: str, name: str | None, focus: list[str] | None, exam_date: str | None) -> dict:
    st = student(owner)
    names = {s["subject"] for s in tree()["subjects"]}
    if focus is not None:
        st["focus"] = [f for f in focus if f in names]
    if name is not None:
        st["name"] = name.strip()[:60]
    if exam_date is not None:
        st["exam_date"] = exam_date[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", exam_date[:10] or "") else ""
    store.x("UPDATE ad_student SET name=?, focus=?, exam_date=? WHERE owner=?", (st["name"], json.dumps(st["focus"]), st["exam_date"], st["owner"]))
    return st


def _day_start(ts: float | None = None) -> float:
    lt = time.localtime(ts or time.time())
    return time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))


def _streak(owner: str) -> int:
    days = {int(_day_start(r[0])) for r in store.q("SELECT ts FROM ad_log WHERE owner=? AND ts>?", (owner, time.time() - 120 * DAY))}
    d, n = int(_day_start()), 0
    if d not in days:
        d = int(_day_start(d - 3600))                       # today not started yet does not break the run
    while d in days:
        n += 1; d = int(_day_start(d - 3600))
    return n


def _prereqs() -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for r in store.q("SELECT skill,needs FROM ad_prereq"):
        out.setdefault(r["skill"], []).append(r["needs"])
    return out


def overview(owner: str) -> dict:
    """Everything the student's "My path" page shows: today's tasks, points, and the map of what they know."""
    st = student(owner); owner = st["owner"]
    t, R, now = tree(), rules(), time.time()
    states = {r["skill"]: dict(r) for r in store.q("SELECT * FROM ad_state WHERE owner=?", (owner,))}
    subs = {r["subject"]: dict(r) for r in store.q("SELECT * FROM ad_subject WHERE owner=?", (owner,))}
    pre = _prereqs()
    subjects, reviews, fixes, fresh = [], [], [], []
    focus = st["focus"] or []
    for s in t["subjects"]:
        sub = subs.get(s["subject"]) or {"theta": 0.0, "n": 0, "checked": 0.0}
        tops, known, opened_new, weak_here = [], 0, 0, 0
        for x in s["topics"]:
            stt = states.get(x["key"]) or {"theta": 0.8 * sub["theta"], "n": 0, "right": 0, "stage": 0, "last": 0.0, "due": 0.0}
            lvl = _level(stt, sub)
            nq = len(pool(x["key"]))
            known += lvl == "known"
            row = {"key": x["key"], "topic": x["topic"], "level": lvl, "pct": round(100 * _sig(stt["theta"])) if stt["n"] else None,
                   "answers": stt["n"], "questions": nq, "due": stt["due"] if stt["stage"] else 0, "stage": stt["stage"]}
            tops.append(row)
            if not nq:
                continue
            base = {"skill": x["key"], "topic": x["topic"], "subject": s["subject"]}
            if lvl == "known" and stt["due"] <= now:
                reviews.append({**base, "kind": "review", "n": R["review_q"], "overdue": now - stt["due"]})
            elif lvl == "weak":
                weak_here += 1
                fixes.append({**base, "kind": "fix", "n": R["learn_q"], "pct": row["pct"], "last": stt["last"]})
            elif lvl in ("new", "likely", "learning") and (not focus or s["subject"] in focus) and opened_new < 2 and weak_here < 2:   # two shaky topics in a subject: repair before opening more
                waiting = [p for p in pre.get(x["key"], []) if p in t["skills"] and (states.get(p) or {}).get("stage", 0) < 1]
                row["waiting"] = [t["skills"][p]["topic"] for p in waiting]
                if not waiting:
                    opened_new += 1
                    fresh.append({**base, "kind": "quick" if lvl == "likely" else "learn", "n": 2 if lvl == "likely" else R["learn_q"], "started": stt["n"] > 0})
        with_q = [x for x in tops if x["questions"]]
        subjects.append({"subject": s["subject"], "checked": bool(sub["checked"]), "pct": round(100 * _sig(sub["theta"])) if sub["n"] else None,
                         "known": known, "total": len(tops), "ready": len(with_q), "topics": tops})
    reviews.sort(key=lambda r: -r["overdue"])
    fixes.sort(key=lambda r: r["last"])           # the one left longest comes first
    tasks: list[dict] = reviews[:3] + fixes[:2]
    # which subjects to bring new work from: the student's choice, else the first unfinished ones in syllabus order
    by_sub: dict[str, list[dict]] = {}
    for f in fresh:
        by_sub.setdefault(f["subject"], []).append(f)
    order = [s for s in (focus or [x["subject"] for x in subjects]) if s in by_sub][: (3 if focus else 1)]
    for sname in order:
        sj = next(x for x in subjects if x["subject"] == sname)
        if not sj["checked"] and sj["ready"] >= 3:
            tasks.append({"kind": "check", "subject": sname, "topic": "Find my level", "skill": "", "n": R["check_q"]})
        else:
            tasks.extend(by_sub[sname][: (1 if len(order) > 1 else 2)])
    for k in tasks:
        k["points"] = k["n"] * 10 + 20
    try:
        from . import mastery
        tasks = mastery.decorate(owner, tasks)
    except Exception:
        pass
    today = store.q("SELECT COALESCE(SUM(xp),0) x, COUNT(*) c, COALESCE(SUM(ok),0) r FROM ad_log WHERE owner=? AND ts>=?", (owner, _day_start()))[0]
    allv = store.q("SELECT COALESCE(SUM(xp),0) x, COUNT(*) c, COALESCE(SUM(ok),0) r FROM ad_log WHERE owner=?", (owner,))[0]
    open_s = store.q("SELECT sid,kind,subject,skill FROM ad_session WHERE owner=? AND done=0 AND kind<>'followup' AND created>? ORDER BY created DESC LIMIT 1", (owner, now - 6 * 3600))
    return {"student": st, "tasks": tasks[:6], "subjects": subjects, "rules": {"daily_xp": R["daily_xp"], "mastery": R["mastery"]},
            "today": {"points": today["x"], "answers": today["c"], "right": today["r"]},
            "all": {"points": allv["x"], "answers": allv["c"], "right": allv["r"], "known": sum(s["known"] for s in subjects), "topics": sum(s["ready"] for s in subjects)},
            "streak": _streak(owner), "resume": dict(open_s[0]) if open_s else None}


# ---------------------------------------------------------------- a sitting: one task, question by question
def fixed(q: dict) -> dict:
    """The question as corrected by a reviewer, if a correction has been published for it."""
    try:
        f = store.q("SELECT * FROM tc_fix WHERE qid=? AND status='published' ORDER BY version DESC LIMIT 1", (q["id"],))
    except Exception:
        f = []
    if f:
        q = dict(q)
        if f[0]["answer"]:
            q["answer"] = f[0]["answer"]
        if f[0]["explanation"]:
            q["explanation"] = f[0]["explanation"]
        q["fix_version"] = f[0]["version"]; q["fixed_by"] = f[0]["reviewer"]
    return q


def get_q(qid: int) -> dict | None:
    r = store.q("SELECT * FROM questions WHERE id=?", (qid,))
    return fixed(bank.row(r[0])) if r else None


def reviewed_ids(ids: list[int]) -> set[int]:
    if not ids:
        return set()
    try:
        return {r[0] for r in store.q(f"SELECT qid FROM tc_item WHERE status='reviewed' AND qid IN ({','.join('?' * len(ids))})", ids)}
    except Exception:
        return set()


def followup_item(owner: str, skill: str, avoid: int, skilltype: str = "", only: set[int] | None = None) -> tuple[dict | None, dict]:
    """A different question on the same topic that this student has never been shown. Reviewed questions first.
    Returns the question (or None) and a note saying what kind it is, for the decision trace."""
    ids = [i for i in pool(skill) if i != avoid and (only is None or i in only)]
    seen = {r[0] for r in store.q("SELECT DISTINCT qid FROM ad_log WHERE owner=? AND qid>0", (owner,))}
    try:
        seen |= {r[0] for r in store.q("SELECT qid FROM ad_shown WHERE owner=?", (owner,))}
    except Exception:
        pass
    opened = {r[0] for r in store.q("SELECT cur FROM ad_session WHERE owner=? AND cur>0", (owner,))}
    fresh = [i for i in ids if i not in seen and i not in opened]
    flagged = {r[0] for r in store.q("SELECT qid FROM ad_qstat WHERE flagged=1")}
    fresh = [i for i in fresh if i not in flagged]
    rev = reviewed_ids(fresh)
    if skilltype:
        typed = {r[0] for r in store.q("SELECT qid FROM tc_item WHERE skilltype=? AND status='reviewed'", (skilltype,))} & set(fresh)
        if not typed:
            return None, {"available": False, "reason": f"No reviewed question tagged '{skilltype}' that this student has not seen."}
        fresh, rev = list(typed), typed
    order = [i for i in fresh if i in rev] + random.sample([i for i in fresh if i not in rev], min(30, len([i for i in fresh if i not in rev])))
    for i in order:
        q = get_q(i)
        if q and _good(q):
            return q, {"available": True, "reviewed": i in rev, "qid": i}
    return None, {"available": False, "reason": "The student has already seen every question filed under this topic." if pool(skill) else "No questions are filed under this topic."}


def _public(q: dict) -> dict:
    return {"id": q["id"], "stem": q["stem"], "options": q["options"], "exam": (q.get("source") or "").startswith("NEET PG exam")}


def _next_q(owner: str, skill: str, theta: float, skip: set[int]) -> dict | None:
    ids = pool(skill)
    if not ids:
        return None
    seen = {r[0] for r in store.q("SELECT qid FROM ad_log WHERE owner=? AND skill=? AND ts>?", (owner, skill, time.time() - 60 * DAY))} | skip
    try:
        skip = skip | {r[0] for r in store.q("SELECT qid FROM ad_shown WHERE owner=?", (owner,))}      # worked examples are never asked as tests
        seen |= skip
    except Exception:
        pass
    cand = [i for i in ids if i not in seen] or [i for i in ids if i not in skip]
    if not cand:
        return None
    sample = random.sample(cand, min(40, len(cand)))
    flagged = {r[0] for r in store.q(f"SELECT qid FROM ad_qstat WHERE flagged=1 AND qid IN ({','.join('?' * len(sample))})", sample)}
    target = rules()["target"] / 100
    sample.sort(key=lambda i: abs(_p(theta, _difficulty(i)) - target) + random.random() * 0.04)
    for i in sample:
        if i in flagged:
            continue
        r = store.q("SELECT * FROM questions WHERE id=?", (i,))
        if r and _good(bank.row(r[0])):
            return bank.row(r[0])
    return None


def _sess(sid: str, owner: str) -> dict:
    r = store.q("SELECT * FROM ad_session WHERE sid=? AND owner=?", (sid, owner))
    if not r:
        raise ValueError("That task was not found. Open My path and start it again.")
    d = dict(r[0]); d["asked"] = json.loads(d["asked"] or "[]")
    return d


def _pick_for(sess: dict) -> tuple[dict | None, str]:
    """The next question of a sitting, and the topic it belongs to."""
    owner, skip = sess["owner"], {a["qid"] for a in sess["asked"]}
    if sess["kind"] != "check":
        return _next_q(owner, sess["skill"], _state(owner, sess["skill"])["theta"], skip), sess["skill"]
    # a level check walks the subject's topics, least-tested first, so ten questions touch ten topics
    sub = _subject(owner, sess["subject"])
    tops = [x["key"] for s in tree()["subjects"] if s["subject"] == sess["subject"] for x in s["topics"] if pool(x["key"])]
    used: dict[str, int] = {}
    for a in sess["asked"]:
        used[a["skill"]] = used.get(a["skill"], 0) + 1
    random.shuffle(tops)
    tops.sort(key=lambda k: used.get(k, 0))
    for k in tops:
        q = _next_q(owner, k, sub["theta"], skip)
        if q:
            return q, k
    return None, ""


def start(owner: str, kind: str, skill: str = "", subject: str = "", parent: str = "", qid: int = 0) -> dict:
    owner = student(owner)["owner"]
    R = rules()
    if kind == "followup":
        # one fresh question, chosen by the teaching engine, answered inside another sitting which stays open
        if not qid or not get_q(qid):
            raise ValueError("No follow-up question was chosen.")
        subject = _skill(skill)["subject"]
        old = store.q("SELECT sid FROM ad_session WHERE owner=? AND kind='followup' AND parent=? AND cur=? AND done=0", (owner, parent, qid))
        sid = old[0]["sid"] if old else uuid.uuid4().hex[:16]             # asking twice gives the same sitting, not a second one
        if not old:
            store.x("INSERT INTO ad_session(sid,owner,kind,subject,skill,total,created,parent,cur,cur_skill) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (sid, owner, kind, subject, skill, 1, time.time(), parent, qid, skill))
        return {"sid": sid, "kind": kind, "subject": subject, "topic": _skill(skill)["topic"], "at": 1, "total": 1, "question": _public(get_q(qid)), "q_topic": _skill(skill)["topic"]}
    if kind not in ("check", "learn", "fix", "review", "quick"):
        raise ValueError("Unknown kind of task.")
    if kind == "check":
        if subject not in {s["subject"] for s in tree()["subjects"]}:
            raise ValueError("Choose a subject.")
        total = R["check_q"]
    else:
        subject = _skill(skill)["subject"]
        total = {"learn": R["learn_q"], "fix": R["learn_q"], "review": R["review_q"], "quick": 2}[kind]
    sid = uuid.uuid4().hex[:16]
    store.x("UPDATE ad_session SET done=? WHERE owner=? AND done=0", (time.time(), owner))            # one open task at a time
    store.x("INSERT INTO ad_session(sid,owner,kind,subject,skill,total,created) VALUES(?,?,?,?,?,?,?)", (sid, owner, kind, subject, skill, total, time.time()))
    return _serve(_sess(sid, owner))


def _serve(sess: dict) -> dict:
    q, k = _pick_for(sess)
    head = {"sid": sess["sid"], "kind": sess["kind"], "subject": sess["subject"], "topic": _skill(sess["skill"])["topic"] if sess["skill"] else "Find my level",
            "at": len(sess["asked"]) + 1, "total": sess["total"]}
    if not q:
        if not sess["asked"]:
            store.x("UPDATE ad_session SET done=? WHERE sid=?", (time.time(), sess["sid"]))
            raise ValueError("There are no questions filed under this topic yet. An admin can add them in Learning engine.")
        return {**head, "done": _finish(sess)}
    store.x("UPDATE ad_session SET cur=?, cur_skill=? WHERE sid=?", (q["id"], k, sess["sid"]))
    return {**head, "question": _public(q), "q_topic": _skill(k)["topic"]}


def resume(owner: str, sid: str) -> dict:
    owner = _owner(owner)
    sess = _sess(sid, owner)
    if sess["kind"] in ("lesson", "quiz"):
        from . import mastery
        return mastery.step(sess)
    if sess["done"]:
        return {"sid": sid, "done": json.loads(sess["summary"] or "{}")}
    if sess["cur"]:
        r = store.q("SELECT * FROM questions WHERE id=?", (sess["cur"],))
        if r:
            return {"sid": sid, "kind": sess["kind"], "subject": sess["subject"], "topic": _skill(sess["skill"])["topic"] if sess["skill"] else "Find my level",
                    "at": len(sess["asked"]) + 1, "total": sess["total"], "question": _public(bank.row(r[0])), "q_topic": _skill(sess["cur_skill"])["topic"]}
    return _serve(sess)


def answer(owner: str, sid: str, qid: int, pick: str, secs: float = 0) -> dict:
    owner = _owner(owner)
    sess = _sess(sid, owner)
    if sess["cur"] != qid:
        last = json.loads(sess.get("last") or "{}")
        if last.get("qid") == qid:                    # the same answer arriving again (a retry, a double click, a refresh): same reply, nothing counted twice
            return {**last["out"], "repeat_request": True}
        raise ValueError("That question is no longer open.")
    if sess["done"]:
        raise ValueError("That question is no longer open.")
    q = get_q(qid)
    skill, now = sess["cur_skill"], time.time()
    pick = (pick or "").strip().upper()[:1]
    ok = pick == (q["answer"] or "").strip().upper()[:1]
    b = _difficulty(qid)
    st, sub = _state(owner, skill), _subject(owner, sess["subject"])
    before = st["theta"]
    seen = bool(store.q("SELECT 1 FROM ad_log WHERE owner=? AND qid=? LIMIT 1", (owner, qid)))
    try:
        seen = seen or bool(store.q("SELECT 1 FROM ad_shown WHERE owner=? AND qid=?", (owner, qid)))     # shown earlier as a worked example, with its key
        helped = bool(store.q("SELECT 1 FROM tc_help WHERE owner=? AND qid=? AND action NOT IN ('clarify') LIMIT 1", (owner, qid)))
        stype = store.q("SELECT skilltype FROM tc_item WHERE qid=? AND status='reviewed'", (qid,))
    except Exception:
        helped, stype = False, []
    counts = not seen and not helped                  # only a first, unaided answer says something about what the student knows or how hard the question is
    if counts:
        st["theta"] = _step(st["theta"], b, ok, st["n"])
        st["n"] += 1; st["right"] += int(ok)
        sub["theta"] = _step(sub["theta"], b, ok, sub["n"], gain=1.8 if sess["kind"] == "check" else 0.8)
        store.x("INSERT INTO ad_subject(owner,subject,theta,n,checked) VALUES(?,?,?,?,?) ON CONFLICT(owner,subject) DO UPDATE SET theta=excluded.theta, n=excluded.n",
                (owner, sess["subject"], sub["theta"], sub["n"] + 1, sub["checked"]))
        store.x("INSERT INTO ad_qstat(qid,n,right) VALUES(?,1,?) ON CONFLICT(qid) DO UPDATE SET n=n+1, right=right+excluded.right", (qid, int(ok)))
    st["last"] = now
    _save_state(st)
    xp = (10 if ok else 2) if counts else 0
    if counts and not ok and pick != "?" and 0 < float(secs or 0) < 2.5:
        xp = 0                                        # a wrong answer in under 2.5 seconds is a guess, not an attempt: no points for it
    if counts and sess["kind"] == "check":
        # a level check spreads its evidence along the links: right on a topic speaks for the untested topics it rests on, wrong speaks against the ones resting on it
        try:
            near = [r["needs"] for r in store.q("SELECT needs FROM ad_prereq WHERE skill=?", (skill,))] if ok else [r["skill"] for r in store.q("SELECT skill FROM ad_prereq WHERE needs=?", (skill,))]
            for other in near:
                if other in tree()["skills"] and not store.q("SELECT 1 FROM ad_state WHERE owner=? AND skill=? AND n>0", (owner, other)):
                    o = _state(owner, other); o["theta"] = max(-4.0, min(4.0, o["theta"] + (0.35 if ok else -0.35))); _save_state(o)
        except Exception:
            pass
    store.x("INSERT INTO ad_log(owner,skill,subject,qid,pick,ok,secs,kind,xp,ts,helped,repeat,skilltype,sid) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (owner, skill, sess["subject"], qid, pick, int(ok), max(0.0, min(float(secs or 0), 900.0)), sess["kind"], xp, now, int(helped), int(seen), stype[0]["skilltype"] if stype else "", sid))
    log_id = store.q("SELECT last_insert_rowid()")[0][0]
    sess["asked"].append({"qid": qid, "ok": ok, "skill": skill})
    store.x("UPDATE ad_session SET asked=?, cur=0 WHERE sid=?", (json.dumps(sess["asked"]), sid))
    out = {"ok": ok, "answer": q["answer"], "explanation": (q.get("explanation") or "").strip(), "points": xp, "attempt": log_id, "counted": counts,
           "reviewed": bool(reviewed_ids([qid])), "fixed_by": q.get("fixed_by", ""),
           "pct": round(100 * _sig(st["theta"])), "moved": round(100 * (_sig(st["theta"]) - _sig(before))), "q_topic": _skill(skill)["topic"]}
    # a task ends at its length, or early once the answer is beyond doubt either way
    early = sess["kind"] in ("learn", "fix") and len(sess["asked"]) >= 4 and _known(st) and sum(a["ok"] for a in sess["asked"][-3:]) == 3
    if sess["kind"] in ("lesson", "quiz"):
        from . import mastery
        out["next"] = mastery.advance(sess, qid, ok, out)
    elif sess["kind"] == "followup":
        store.x("UPDATE ad_session SET done=?, summary=? WHERE sid=?", (now, json.dumps({"kind": "followup", "right": int(ok), "n": 1}), sid))
        out["next"] = {"sid": sid, "done": {"kind": "followup", "right": int(ok), "n": 1, "parent": sess.get("parent") or ""}}
    elif len(sess["asked"]) >= sess["total"] or early:
        out["next"] = {"sid": sid, "done": _finish(sess)}
    else:
        out["next"] = _serve(sess)                    # the next question is chosen and stored now, so a refresh comes back to this same one
    store.x("UPDATE ad_session SET last=? WHERE sid=?", (json.dumps({"qid": qid, "out": out}), sid))
    return out


def _finish(sess: dict) -> dict:
    owner, now, kind = sess["owner"], time.time(), sess["kind"]
    right, n = sum(a["ok"] for a in sess["asked"]), len(sess["asked"])
    res = {"kind": kind, "right": right, "n": n, "subject": sess["subject"], "points": 20, "topic": "", "outcome": "", "next_due": 0, "weak": [], "strong": []}
    if kind == "check":
        sub = _subject(owner, sess["subject"])
        store.x("UPDATE ad_subject SET checked=? WHERE owner=? AND subject=?", (now, owner, sess["subject"]))
        per: dict[str, list[bool]] = {}
        for a in sess["asked"]:
            per.setdefault(a["skill"], []).append(a["ok"])
        res["weak"] = [_skill(k)["topic"] for k, v in per.items() if not any(v)][:6]
        res["strong"] = [_skill(k)["topic"] for k, v in per.items() if all(v)][:6]
        res["pct"] = round(100 * _sig(sub["theta"]))
        res["outcome"] = "placed"
    else:
        st = _state(owner, sess["skill"])
        res["topic"], res["pct"] = _skill(sess["skill"])["topic"], round(100 * _sig(st["theta"]))
        if kind == "review":
            passed = right * 2 >= n and n > 0
            st["stage"] = min(len(GAPS), st["stage"] + 1) if passed else 0 if st["theta"] < _bar() - 0.8 else max(1, st["stage"] - 1)
            st["due"] = now + (_gap(st["stage"]) if passed else DAY)
            res["outcome"] = "kept" if passed else ("lost" if st["stage"] == 0 else "shaky")
        elif kind == "quick":
            if right == n and n >= 2:
                st["theta"], st["stage"] = max(st["theta"], _bar() + 0.2), 2
                store.x("UPDATE ad_state SET placed=1 WHERE owner=? AND skill=?", (owner, sess["skill"]))     # passed by a two-question check: the real count of answers is kept
                st["due"] = now + _gap(2); res["outcome"] = "skipped"
            else:
                res["outcome"] = "learn"
        else:
            if _known(st):
                st["stage"] = max(1, st["stage"]); st["due"] = now + _gap(st["stage"]); res["outcome"] = "passed"
            else:
                res["outcome"] = "more"
        _save_state(st)
        res["next_due"] = st["due"] if st["stage"] else 0
        from . import mastery
        if res["outcome"] in ("passed", "kept", "skipped"):
            mastery.credit(owner, sess["skill"], True)       # practising a topic also revises what it encompasses, by the weight of each link
        elif res["outcome"] in ("lost", "shaky"):
            mastery.credit(owner, sess["skill"], False)      # a failed review pulls forward the topics that are built on this one
    store.x("INSERT INTO ad_log(owner,skill,subject,qid,pick,ok,secs,kind,xp,ts) VALUES(?,?,?,0,'',0,0,'bonus',20,?)", (owner, sess["skill"], sess["subject"], now))
    store.x("UPDATE ad_session SET done=?, summary=? WHERE sid=?", (now, json.dumps(res), sess["sid"]))
    return res


# ---------------------------------------------------------------- admin: links between topics, students, question health
def set_prereq(skill: str, needs: str, on: bool) -> None:
    _skill(skill); _skill(needs)
    if skill == needs:
        raise ValueError("A topic cannot need itself.")
    if on:
        seen, todo = set(), [needs]              # refuse a loop: would 'needs' (directly or not) need 'skill'?
        pre = _prereqs()
        while todo:
            k = todo.pop()
            if k == skill:
                raise ValueError("That would make a circle: the other topic already depends on this one.")
            if k not in seen:
                seen.add(k); todo.extend(pre.get(k, []))
        store.x("INSERT OR IGNORE INTO ad_prereq(skill,needs) VALUES(?,?)", (skill, needs))
    else:
        store.x("DELETE FROM ad_prereq WHERE skill=? AND needs=?", (skill, needs))


def prereqs() -> list[dict]:
    sk = tree()["skills"]
    return [{"skill": r["skill"], "needs": r["needs"], "weight": (r["weight"] if "weight" in r.keys() else 0), "topic": sk[r["skill"]]["topic"], "subject": sk[r["skill"]]["subject"],
             "needs_topic": sk[r["needs"]]["topic"], "needs_subject": sk[r["needs"]]["subject"]}
            for r in store.q("SELECT * FROM ad_prereq") if r["skill"] in sk and r["needs"] in sk]


def students() -> dict:
    sk, now = tree()["skills"], time.time()
    rows = []
    for r in store.q("SELECT s.owner, s.name, s.created, COUNT(l.id) c, COALESCE(SUM(l.ok),0) ok, COALESCE(SUM(l.xp),0) xp, COALESCE(MAX(l.ts),0) last "
                     "FROM ad_student s LEFT JOIN ad_log l ON l.owner=s.owner AND l.kind<>'bonus' GROUP BY s.owner ORDER BY last DESC LIMIT 200"):
        d = dict(r)
        if not d["c"]:
            continue
        d["known"] = store.q("SELECT COUNT(*) FROM ad_state WHERE owner=? AND stage>=1", (d["owner"],))[0][0]
        d["week"] = store.q("SELECT COUNT(*) FROM ad_log WHERE owner=? AND kind<>'bonus' AND ts>?", (d["owner"], now - 7 * DAY))[0][0]
        d["label"] = d["name"] or "Student " + d["owner"][-5:]
        rows.append(d)
    hard = [{"topic": sk[r["skill"]]["topic"], "subject": sk[r["skill"]]["subject"], "answers": r["c"], "right": round(100 * r["ok"] / r["c"]), "students": r["s"]}
            for r in store.q("SELECT skill, COUNT(*) c, SUM(ok) ok, COUNT(DISTINCT owner) s FROM ad_log WHERE kind<>'bonus' GROUP BY skill HAVING c>=8 ORDER BY 1.0*ok/c LIMIT 12") if r["skill"] in sk]
    return {"students": rows, "hardest": hard,
            "totals": {"answers": store.q("SELECT COUNT(*) FROM ad_log WHERE kind<>'bonus'")[0][0], "week": store.q("SELECT COUNT(*) FROM ad_log WHERE kind<>'bonus' AND ts>?", (now - 7 * DAY,))[0][0]}}


def suspects() -> list[dict]:
    """Questions most students get wrong in the same way: often a wrong key or a badly worded question. For a doctor to check."""
    out = []
    for r in store.q("SELECT qid,n,right,flagged FROM ad_qstat WHERE n>=6 AND 1.0*right/n<=0.25 ORDER BY flagged, 1.0*right/n, n DESC LIMIT 40"):
        q = store.q("SELECT * FROM questions WHERE id=?", (r["qid"],))
        if not q:
            continue
        q = bank.row(q[0])
        picks = store.q("SELECT pick, COUNT(*) c FROM ad_log WHERE qid=? AND pick<>'' GROUP BY pick ORDER BY c DESC", (r["qid"],))
        out.append({"id": q["id"], "stem": q["stem"], "options": q["options"], "answer": q["answer"], "subject": q["subject"], "n": r["n"], "right": r["right"],
                    "flagged": bool(r["flagged"]), "picks": [[p["pick"], p["c"]] for p in picks]})
    return out


def flag(qid: int, on: bool) -> None:
    store.x("INSERT INTO ad_qstat(qid,flagged) VALUES(?,?) ON CONFLICT(qid) DO UPDATE SET flagged=excluded.flagged", (qid, int(on)))


def forget(owner: str) -> dict:
    """Remove one student's path completely, and take their answers back out of the question statistics."""
    owner = _owner(owner)
    rows = store.q("SELECT qid, ok FROM ad_log WHERE owner=? AND qid>0", (owner,))
    store.x("BEGIN")
    for r in rows:
        store.x("UPDATE ad_qstat SET n=MAX(0,n-1), right=MAX(0,right-?) WHERE qid=?", (r["ok"], r["qid"]))
    for t in ("ad_log", "ad_state", "ad_subject", "ad_session", "ad_student", "tc_help", "tc_rev", "tc_essay", "ad_kp", "ad_shown", "iq_item", "mq_try", "fq_try"):
        store.x(f"DELETE FROM {t} WHERE owner=?", (owner,))
    store.x("COMMIT")
    return {"removed_answers": len(rows)}


# ---------------------------------------------------------------- routes
router = APIRouter()


def _g(fn, *a):
    try:
        return fn(*a)
    except ValueError as e:
        raise HTTPException(400, str(e))


class StartIn(BaseModel):
    owner: str
    kind: str
    skill: str = ""
    subject: str = ""


class AnswerIn(BaseModel):
    owner: str
    sid: str
    qid: int
    pick: str
    secs: float = 0


class StudentIn(BaseModel):
    owner: str
    name: str | None = None
    focus: list[str] | None = None
    exam_date: str | None = None


class LabelIn(BaseModel):
    subject: str
    label: str
    skill: str = ""


class PrereqIn(BaseModel):
    skill: str
    needs: str
    on: bool = True


class FlagIn(BaseModel):
    qid: int
    on: bool = True


@router.get("/api/path")
def path_overview(owner: str):
    return _g(overview, owner)


@router.post("/api/path/student")
def path_student(body: StudentIn):
    return _g(set_student, body.owner, body.name, body.focus, body.exam_date)


@router.post("/api/path/start")
def path_start(body: StartIn):
    return _g(start, body.owner, body.kind, body.skill, body.subject)


@router.get("/api/path/resume")
def path_resume(owner: str, sid: str):
    return _g(resume, owner, sid)


@router.post("/api/path/answer")
def path_answer(body: AnswerIn):
    return _g(answer, body.owner, body.sid, body.qid, body.pick, body.secs)


@router.get("/api/admin/path")
def admin_path():
    return {"coverage": coverage(), "rules": rules(), "rule_info": RULES, "prereqs": prereqs(), **students(), "suspects": suspects()}


@router.post("/api/admin/path/build")
async def admin_path_build(redo: bool = False):
    if not _build["running"]:
        asyncio.create_task(build_labels(redo))
    return {"started": True}


class SortIn(BaseModel):
    subjects: list[str] = []


@router.post("/api/admin/path/sort")
async def admin_path_sort(body: SortIn):
    if not _sort["running"]:
        asyncio.create_task(sort_unfiled(body.subjects or None))
    return {"started": True}


@router.post("/api/admin/path/label")
def admin_path_label(body: LabelIn):
    return _g(set_label, body.subject, body.label, body.skill) or {"ok": True}


@router.post("/api/admin/path/rules")
def admin_path_rules(body: dict):
    return set_rules(body)


@router.post("/api/admin/path/prereq")
def admin_path_prereq(body: PrereqIn):
    return _g(set_prereq, body.skill, body.needs, body.on) or {"ok": True}


@router.post("/api/admin/path/forget")
def admin_path_forget(owner: str):
    return _g(forget, owner)


@router.post("/api/admin/path/flag")
def admin_path_flag(body: FlagIn):
    flag(body.qid, body.on)
    return {"ok": True}
