"""Mastery learning, after "The Math Academy Way" (the reference the product owner supplied), on top of the learning engine.

  * A lesson on a topic is a short run of KNOWLEDGE POINTS. Each one opens with a worked example (a real exam question shown with its key and
    explanation, beside what the verified books say), followed by two to five practice questions on that same point. Two right with the last
    one right passes the point; three wrong, or five without passing, stops the lesson there. (book p74-75, p397)
  * A lesson stopped twice at the same point brings remedial reviews of the topics it rests on. (p76)
  * Links between topics carry a WEIGHT: how much of the earlier topic is exercised when the later one is practised. Passing work on a topic
    pushes back the revision of what it encompasses by that share; failing a review pulls forward the topics that encompass it. (FIRe, p364-367)
  * A QUIZ is timed, mixed across everything known, with no help and no feedback until the end; each missed question brings a remedial
    review of its topic. (p293, p403-405)

Knowledge points here are the named things a topic's exam questions ask about most (teach.lesson_menu). No language model decides anything.
"""
from __future__ import annotations

import asyncio
import json
import random
import time
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import adaptive, migrate, teach
from .memory import store
from .tests import _good, _owner

migrate.run()
DAY = 86400.0
KP_PER_LESSON, KP_MIN_QUESTIONS = 4, 5
QUIZ_N, QUIZ_SECONDS_EACH, QUIZ_EVERY_DAYS, QUIZ_MIN_TOPICS = 10, 75, 2, 3
_sug = {"running": False, "done": 0, "total": 0, "error": "", "finished": 0.0}


# ---------------------------------------------------------------- knowledge points
def _kp_questions(skill: str) -> dict[str, list[int]]:
    teach.lesson_menu(skill)
    return {name: sorted(ids) for name, ids in teach._menu_cache[skill][2].items()}


def topic_kps(skill: str) -> list[dict]:
    """The knowledge points a lesson on this topic is made of: the most-asked named things that have enough questions to practise on."""
    q = _kp_questions(skill)
    return [m for m in teach.lesson_menu(skill) if len(q.get(m["name"], [])) >= KP_MIN_QUESTIONS][:KP_PER_LESSON]


def _shown(owner: str) -> set[int]:
    return {r[0] for r in store.q("SELECT DISTINCT qid FROM ad_log WHERE owner=? AND qid>0", (owner,))} | {r[0] for r in store.q("SELECT qid FROM ad_shown WHERE owner=?", (owner,))}


def plan(owner: str, skill: str) -> list[dict]:
    """The points of this topic the student has not passed yet, each with questions they have not seen."""
    passed = {r["kp"] for r in store.q("SELECT kp FROM ad_kp WHERE owner=? AND skill=? AND passed>0", (owner, skill))}
    seen, q = _shown(owner), _kp_questions(skill)
    return [m for m in topic_kps(skill) if m["name"] not in passed and sum(1 for i in q[m["name"]] if i not in seen) >= 3]


def _state(sess: dict) -> dict:
    return json.loads(sess.get("state") or "{}")


def _save(sid: str, st: dict, **cols) -> None:
    sets, args = ["state=?"], [json.dumps(st)]
    for k, v in cols.items():
        sets.append(f"{k}=?"); args.append(v)
    store.x(f"UPDATE ad_session SET {', '.join(sets)} WHERE sid=?", (*args, sid))


def _pick_q(owner: str, skill: str, kp: str, avoid: set[int], want_explained: bool = False) -> dict | None:
    seen = _shown(owner) | avoid
    ids = [i for i in _kp_questions(skill).get(kp, []) if i not in seen]
    flagged = {r[0] for r in store.q("SELECT qid FROM ad_qstat WHERE flagged=1")}
    random.shuffle(ids)
    best = None
    for i in ids:
        if i in flagged:
            continue
        q = adaptive.get_q(i)
        if not q or not _good(q):
            continue
        if not want_explained or len((q.get("explanation") or "").strip()) >= 60:
            return q
        best = best or q
    return best


