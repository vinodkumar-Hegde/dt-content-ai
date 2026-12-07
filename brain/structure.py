"""The course map: Subject → Topic → Sub-topic, as one thing an admin can read and change.

DATA MODEL (what hangs on what)

    Subject ──< Topic ──< Sub-topic
       │          │           │
       │          │           └─ the named things within a topic: counted from exam questions, or added by a person (table cur_sub)
       │          └─ a "skill" for the learning engine, keyed "subject|topic" (syllabus table `nodes`)
       └─ a source is added FOR a subject

    Source ──< Passage / Figure          a book, lecture, YouTube lecture, transcript or picture, read into passages (kb_docs, kb_chunks)
    Passage >── Topic                    filed by meaning, only when clearly closest to one topic (kb_topic)
    Question >── Topic                   exam questions filed by their label, then by their wording (ad_label, ad_qtopic)
    Passage / Question ─ Sub-topic       tied by the sub-topic's name appearing in them (knowledge graph, or plain match for added ones)

THE CYCLE every source goes through, and which table records each step

    1 Add          kb_docs row (status queued)
    2 Process      kb_chunks: passages with page or minute, figures with labels (status reading → learning → ready)
    3 Organise     kb_topic: passage → topic;  kg_edges: the knowledge map
    4 Check        kb_edits: corrections by a person;  kb_docs.verified + who + when
    5 Train        nothing more to do for the tutor (it reads verified passages directly);
                   optional: train_runs: our own model, tuned on the question bank and measured on real exam questions
    6 Test         eval_runs / tc_evalrun: exam check and replayable test doubts;  kb_gaps: doubts the sources could not answer
    7 Students     ad_state, ad_log, tc_help …: what each student knows, every answer, every explanation given

Renaming a topic moves everything keyed to it. A subject that already has questions or sources cannot be renamed here, because 187,000
questions and every passage carry the subject's name.
"""
from __future__ import annotations

import re
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import adaptive, migrate, syllabus, teach
from .memory import store

migrate.run()
store.x("CREATE TABLE IF NOT EXISTS cur_sub(id INTEGER PRIMARY KEY AUTOINCREMENT, skill TEXT, name TEXT, origin TEXT DEFAULT 'admin', hidden INTEGER DEFAULT 0, created REAL, UNIQUE(skill, name))")
SKILL_COLS = [("ad_label", "skill"), ("ad_qtopic", "skill"), ("ad_state", "skill"), ("ad_prereq", "skill"), ("ad_prereq", "needs"), ("ad_kp", "skill"), ("ad_session", "skill"),
              ("ad_session", "cur_skill"), ("ad_log", "skill"), ("kb_topic", "skill"), ("tc_help", "skill"), ("tc_rev", "skill"), ("ad_link_suggest", "skill"), ("ad_link_suggest", "needs"),
              ("cur_sub", "skill"), ("iq_item", "skill")]


def _course() -> str:
    return "neetpg" if store.q("SELECT 1 FROM nodes WHERE course='neetpg' AND kind='topic' LIMIT 1") else "mbbs"


def _fresh(*changed: str) -> None:
    """Forget what was worked out for the topics that changed. The question lists of every other topic are kept: rebuilding all of them takes many seconds."""
    adaptive._tree_cache = None
    for k in changed:
        adaptive._pool_cache.pop(k, None); teach._menu_cache.pop(k, None)
    store.kv_set("cur_sub_rev", int(store.kv_get("cur_sub_rev", 0) or 0) + 1)