def lesson_start(owner: str, skill: str) -> dict:
    owner = adaptive.student(owner)["owner"]
    sk = adaptive._skill(skill)
    todo = plan(owner, skill)
    if not todo:
        raise LookupError("This topic has no lesson of knowledge points (too few questions per point, or all its points are already passed).")
    sid = uuid.uuid4().hex[:16]
    store.x("UPDATE ad_session SET done=? WHERE owner=? AND done=0 AND kind<>'followup'", (time.time(), owner))
    store.x("INSERT INTO ad_session(sid,owner,kind,subject,skill,total,created,state) VALUES(?,?,?,?,?,?,?,?)",
            (sid, owner, "lesson", sk["subject"], skill, len(todo) * 5, time.time(), json.dumps({"kps": [m["name"] for m in todo], "i": 0, "phase": "example", "right": 0, "asked": 0, "used": [], "done_kps": []})))
    return step(adaptive._sess(sid, owner))


def step(sess: dict) -> dict:
    """What the student should be looking at right now in a lesson or quiz. Asking again returns the same thing."""
    if sess["kind"] == "quiz":
        return _quiz_view(sess)
    st, owner, skill = _state(sess), sess["owner"], sess["skill"]
    sk = adaptive._skill(skill)
    if sess["done"]:
        return {"sid": sess["sid"], "kind": "lesson", "done": json.loads(sess["summary"] or "{}")}
    kp = st["kps"][st["i"]]
    head = {"sid": sess["sid"], "kind": "lesson", "subject": sk["subject"], "topic": sk["topic"], "skill": skill, "kp": kp, "kp_no": st["i"] + 1, "kp_total": len(st["kps"]),
            "phase": st["phase"], "kp_right": st["right"], "kp_asked": st["asked"]}
    if st["phase"] == "example":
        if not st.get("ex"):
            q = _pick_q(owner, skill, kp, set(st["used"]), want_explained=True)
            if not q:
                return _end(sess, st, "no_questions")
            st["ex"] = q["id"]; st["used"].append(q["id"])
            store.x("INSERT OR IGNORE INTO ad_shown(owner,qid,at) VALUES(?,?,?)", (owner, q["id"], time.time()))      # shown with its key: never used later as a test of this student
            _save(sess["sid"], st)
        q = adaptive.get_q(st["ex"])
        return {**head, "example": {"stem": q["stem"], "options": q["options"], "answer": q["answer"], "explanation": (q.get("explanation") or "").strip()}}
    if not sess["cur"]:
        q = _pick_q(owner, skill, kp, set(st["used"]))
        if not q:
            return _kp_over(sess, st, passed=st["right"] >= 2, out_of_questions=True)
        st["used"].append(q["id"])
        _save(sess["sid"], st, cur=q["id"], cur_skill=skill)
        sess["cur"] = q["id"]
    return {**head, "question": adaptive._public(adaptive.get_q(sess["cur"]))}


def lesson_practise(owner: str, sid: str) -> dict:
    """The student has read the worked example: move to practice on that point."""
    sess = adaptive._sess(sid, _owner(owner))
    st = _state(sess)
    if sess["kind"] != "lesson" or sess["done"]:
        raise ValueError("That lesson is no longer open.")
    if st["phase"] == "example":
        st["phase"] = "practice"; st["right"] = 0; st["asked"] = 0
        _save(sid, st)
    return step(adaptive._sess(sid, sess["owner"]))


def advance(sess: dict, qid: int, ok: bool, out: dict) -> dict:
    """Called by the learning engine after it has recorded an answer inside a lesson or quiz: what comes next."""
    if sess["kind"] == "quiz":
        return {"sid": sess["sid"], "kind": "quiz"}
    st = _state(sess)
    st["asked"] += 1; st["right"] += int(ok)
    passed = st["right"] >= 2 and ok
    failed = not passed and (st["asked"] >= 5 or st["asked"] - st["right"] >= 3)
    _save(sess["sid"], st)
    sess = adaptive._sess(sess["sid"], sess["owner"])
    if passed or failed:
        return _kp_over(sess, st, passed)
    return step(sess)


def _kp_over(sess: dict, st: dict, passed: bool, out_of_questions: bool = False) -> dict:
    owner, skill, kp, now = sess["owner"], sess["skill"], st["kps"][st["i"]], time.time()
    if passed:
        store.x("INSERT INTO ad_kp(owner,skill,kp,passed,fails,last) VALUES(?,?,?,?,0,?) ON CONFLICT(owner,skill,kp) DO UPDATE SET passed=excluded.passed, last=excluded.last", (owner, skill, kp, now, now))
        st["done_kps"].append(kp); st["i"] += 1
        if st["i"] >= len(st["kps"]):
            return _end(sess, st, "passed")
        st.update(phase="example", right=0, asked=0); st.pop("ex", None)
        _save(sess["sid"], st, cur=0)
        return step(adaptive._sess(sess["sid"], owner))
    store.x("INSERT INTO ad_kp(owner,skill,kp,passed,fails,last) VALUES(?,?,?,0,1,?) ON CONFLICT(owner,skill,kp) DO UPDATE SET fails=fails+1, last=excluded.last", (owner, skill, kp, now))
    return _end(sess, st, "no_questions" if out_of_questions else "stopped")


def _end(sess: dict, st: dict, how: str) -> dict:
    owner, skill, now = sess["owner"], sess["skill"], time.time()
    sk = adaptive._skill(skill)
    right, n = sum(a["ok"] for a in sess["asked"]), len(sess["asked"])
    res = {"kind": "lesson", "topic": sk["topic"], "subject": sk["subject"], "skill": skill, "right": right, "n": n, "points_passed": st["done_kps"], "outcome": how, "stopped_at": "", "remedial": [], "next_due": 0}
    if how == "passed":
        s = adaptive._state(owner, skill)
        s["stage"] = max(1, s["stage"]); s["due"] = now + adaptive._gap(s["stage"]); s["last"] = now
        adaptive._save_state(s)
        res["next_due"] = s["due"]
        credit(owner, skill, True)
    else:
        kp = st["kps"][min(st["i"], len(st["kps"]) - 1)]
        res["stopped_at"] = kp
        fails = store.q("SELECT fails FROM ad_kp WHERE owner=? AND skill=? AND kp=?", (owner, skill, kp))
        if how == "stopped" and fails and fails[0]["fails"] >= 2:
            # stopped twice at the same point: bring back the topics this one rests on, due now
            res["outcome"] = "remedial"
            names = adaptive.tree()["skills"]
            for p in adaptive._prereqs().get(skill, []):
                if p in names:
                    ps = store.q("SELECT * FROM ad_state WHERE owner=? AND skill=? AND stage>=1", (owner, p))
                    if ps:
                        d = dict(ps[0]); d["due"] = now; adaptive._save_state(d)
                    res["remedial"].append(names[p]["topic"])
    store.x("INSERT INTO ad_log(owner,skill,subject,qid,pick,ok,secs,kind,xp,ts) VALUES(?,?,?,0,'',0,0,'bonus',?,?)", (owner, skill, sess["subject"], 20 if how == "passed" else 5, now))
    store.x("UPDATE ad_session SET done=?, summary=?, cur=0, state=? WHERE sid=?", (now, json.dumps(res), json.dumps(st), sess["sid"]))
    return {"sid": sess["sid"], "kind": "lesson", "done": res}


# ---------------------------------------------------------------- weighted links: implicit revision down, penalties up
def credit(owner: str, skill: str, passed: bool) -> None:
    now = time.time()
    if passed:
        for r in store.q("SELECT needs, weight FROM ad_prereq WHERE skill=? AND weight>0", (skill,)):
            ps = store.q("SELECT * FROM ad_state WHERE owner=? AND skill=? AND stage>=1", (owner, r["needs"]))
            if ps:
                d = dict(ps[0]); d["due"] = max(d["due"], now) + float(r["weight"]) * adaptive._gap(d["stage"]); adaptive._save_state(d)
    else:
        for r in store.q("SELECT skill, weight FROM ad_prereq WHERE needs=? AND weight>0", (skill,)):
            ps = store.q("SELECT * FROM ad_state WHERE owner=? AND skill=? AND stage>=1", (owner, r["skill"]))
            if ps and ps[0]["due"] > now:
                d = dict(ps[0]); d["due"] = now + (d["due"] - now) * (1 - float(r["weight"])); adaptive._save_state(d)