def _exists(table: str) -> bool:
    return bool(store.q("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)))


def view() -> dict:
    """Subjects and topics, with what each topic has so far. Sub-topics come with one topic at a time (see topic())."""
    c = _course()
    per = {}
    if _exists("kb_topic"):
        per = {r["skill"]: r["n"] for r in store.q("SELECT k.skill, COUNT(*) n FROM kb_topic k JOIN kb_chunks c ON c.id=k.chunk_id WHERE k.skill<>'' AND c.img='' GROUP BY k.skill")}
    subs_n = {r["skill"]: r["n"] for r in store.q("SELECT skill, COUNT(*) n FROM cur_sub WHERE hidden=0 AND origin='admin' GROUP BY skill")}
    src = {r["subject"]: r["n"] for r in store.q("SELECT subject, COUNT(*) n FROM kb_docs GROUP BY subject")}
    out = []
    for s in store.q("SELECT id, name FROM nodes WHERE course=? AND kind='subject' ORDER BY pos, id", (c,)):
        tops = []
        for t in store.q("SELECT id, name FROM nodes WHERE course=? AND kind='topic' AND parent=? ORDER BY pos, id", (c, s["id"])):
            k = adaptive._key(s["name"], t["name"])
            tops.append({"id": t["id"], "key": k, "topic": t["name"], "questions": len(adaptive.pool(k)) if k in adaptive.tree()["skills"] else 0, "passages": per.get(k, 0), "added_subtopics": subs_n.get(k, 0)})
        out.append({"id": s["id"], "subject": s["name"], "topics": tops, "sources": src.get(s["name"], 0), "questions": sum(x["questions"] for x in tops), "passages": sum(x["passages"] for x in tops)})
    return {"course": c, "subjects": out}


def topic(skill: str) -> dict:
    sk = adaptive._skill(skill)
    menu = teach.lesson_menu(skill)
    hidden = [dict(r) for r in store.q("SELECT id, name FROM cur_sub WHERE skill=? AND hidden=1", (skill,))]
    ids = {r["name"]: r["id"] for r in store.q("SELECT id, name FROM cur_sub WHERE skill=? AND hidden=0", (skill,))}
    return {"skill": skill, "topic": sk["topic"], "subject": sk["subject"],
            "subtopics": [{"name": m["name"], "asked": m["asked"], "passages": m["passages"], "origin": m.get("origin", "exam"), "id": ids.get(m["name"], 0)} for m in menu], "hidden": hidden}


def apply_subs(skill: str, out: list[dict], qids: dict, allq: dict) -> tuple[list[dict], dict]:
    """Called when a topic's sub-topic list is built: takes out the ones a person removed, and puts in the ones a person added
    (with the questions and passages that mention them by name)."""
    rows = store.q("SELECT name, origin, hidden FROM cur_sub WHERE skill=?", (skill,))
    if not rows:
        return out, qids
    gone = {r["name"] for r in rows if r["hidden"]}
    out = [m for m in out if m["name"] not in gone]
    have = {m["name"] for m in out}
    sk = adaptive._skill(skill)
    pool = adaptive.pool(skill)
    for r in rows:
        if r["hidden"] or r["name"] in have:
            continue
        name = r["name"]
        ids = set(allq.get(name, set()))
        if not ids and pool:                                # not a term the knowledge map knows: look for the words themselves in this topic's questions
            like = f"%{name.lower()}%"
            for a in range(0, min(len(pool), 3000), 500):
                part = pool[a:a + 500]
                ids |= {x[0] for x in store.q(f"SELECT id FROM questions WHERE id IN ({','.join('?' * len(part))}) AND (lower(stem) LIKE ? OR lower(options) LIKE ?)", [*part, like, like])}
        passages = store.q("SELECT COUNT(*) FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE d.verified=1 AND c.img='' AND lower(c.text) LIKE ?", (f"%{name.lower()}%",))[0][0]
        out.append({"name": name, "asked": len(ids), "passages": passages, "origin": "admin"})
        qids[name] = ids
    out.sort(key=lambda m: -m["asked"])
    return out, qids


# ---------------------------------------------------------------- changing the map
def add_subject(name: str) -> dict:
    c = _course()
    year = store.q("SELECT id FROM nodes WHERE course=? AND kind='year' ORDER BY pos DESC, id DESC LIMIT 1", (c,))
    if not year:
        raise ValueError("This course has no place to put a subject.")
    nid = syllabus.add_node(c, "subject", year[0]["id"], name)
    _fresh()
    return {"id": nid}


def add_topic(subject_id: int, name: str) -> dict:
    s = syllabus._node(subject_id)
    if s["kind"] != "subject":
        raise ValueError("Choose a subject first.")
    nid = syllabus.add_node(s["course"], "topic", subject_id, name)
    _fresh()
    return {"id": nid, "key": adaptive._key(s["name"], name.strip())}


def _rekey(old: str, new: str) -> None:
    for table, col in SKILL_COLS:
        if _exists(table):
            try:
                store.x(f"UPDATE OR IGNORE {table} SET {col}=? WHERE {col}=?", (new, old))
            except Exception:
                pass
    if store.kv_get("teach_pilot", "") == old:
        store.kv_set("teach_pilot", new)


def rename(nid: int, name: str) -> dict:
    n = syllabus._node(nid)
    name = name.strip()
    if n["kind"] == "subject":
        used = store.q("SELECT (SELECT COUNT(*) FROM questions WHERE subject=?) + (SELECT COUNT(*) FROM kb_docs WHERE subject=?) n", (n["name"], n["name"]))[0]["n"]
        if used:
            raise ValueError("This subject already has questions or sources filed under its name, so it cannot be renamed here. Add a new subject instead, or ask for the subject to be renamed across the question bank.")
        syllabus.rename_node(nid, name)
    elif n["kind"] == "topic":
        subj = syllabus._node(n["parent"])["name"]
        old, new = adaptive._key(subj, n["name"]), adaptive._key(subj, name)
        syllabus.rename_node(nid, name)
        if old != new:
            _rekey(old, new)                               # everything filed under the topic, and every student's progress on it, follows the new name
            _fresh(old, new)
    else:
        raise ValueError("That cannot be renamed here.")
    _fresh()
    return {"ok": True}


def delete(nid: int) -> dict:
    n = syllabus._node(nid)
    if n["kind"] == "topic":
        keys = [adaptive._key(syllabus._node(n["parent"])["name"], n["name"])]
    elif n["kind"] == "subject":
        if store.q("SELECT 1 FROM kb_docs WHERE subject=? LIMIT 1", (n["name"],)):
            raise ValueError("This subject has sources. Move or remove them first.")
        keys = [adaptive._key(n["name"], t["name"]) for t in store.q("SELECT name FROM nodes WHERE parent=? AND kind='topic'", (nid,))]
    else:
        raise ValueError("That cannot be removed here.")
    for k in keys:
        if store.q("SELECT 1 FROM ad_state WHERE skill=? AND n>0 LIMIT 1", (k,)):
            raise ValueError("Students have already worked on this. It cannot be removed; rename it instead.")
    syllabus.delete_node(nid)                               # refuses, with its own message, if lessons (modules) still sit under it
    for k in keys:                                          # questions and passages are not deleted: they simply become unfiled again
        store.x("UPDATE ad_label SET skill='' WHERE skill=?", (k,)); store.x("DELETE FROM ad_qtopic WHERE skill=?", (k,))
        if _exists("kb_topic"):
            store.x("UPDATE kb_topic SET skill='' WHERE skill=?", (k,))
        store.x("DELETE FROM cur_sub WHERE skill=?", (k,)); store.x("DELETE FROM ad_prereq WHERE skill=? OR needs=?", (k, k))
    _fresh(*keys)
    return {"ok": True}


def add_sub(skill: str, name: str) -> dict:
    adaptive._skill(skill)
    name = re.sub(r"\s+", " ", name).strip().lower()[:60]
    if len(name) < 3:
        raise ValueError("Give the sub-topic a name.")
    store.x("INSERT INTO cur_sub(skill,name,origin,hidden,created) VALUES(?,?,'admin',0,?) ON CONFLICT(skill,name) DO UPDATE SET hidden=0", (skill, name, time.time()))
    _fresh(skill)
    return {"ok": True}


def remove_sub(skill: str, name: str) -> dict:
    """A sub-topic a person added is deleted; one counted from the exam questions is hidden (and can be brought back)."""
    adaptive._skill(skill)
    r = store.q("SELECT id, origin FROM cur_sub WHERE skill=? AND name=?", (skill, name))
    if r and r[0]["origin"] == "admin":
        store.x("DELETE FROM cur_sub WHERE id=?", (r[0]["id"],))
    else:
        store.x("INSERT INTO cur_sub(skill,name,origin,hidden,created) VALUES(?,?,'exam',1,?) ON CONFLICT(skill,name) DO UPDATE SET hidden=1", (skill, name, time.time()))
    _fresh(skill)
    return {"ok": True}


def restore_sub(sid: int) -> dict:
    r = store.q("SELECT skill FROM cur_sub WHERE id=?", (sid,))
    store.x("DELETE FROM cur_sub WHERE id=? AND hidden=1", (sid,))
    _fresh(*(x["skill"] for x in r))
    return {"ok": True}


def _kag_running() -> bool:
    try:
        from . import kag
        st = kag.status()
        return bool(st.get("running")) and st.get("done", 0) < st.get("total", 0)
    except Exception:
        return False


# ---------------------------------------------------------------- the cycle, counted: what is at each stage right now
def cycle() -> dict:
    one = lambda sql, a=(): store.q(sql, a)[0][0]
    docs = [dict(r) for r in store.q("SELECT status, verified FROM kb_docs")]
    busy = sum(1 for d in docs if d["status"] not in ("ready", "failed"))
    ready = [d for d in docs if d["status"] == "ready"]
    run = store.q("SELECT kind, step FROM train_runs WHERE status='running' ORDER BY id DESC LIMIT 1")
    last = store.q("SELECT id, base FROM train_runs WHERE kind='train' AND status='done' ORDER BY id DESC LIMIT 1")
    tuned = base = None
    if last:
        t = store.q("SELECT result FROM train_runs WHERE kind='eval' AND status='done' AND parent=? ORDER BY id DESC LIMIT 1", (last[0]["id"],))
        b = store.q("SELECT result FROM train_runs WHERE kind='eval' AND status='done' AND parent=0 AND base=? ORDER BY id DESC LIMIT 1", (last[0]["base"],))
        import json
        tuned = json.loads(t[0]["result"]).get("accuracy") if t else None
        base = json.loads(b[0]["result"]).get("accuracy") if b else None
    t = adaptive.tree()
    topics = sum(len(s["topics"]) for s in t["subjects"])
    return {
        "map": {"subjects": len(t["subjects"]), "topics": topics, "added_subtopics": one("SELECT COUNT(*) FROM cur_sub WHERE hidden=0 AND origin='admin'")},
        "sources": {"total": len(docs), "processing": busy, "failed": sum(1 for d in docs if d["status"] == "failed"), "ready": len(ready), "verified": sum(1 for d in ready if d["verified"]),
                    "waiting": sum(1 for d in ready if not d["verified"])},
        "passages": {"total": one("SELECT COUNT(*) FROM kb_chunks WHERE img=''"), "filed": one("SELECT COUNT(*) FROM kb_topic k JOIN kb_chunks c ON c.id=k.chunk_id WHERE k.skill<>'' AND c.img=''") if _exists("kb_topic") else 0,
                     "figures": one("SELECT COUNT(*) FROM kb_chunks WHERE img<>''")},
        "questions": {"usable": one("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality=''"), "filed": sum(len(adaptive.pool(k)) for k in t["skills"]),
                      "reviewed": one("SELECT COUNT(*) FROM tc_item WHERE status='reviewed'"), "topics_ready": sum(1 for k in t["skills"] if len(adaptive.pool(k)) >= 15), "topics": topics},
        "check": {"essay_lists": one("SELECT COUNT(*) FROM tc_rubric WHERE status='draft'"), "gaps": one("SELECT COUNT(*) FROM kb_gaps WHERE status='open'"),
                  "maps": one("SELECT COUNT(*) FROM mq_map WHERE status='draft'"), "images": one("SELECT COUNT(*) FROM fig_info WHERE usable=1 AND status='draft'"), "images_ok": one("SELECT COUNT(*) FROM fig_info WHERE status='approved'"), "maps_ok": one("SELECT COUNT(*) FROM mq_map WHERE status='approved'")},
        "train": {"graph_links": one("SELECT COUNT(*) FROM kg_edges"), "graph_read": one("SELECT COUNT(*) FROM kg_done"), "graph_running": bool(_kag_running()), "running": dict(run[0]) if run else None, "base": base, "tuned": tuned},
        "test": {"reviewed_doubts": one("SELECT COUNT(*) FROM tc_eval WHERE status='reviewed'"), "exam_runs": one("SELECT COUNT(*) FROM eval_runs")},
        "students": {"n": one("SELECT COUNT(DISTINCT owner) FROM ad_log WHERE qid>0"), "week": one("SELECT COUNT(*) FROM ad_log WHERE qid>0 AND ts>?", (time.time() - 7 * 86400,))},
        "engine": engine(),
    }


def engine() -> list[dict]:
    """Everything the app holds, as the Overview lists it: one entry per kind of data, in the order it is made.
    n = how many there are, wait = how many of them a person has not checked yet, tab = the page that shows them."""
    def one(sql, a=()):
        try:
            return store.q(sql, a)[0][0] or 0
        except Exception:                               # a table that this installation does not have yet
            return 0
    g = lambda group, name, n, unit, wait, tab, waitword="to check": {"group": group, "name": name, "n": n, "unit": unit, "wait": wait, "waitword": waitword, "tab": tab}
    return [
        g("From your sources", "Sources", one("SELECT COUNT(*) FROM kb_docs"), "books, lectures and notes", one("SELECT COUNT(*) FROM kb_docs WHERE status='ready' AND verified=0"), "src-process", "to approve"),
        g("From your sources", "Text passages", one("SELECT COUNT(*) FROM kb_chunks WHERE img=''"), "each with its page or minute", 0, "src-organise"),
        g("From your sources", "Figures", one("SELECT COUNT(*) FROM kb_chunks WHERE img<>''"), "with captions and labels", 0, "figs"),
        g("From your sources", "Knowledge links", one("SELECT COUNT(*) FROM kg_edges"), "between medical terms", 0, "train"),
        g("From your sources", "Earlier course files", one("SELECT COUNT(*) FROM sources"), "added before the cycle", one("SELECT COUNT(*) FROM sources WHERE verified=0"), "memory"),
        g("Made for students", "Exam questions", one("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality=''"), "in the question bank", 0, "bank"),
        g("Made for students", "Image questions", one("SELECT COUNT(*) FROM fig_info WHERE usable=1 AND status<>'rejected'"), "figures that can be asked", one("SELECT COUNT(*) FROM fig_info WHERE usable=1 AND status='draft'"), "imagelab"),
        g("Made for students", "Maps and tables", one("SELECT COUNT(*) FROM mq_map WHERE status IN ('draft','approved')"), "mind maps, flowcharts, tables", one("SELECT COUNT(*) FROM mq_map WHERE status='draft'"), "maps"),
        g("Made for students", "Memory aids", one("SELECT COUNT(*) FROM mnemonics"), "mnemonics", one("SELECT COUNT(*) FROM mnemonics WHERE status='draft'"), "mnemonics"),
        g("Made for students", "Lessons", one("SELECT COUNT(DISTINCT subtopic_id) FROM blocks"), "written modules", one("SELECT COUNT(*) FROM subtopics WHERE status='draft' AND id IN (SELECT subtopic_id FROM blocks)"), "content", "drafts"),
        g("Made for students", "Clinical cases", one("SELECT COUNT(*) FROM cases") + one("SELECT COUNT(*) FROM sim_cases"), "for the case simulator", one("SELECT COUNT(*) FROM sim_cases WHERE status<>'published'"), "cases", "drafts"),
        g("Made for students", "Essay marking lists", one("SELECT COUNT(*) FROM tc_rubric"), "what an essay must contain", one("SELECT COUNT(*) FROM tc_rubric WHERE status='draft'"), "teach"),
        g("Pictures and models", "Diagram library", one("SELECT COUNT(*) FROM images WHERE status<>'rejected'"), "licensed diagrams", one("SELECT COUNT(*) FROM images WHERE status='unreviewed'"), "library"),
        g("Pictures and models", "3-D models", one("SELECT COUNT(*) FROM atlas_models"), "in the anatomy atlas", one("SELECT COUNT(*) FROM atlas_models WHERE status<>'published'"), "atlas", "drafts"),
        g("Pictures and models", "Movement films", one("SELECT COUNT(*) FROM motion_items"), "anatomy in motion", one("SELECT COUNT(*) FROM motion_items WHERE status<>'published'"), "motion"),
    ]


# ---------------------------------------------------------------- routes
router = APIRouter()


def _g(fn, *a):
    try:
        return fn(*a)
    except ValueError as e:
        raise HTTPException(400, str(e))


class NameIn(BaseModel):
    name: str
    subject_id: int = 0
    skill: str = ""


@router.get("/api/admin/structure")
def r_view():
    return view()


@router.get("/api/admin/structure/cycle")
def r_cycle():
    return cycle()


@router.get("/api/admin/structure/topic")
def r_topic(skill: str):
    return _g(topic, skill)


@router.post("/api/admin/structure/subject")
def r_add_subject(body: NameIn):
    return _g(add_subject, body.name)


@router.post("/api/admin/structure/topic")
def r_add_topic(body: NameIn):
    return _g(add_topic, body.subject_id, body.name)


@router.put("/api/admin/structure/node/{nid}")
def r_rename(nid: int, body: NameIn):
    return _g(rename, nid, body.name)


@router.delete("/api/admin/structure/node/{nid}")
def r_delete(nid: int):
    return _g(delete, nid)


@router.post("/api/admin/structure/sub")
def r_add_sub(body: NameIn):
    return _g(add_sub, body.skill, body.name)


@router.post("/api/admin/structure/sub/remove")
def r_remove_sub(body: NameIn):
    return _g(remove_sub, body.skill, body.name)


@router.post("/api/admin/structure/sub/{sid}/restore")
def r_restore_sub(sid: int):
    return _g(restore_sub, sid)