def set_weight(skill: str, needs: str, weight: float) -> None:
    w = max(0.0, min(1.0, float(weight)))
    if not store.q("SELECT 1 FROM ad_prereq WHERE skill=? AND needs=?", (skill, needs)):
        adaptive.set_prereq(skill, needs, True)
    store.x("UPDATE ad_prereq SET weight=? WHERE skill=? AND needs=?", (w, skill, needs))
    store.x("DELETE FROM ad_link_suggest WHERE skill=? AND needs=?", (skill, needs))


async def suggest_links() -> None:
    """Candidate links for the admin to accept or ignore. The weight follows the book's definition: the share of the later topic's exam
    questions that exercise the earlier topic, measured here as questions that name one of the earlier topic's main knowledge points."""
    if _sug["running"]:
        return
    _sug.update(running=True, done=0, total=0, error="")
    try:
        t = adaptive.tree()
        skills = [x for s in t["subjects"] for x in s["topics"] if len(adaptive.pool(x["key"])) >= 40]
        _sug["total"] = len(skills)
        tops, allq, size, own = {}, {}, {}, {}
        for x in skills:
            menu = teach.lesson_menu(x["key"])
            tops[x["key"]] = [m["name"] for m in menu[:5]]
            own[x["key"]] = {m["name"] for m in menu[:12]}
            allq[x["key"]] = teach._menu_cache[x["key"]][3]
            size[x["key"]] = min(len(adaptive.pool(x["key"])), 900)
            _sug["done"] += 1
            await asyncio.sleep(0)
        have = {(r["skill"], r["needs"]) for r in store.q("SELECT skill, needs FROM ad_prereq")}
        # a term that is a main point of many topics (pregnancy, infection) says nothing about which topic rests on which: only terms that
        # belong to few topics count, and never a term that is one of the later topic's own main points
        spread: dict[str, int] = {}
        for k, names in tops.items():
            for n in names:
                spread[n] = spread.get(n, 0) + 1
        rows = []
        for a in skills:
            mine = []
            for b in skills:
                if a["key"] == b["key"] or b["order"] >= a["order"] or (a["key"], b["key"]) in have:
                    continue
                terms = [n for n in tops[b["key"]] if spread[n] <= 3 and n not in own[a["key"]]]
                if not terms:
                    continue
                hit: set[int] = set()
                for name in terms:
                    hit |= allq[a["key"]].get(name, set())
                w = len(hit) / max(1, size[a["key"]])
                if w >= 0.05:
                    mine.append((a["key"], b["key"], round(min(1.0, w), 2)))
            rows += sorted(mine, key=lambda r: -r[2])[:3]            # at most three suggestions per topic, the strongest
        store.x("BEGIN"); store.x("DELETE FROM ad_link_suggest")
        for r in rows:
            store.x("INSERT OR REPLACE INTO ad_link_suggest(skill,needs,weight) VALUES(?,?,?)", r)
        store.x("COMMIT")
    except Exception as e:
        _sug["error"] = f"{e.__class__.__name__}: {e}"[:300]
        try:
            store.x("ROLLBACK")
        except Exception:
            pass
    finally:
        _sug.update(running=False, finished=time.time())


def links() -> dict:
    sk = adaptive.tree()["skills"]
    out = [{"skill": r["skill"], "needs": r["needs"], "weight": r["weight"], "topic": sk[r["skill"]]["topic"], "subject": sk[r["skill"]]["subject"], "needs_topic": sk[r["needs"]]["topic"], "needs_subject": sk[r["needs"]]["subject"]}
           for r in store.q("SELECT * FROM ad_link_suggest ORDER BY weight DESC LIMIT 60") if r["skill"] in sk and r["needs"] in sk]
    return {"suggested": out, "job": dict(_sug)}


# ---------------------------------------------------------------- the quiz
def quiz_task(owner: str) -> dict | None:
    known = store.q("SELECT COUNT(*) FROM ad_state WHERE owner=? AND stage>=1", (owner,))[0][0]
    if known < QUIZ_MIN_TOPICS:
        return None
    last = store.q("SELECT MAX(created) FROM ad_session WHERE owner=? AND kind='quiz'", (owner,))[0][0] or 0
    if time.time() - last < QUIZ_EVERY_DAYS * DAY:
        return None
    return {"kind": "quiz", "skill": "", "subject": "Mixed", "topic": "Timed quiz on everything you know", "n": QUIZ_N, "minutes": round(QUIZ_N * QUIZ_SECONDS_EACH / 60)}


def quiz_start(owner: str) -> dict:
    owner = adaptive.student(owner)["owner"]
    open_q = store.q("SELECT sid FROM ad_session WHERE owner=? AND kind='quiz' AND done=0 AND created>?", (owner, time.time() - 3600))
    if open_q:
        return _quiz_view(adaptive._sess(open_q[0]["sid"], owner))
    states = [dict(r) for r in store.q("SELECT * FROM ad_state WHERE owner=? AND stage>=1", (owner,))]
    names = adaptive.tree()["skills"]
    states = [s for s in states if s["skill"] in names and adaptive.pool(s["skill"])]
    if len(states) < QUIZ_MIN_TOPICS:
        raise ValueError("A quiz needs at least three topics you already know.")
    random.shuffle(states)
    states.sort(key=lambda s: s["last"])                    # the ones practised longest ago first
    items, skip = [], set()
    for round_ in range(3):
        for s in states:
            if len(items) >= QUIZ_N:
                break
            q = adaptive._next_q(owner, s["skill"], s["theta"], skip | _shown(owner))
            if q:
                items.append({"qid": q["id"], "skill": s["skill"]}); skip.add(q["id"])
    if len(items) < 3:
        raise ValueError("There are not enough unseen questions on your known topics for a quiz yet.")
    sid = uuid.uuid4().hex[:16]
    store.x("UPDATE ad_session SET done=? WHERE owner=? AND done=0 AND kind<>'followup'", (time.time(), owner))
    store.x("INSERT INTO ad_session(sid,owner,kind,subject,skill,total,created,state) VALUES(?,?,?,?,?,?,?,?)",
            (sid, owner, "quiz", "Mixed", "", len(items), time.time(), json.dumps({"items": items, "seconds": len(items) * QUIZ_SECONDS_EACH})))
    return _quiz_view(adaptive._sess(sid, owner))


def _quiz_view(sess: dict) -> dict:
    if sess["done"]:
        return {"sid": sess["sid"], "kind": "quiz", "done": json.loads(sess["summary"] or "{}")}
    st = _state(sess)
    return {"sid": sess["sid"], "kind": "quiz", "seconds": st["seconds"], "left": max(0, int(sess["created"] + st["seconds"] - time.time())),
            "questions": [adaptive._public(adaptive.get_q(i["qid"])) for i in st["items"]]}


def quiz_submit(owner: str, sid: str, answers: dict, secs: float = 0) -> dict:
    """Marks the whole quiz at once. Every answer is recorded the same way as any other unaided answer; each miss brings its topic back for review today."""
    owner = _owner(owner)
    sess = adaptive._sess(sid, owner)
    if sess["kind"] != "quiz":
        raise ValueError("That is not a quiz.")
    if sess["done"]:
        return {"sid": sid, "kind": "quiz", "done": json.loads(sess["summary"] or "{}")}
    st, names, now = _state(sess), adaptive.tree()["skills"], time.time()
    per = max(1.0, min(float(secs or 0), st["seconds"] + 60) / max(1, len(st["items"])))
    rows, missed = [], []
    for it in st["items"]:
        sk = names.get(it["skill"])
        if not sk:
            continue
        store.x("UPDATE ad_session SET cur=?, cur_skill=?, subject=? WHERE sid=?", (it["qid"], it["skill"], sk["subject"], sid))
        pick = str(answers.get(str(it["qid"])) or answers.get(it["qid"]) or "?")
        f = adaptive.answer(owner, sid, it["qid"], pick, per)
        q = adaptive.get_q(it["qid"])
        rows.append({"stem": q["stem"], "options": q["options"], "pick": pick[:1].upper(), "answer": f["answer"], "ok": f["ok"], "explanation": f["explanation"], "topic": sk["topic"]})
        if not f["ok"]:
            missed.append(it["skill"])
    for skill in dict.fromkeys(missed):
        ps = store.q("SELECT * FROM ad_state WHERE owner=? AND skill=?", (owner, skill))
        if ps:
            d = dict(ps[0]); d["due"] = now; adaptive._save_state(d)       # a remedial review, due today
            credit(owner, skill, False)
    right = sum(r["ok"] for r in rows)
    res = {"kind": "quiz", "right": right, "n": len(rows), "items": rows, "remedial": [names[s]["topic"] for s in dict.fromkeys(missed)], "seconds_used": int(secs or 0)}
    store.x("INSERT INTO ad_log(owner,skill,subject,qid,pick,ok,secs,kind,xp,ts) VALUES(?,?,?,0,'',0,0,'bonus',20,?)", (owner, "", "Mixed", now))
    store.x("UPDATE ad_session SET done=?, summary=?, cur=0, subject='Mixed' WHERE sid=?", (now, json.dumps(res), sid))
    return {"sid": sid, "kind": "quiz", "done": res}


def decorate(owner: str, tasks: list[dict]) -> list[dict]:
    """Adds to the day's list what this module knows: which new-topic tasks open as a lesson of knowledge points, and a quiz when one is due."""
    for k in tasks:
        if k["kind"] in ("learn", "fix") and k.get("skill"):
            try:
                pts = plan(owner, k["skill"])
            except Exception:
                pts = []
            if pts:
                k["lesson"] = True; k["points_list"] = [m["name"] for m in pts]; k["n"] = f"{len(pts)} points"; k["points"] = len(pts) * 30 + 20
    try:
        q = quiz_task(owner)
    except Exception:
        q = None
    if q:
        q["points"] = q["n"] * 10 + 20
        tasks.insert(min(len(tasks), 1), q)
    return tasks


# ---------------------------------------------------------------- routes
router = APIRouter()


def _g(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


class LessonIn(BaseModel):
    owner: str
    skill: str = ""
    sid: str = ""


class QuizIn(BaseModel):
    owner: str
    sid: str = ""
    answers: dict = {}
    secs: float = 0


class WeightIn(BaseModel):
    skill: str
    needs: str
    weight: float


@router.post("/api/path/lesson/start")
def r_lesson_start(body: LessonIn):
    return _g(lesson_start, body.owner, body.skill)


@router.post("/api/path/lesson/practise")
def r_lesson_practise(body: LessonIn):
    return _g(lesson_practise, body.owner, body.sid)


@router.post("/api/path/quiz/start")
def r_quiz_start(body: QuizIn):
    return _g(quiz_start, body.owner)


@router.post("/api/path/quiz/submit")
def r_quiz_submit(body: QuizIn):
    return _g(quiz_submit, body.owner, body.sid, body.answers, body.secs)


@router.get("/api/admin/path/links")
def r_links():
    return links()


@router.post("/api/admin/path/links/suggest")
async def r_links_suggest():
    if not _sug["running"]:
        asyncio.create_task(suggest_links())
    return {"started": True}


@router.post("/api/admin/path/weight")
def r_weight(body: WeightIn):
    return _g(set_weight, body.skill, body.needs, body.weight) or {"ok": True}
