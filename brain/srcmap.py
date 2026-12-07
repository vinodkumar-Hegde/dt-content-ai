"""Sources seen the way the course is organised: Subject → Topic → Sub-topic, and sources added from a web address.

Filing: every passage of every source is placed under the syllabus topic it is closest to in meaning (the same embeddings that search uses),
so the admin can see, topic by topic, what the tutor actually has to teach from. A passage that is not clearly about any topic is left unfiled.
Sub-topics are the named things a topic's exam questions ask about most (see teach.lesson_menu).

YouTube: a lecture is added by its address. With the free tool yt-dlp installed, the app fetches the video's own captions (or, if it has none,
its sound, which is then transcribed here). Without it, the admin pastes or uploads the transcript and the address is kept with it.
"""
from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import re
import shutil
import sys
import time
import uuid
from pathlib import Path

import numpy as np
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import adaptive, kb, llm, migrate, teach
from .config import MEMORY
from .memory import store

migrate.run()
FLOOR = 0.5          # book passages are not exam questions: on a hand check, filing was reliable only where the winning topic led by half or more, so that is required on top of the self-test
_job = {"running": False, "done": 0, "total": 0, "error": "", "finished": 0.0, "step": ""}


# ---------------------------------------------------------------- filing passages under topics
async def _exemplars(skills: list[dict], per: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """What each topic looks like, learnt from exam questions already filed under it (up to 40 per topic). Kept on disk: it is slow to build."""
    import random
    stamp = hashlib.md5("|".join(f"{x['key']}:{len(adaptive.pool(x['key']))}" for x in skills).encode()).hexdigest()
    path = MEMORY / "topic_exemplars.npz"
    if path.exists():
        z = np.load(path, allow_pickle=False)
        if str(z["stamp"]) == stamp:
            return z["vecs"], z["own"]
    rng = random.Random(5)
    ids, own = [], []
    for j, x in enumerate(skills):
        pool = adaptive.pool(x["key"])
        for i in rng.sample(pool, min(per, len(pool))):
            ids.append(i); own.append(j)
    vecs = []
    for a in range(0, len(ids), 256):
        part = ids[a:a + 256]
        rows = {r["id"]: r for r in store.q(f"SELECT id, stem, options, answer FROM questions WHERE id IN ({','.join('?' * len(part))})", part)}
        vecs.append(await llm.embed([adaptive._qtext(rows[i]) for i in part]))
        _job["step"] = f"Learning what each topic looks like from its exam questions: {min(len(ids), a + 256)} of {len(ids)}"
        await asyncio.sleep(0)
    v, o = np.vstack(vecs), np.asarray(own)
    np.savez(path, vecs=v, own=o, stamp=stamp)
    return v, o


async def build_topic_map(redo: bool = False) -> None:
    """File each passage under the topic whose exam questions it most resembles. The method first tests itself on questions whose topic is
    known and files a passage only above the margin at which that test was right 9 times in 10; the rest stay unfiled."""
    if _job["running"]:
        return
    _job.update(running=True, done=0, total=0, error="", step="")
    try:
        t = adaptive.tree(True)
        skills = [x for s in t["subjects"] for x in s["topics"]]
        vecs, own = await _exemplars(skills)
        subj_of = np.asarray([i for i, s0 in enumerate(t["subjects"]) for _ in s0["topics"]])       # which subject each topic belongs to
        names = [s0["subject"] for s0 in t["subjects"]]
        rng = np.random.default_rng(3)
        report, bars = {}, {}
        for si, name in enumerate(names):
            # one subject at a time: telling a subject's own topics apart is a far easier (and more reliable) job than telling all 316 apart
            mine = subj_of[own] == si
            if mine.sum() < 80 or len(set(own[mine].tolist())) < 2:
                report[name] = {"tested": 0, "note": "Too few filed questions in this subject to learn its topics from."}
                continue
            v, o = vecs[mine], own[mine]
            test = rng.random(len(o)) < 0.2
            best, lead = adaptive._vote(v[test], v[~test], o[~test], len(skills), k=10)
            hit = best == o[test]
            bar = None
            for cut in [x / 100 for x in range(0, 92, 2)]:
                m = lead >= cut
                if m.sum() >= 20 and hit[m].mean() >= 0.90:
                    bar = cut; break
            report[name] = {"tested": int(test.sum()), "plain": round(float(hit.mean()), 3), "bar": bar, "kept": round(float((lead >= bar).mean()), 3) if bar is not None else 0.0,
                            "precision": round(float(hit[lead >= bar].mean()), 3) if bar is not None else None}
            if bar is not None:
                bars[name] = (bar, v, o)
        store.kv_set("srcmap_selftest", {"subjects": report, "when": time.time()})
        if redo:
            store.x("DELETE FROM kb_topic")
        docs = [dict(r) for r in store.q("SELECT id, subject FROM kb_docs WHERE status='ready'")]
        _job["total"] = len(docs)
        for d in docs:
            _job["step"] = "Filing passages"
            rows = store.q("SELECT c.id, c.emb FROM kb_chunks c WHERE c.doc_id=? AND c.emb IS NOT NULL AND c.id NOT IN (SELECT chunk_id FROM kb_topic)", (d["id"],))
            got = bars.get(d["subject"])
            for a in range(0, len(rows), 512):
                part = rows[a:a + 512]
                store.x("BEGIN")
                if got:
                    bar, v, o = got
                    m = np.vstack([np.frombuffer(r["emb"], dtype=np.float32) for r in part])
                    m = m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-9)
                    b2, l2 = adaptive._vote(m, v, o, len(skills), k=10)
                    for r, j, l in zip(part, b2, l2):
                        store.x("INSERT OR REPLACE INTO kb_topic(chunk_id,doc_id,skill,sim) VALUES(?,?,?,?)", (r["id"], d["id"], skills[int(j)]["key"] if l >= max(bar, FLOOR) else "", round(float(l), 3)))
                else:
                    for r in part:                                   # recorded as looked at, so it is not tried again on every visit
                        store.x("INSERT OR REPLACE INTO kb_topic(chunk_id,doc_id,skill,sim) VALUES(?,?,'',0)", (r["id"], d["id"]))
                store.x("COMMIT")
                await asyncio.sleep(0)
            _job["done"] += 1
        store.x("DELETE FROM kb_topic WHERE chunk_id NOT IN (SELECT id FROM kb_chunks)")
    except Exception as e:
        _job["error"] = f"{e.__class__.__name__}: {e}"[:300]
        try:
            store.x("ROLLBACK")
        except Exception:
            pass
    finally:
        _job.update(running=False, finished=time.time())


def tree() -> dict:
    """Subject → Topic, with what each topic has: passages and figures from verified and unverified sources, and exam questions."""
    t = adaptive.tree()
    per = {r["skill"]: dict(r) for r in store.q(
        "SELECT k.skill, SUM(c.img='') passages, SUM(c.img<>'') figures, SUM(c.img='' AND d.verified=1) verified, COUNT(DISTINCT k.doc_id) sources "
        "FROM kb_topic k JOIN kb_chunks c ON c.id=k.chunk_id JOIN kb_docs d ON d.id=k.doc_id WHERE k.skill<>'' GROUP BY k.skill")}
    rev = {}
    subjects = []
    for s in t["subjects"]:
        tops = []
        for x in s["topics"]:
            p = per.get(x["key"], {})
            tops.append({"key": x["key"], "topic": x["topic"], "passages": p.get("passages") or 0, "verified": p.get("verified") or 0, "figures": p.get("figures") or 0,
                         "sources": p.get("sources") or 0, "questions": len(adaptive.pool(x["key"]))})
        subjects.append({"subject": s["subject"], "topics": tops, "passages": sum(x["passages"] for x in tops), "figures": sum(x["figures"] for x in tops),
                         "questions": sum(x["questions"] for x in tops), "with_material": sum(1 for x in tops if x["passages"]), "n": len(tops)})
    one = lambda sql: store.q(sql)[0][0]
    files = []
    for d in store.q("SELECT id, subject, name, kind, status, step, progress, error, chunks, verified, verified_by, url, title, added FROM kb_docs ORDER BY id DESC"):
        d = dict(d)
        d["filed"] = one(f"SELECT COUNT(*) FROM kb_topic WHERE doc_id={int(d['id'])} AND skill<>''")
        d["topics"] = one(f"SELECT COUNT(DISTINCT skill) FROM kb_topic WHERE doc_id={int(d['id'])} AND skill<>''")
        d["stages"] = _stages(d, d["filed"], d["topics"])
        files.append(d)
    from . import autopilot
    return {"subjects": subjects, "files": files, "job": dict(_job), "auto": autopilot.status(),
            "totals": {"passages": one("SELECT COUNT(*) FROM kb_chunks WHERE img=''"), "filed": one("SELECT COUNT(*) FROM kb_topic k JOIN kb_chunks c ON c.id=k.chunk_id WHERE k.skill<>'' AND c.img=''"),
                       "figures": one("SELECT COUNT(*) FROM kb_chunks WHERE img<>''"), "mapped": one("SELECT COUNT(*) FROM kb_topic")},
            "youtube": {"direct": _ytdlp() is not None}, "selftest": store.kv_get("srcmap_selftest", None)}


def topic(skill: str) -> dict:
    """One topic opened: its sub-topics, which sources feed it, and passages to read."""
    sk = adaptive._skill(skill)
    subs = teach.lesson_menu(skill)
    by = [dict(r) for r in store.q(
        "SELECT d.id, d.name, d.kind, d.verified, d.verified_by, d.url, SUM(c.img='') passages, SUM(c.img<>'') figures FROM kb_topic k JOIN kb_chunks c ON c.id=k.chunk_id "
        "JOIN kb_docs d ON d.id=k.doc_id WHERE k.skill=? GROUP BY d.id ORDER BY passages DESC", (skill,))]
    sample = [dict(r) for r in store.q(
        "SELECT c.id, c.loc, substr(c.text,1,360) text, d.name doc, d.verified, k.sim FROM kb_topic k JOIN kb_chunks c ON c.id=k.chunk_id JOIN kb_docs d ON d.id=k.doc_id "
        "WHERE k.skill=? AND c.img='' ORDER BY k.sim DESC LIMIT 6", (skill,))]
    return {"skill": skill, "topic": sk["topic"], "subject": sk["subject"], "subtopics": subs, "sources": by, "passages": sample, "questions": len(adaptive.pool(skill))}


def subtopic(skill: str, name: str) -> dict:
    """One sub-topic opened: the passages the knowledge map ties to it, and the questions that ask about it."""
    adaptive._skill(skill)
    menu = teach.lesson_menu(skill)
    if name not in {m["name"] for m in menu}:
        raise ValueError("That sub-topic is not on this topic's list.")
    from . import kag
    ent = kag.entities(name)
    nid = ent[0][0] if ent else 0
    ps = [dict(r) for r in store.q(
        "SELECT DISTINCT c.id, c.loc, substr(c.text,1,360) text, d.name doc, d.verified FROM kg_edges e JOIN kb_chunks c ON c.id=e.chunk_id JOIN kb_docs d ON d.id=c.doc_id "
        "WHERE (e.src=? OR e.dst=?) AND c.img='' ORDER BY (lower(c.text) LIKE ?) DESC, d.verified DESC, c.id LIMIT 6", (nid, nid, f"%{name.lower()}%"))] if nid else []   # passages that name it come first
    qids = sorted(teach._menu_cache[skill][2].get(name, set()))[:5]
    qs = [{"id": q["id"], "stem": q["stem"][:220]} for q in (adaptive.get_q(i) for i in qids) if q]
    return {"name": name, "passages": ps, "questions": qs, "asked": next(m["asked"] for m in menu if m["name"] == name)}


# ---------------------------------------------------------------- one source: where it has got to, and its content, which a person can correct
def _stages(d: dict, filed: int, topics: int) -> list[dict]:
    """The steps every source goes through, with where this one is. Shown to the admin as a line of ticks."""
    st, kind = d["status"], d["kind"]
    reading = {"pdf": "Reading the pages", "video": "Listening to the lecture and writing down what is said", "transcript": "Reading the transcript",
               "image": "Reading the labels in the picture", "album": "Reading the pictures", "text": "Reading the notes"}.get(kind, "Reading")
    failed = st == "failed"
    ready = st == "ready"
    pics = []
    if kind == "pdf":                                   # a book's figures are found and labelled after its text, and can take an hour for a large book
        job = kb.pic_jobs.get(d["id"]) or {}
        n = store.q("SELECT COUNT(*) n FROM kb_chunks WHERE doc_id=? AND img<>''", (d["id"],))[0]["n"]
        if job and not job.get("finished"):
            note = job.get("step") or "Finding the pictures"
            if job.get("total"):
                note = f"Reading the labels: {job.get('done', 0)} of {job['total']} pictures"
            pics = [{"name": "Pictures", "state": "now", "note": note + ". The text can already be used."}]
        elif job.get("error"):
            pics = [{"name": "Pictures", "state": "failed", "note": "Could not read the pictures: " + job["error"]}]
        elif ready:
            pics = [{"name": "Pictures", "state": "done", "note": f"{n} figures with their captions and labels" if n else "No figure with a caption or readable labels was found"}]
        else:
            pics = [{"name": "Pictures", "state": "todo", "note": "Found and labelled after the text is read"}]
    return [
        {"name": "Added", "state": "done", "note": "The file or address was received."},
        {"name": "Read", "state": "failed" if failed else "done" if ready else "now", "note": d["error"] if failed else (f"{d['chunks']} passages" if ready else f"{reading}: {d.get('step') or st} ({round((d.get('progress') or 0) * 100)}%)")},
    ] + pics + [
        {"name": "Filed under topics", "state": "todo" if not ready else "done" if filed else "now" if _job["running"] else "done", "note": (f"{filed} passages in {topics} topics; the rest are searched but not shown under a topic" if ready else "Happens by itself after reading")},
        {"name": "Checked by a person", "state": "todo" if not ready else "done" if d["verified"] else "now", "note": (f"Verified by {d['verified_by']}" if d["verified"] else "Waiting for you: read some passages, correct what is wrong, then verify")},
        {"name": "Students can learn from it", "state": "done" if (ready and d["verified"]) else "todo", "note": "The tutor answers from it and shows its page or minute" if (ready and d["verified"]) else "Only after it is verified"},
    ]


def review(d: dict, filed: int, topics: int) -> list[dict]:
    """What the app made out of one source, step by step in the order it happened, for the admin to look over before approving.
    Each step: its name, state (done / now / todo / failed), the main number, one plain line, and the page that shows the detail."""
    did, ready, failed = d["id"], d["status"] == "ready", d["status"] == "failed"
    n = lambda sql: store.q(sql, (did,))[0][0] or 0
    text = n("SELECT COUNT(*) FROM kb_chunks WHERE doc_id=? AND img=''")
    figs = n("SELECT COUNT(*) FROM kb_chunks WHERE doc_id=? AND img<>''")
    rp = kb.repeats(did)
    measured = store.kv_get(f"repeats:{did}") is not None
    rep = rp["exact"] + rp["near"]
    job = kb.pic_jobs.get(did) or {}
    pics_now = bool(job) and not job.get("finished")
    links = n("SELECT COUNT(*) FROM kg_edges WHERE doc_id=?")
    linked = n("SELECT COUNT(*) FROM kg_done k JOIN kb_chunks c ON c.id=k.chunk_id WHERE c.doc_id=?")
    seen = n("SELECT COUNT(*) FROM fig_info WHERE doc_id=? AND kind<>''")
    ask = n("SELECT COUNT(*) FROM fig_info WHERE doc_id=? AND usable=1 AND status<>'rejected'")
    maps = store.q("SELECT COUNT(*) FROM mq_map WHERE status IN ('draft','approved') AND skill IN (SELECT DISTINCT skill FROM kb_topic WHERE doc_id=? AND skill<>'')", (did,))[0][0]
    maps_ok = store.q("SELECT COUNT(*) FROM mq_map WHERE status='approved' AND skill IN (SELECT DISTINCT skill FROM kb_topic WHERE doc_id=? AND skill<>'')", (did,))[0][0]
    st = lambda done, now=False: "failed" if failed else "done" if done else "now" if now else "todo"
    src = ", ".join(f"{k.replace('_', ' ')[:28]} ({v})" for k, v in list(rp["from"].items())[:2])
    out = [
        {"key": "text", "name": "Text", "state": st(ready, not failed), "big": f"{text:,}", "unit": "passages",
         "note": (d.get("error") if failed else (f"Read from {d.get('units') or 0:,} pages" if d["kind"] == "pdf" else f"Written down from {round((d.get('units') or 0) / 60)} minutes of lecture" if d["kind"] in ("video", "transcript") else "Read") + (f", {d['ocr']} scanned pages by OCR" if d.get("ocr") else "") + ". Read some below and correct what is wrong.") if (ready or failed) else (d.get("step") or "Being read"), "go": ""},
        {"key": "repeats", "name": "Repeats left out", "state": st(ready), "big": f"{rep + rp['figures']:,}", "unit": "already in this subject",
         "note": (f"{rp['exact']:,} identical and {rp['near']:,} near-identical passages" + (f", {rp['figures']:,} pictures" if rp["figures"] else "") + " were already in " + (src or "this subject's other sources") + ", so the first copy was kept.") if rep + rp["figures"] else
                 ("Nothing in this source repeats what the subject already had." if ready and measured else "Identical passages were left out when it was read. It was read before near-identical ones were also checked." if ready else "Checked against the subject's other sources while reading."), "go": ""},
        {"key": "model", "name": "Data model", "state": st(ready and filed and not _job["running"], ready), "big": f"{filed:,}", "unit": f"passages in {topics} topics",
         "note": f"{links:,} links between medical terms from {linked:,} of {text:,} passages" + (" so far; this carries on in the background." if linked < text else "."), "go": "src-organise"},
    ]
    if d["kind"] in ("pdf", "image", "album"):
        out.append({"key": "pictures", "name": "Pictures", "state": "failed" if job.get("error") else st(ready and not pics_now, pics_now), "big": f"{figs:,}", "unit": "figures with captions or labels",
                    "note": job.get("error") or (f"Reading the labels: {job.get('done', 0)} of {job.get('total', 0)}" if pics_now and job.get("total") else job.get("step", "") if pics_now else "Each keeps the book's own caption and the labels printed on it."), "go": "figs"})
        out.append({"key": "images", "name": "Image analysis", "state": st(ready and figs and seen >= figs, ready and figs > seen), "big": f"{ask:,}", "unit": "can be asked as image questions",
                    "note": f"{seen:,} of {figs:,} figures read by the image analyser" + ("." if seen >= figs else "; the rest follow by themselves."), "go": "imagelab"})
    out.append({"key": "maps", "name": "Maps and tables", "state": st(ready and maps, ready and bool(d["verified"]) and not maps), "big": f"{maps:,}", "unit": "on this source's topics",
                "note": (f"{maps_ok:,} approved, {maps - maps_ok:,} waiting for a reader." if maps else "Built by themselves once the source is approved." if not d["verified"] else "Being prepared in the background."), "go": "maps"})
    out.append({"key": "approve", "name": "Your approval", "state": "done" if d["verified"] else "now" if ready else "todo", "big": "✓" if d["verified"] else "–", "unit": "approved" if d["verified"] else "not approved yet",
                "note": f"Approved by {d['verified_by']}. Students learn from it." if d["verified"] else "Until you approve, students get nothing from this source.", "go": ""})
    return out


def doc(doc_id: int, offset: int = 0, q: str = "", n: int = 4) -> dict:
    r = store.q("SELECT * FROM kb_docs WHERE id=?", (doc_id,))
    if not r:
        raise LookupError("That source was not found. It may have been removed.")
    d = dict(r[0]); d.pop("path", None); d.pop("sha", None)
    filed = store.q("SELECT COUNT(*) FROM kb_topic WHERE doc_id=? AND skill<>''", (doc_id,))[0][0]
    topics = store.q("SELECT COUNT(DISTINCT skill) FROM kb_topic WHERE doc_id=? AND skill<>''", (doc_id,))[0][0]
    where, args = "c.doc_id=? AND c.img=''", [doc_id]
    if q.strip():
        where += " AND lower(c.text) LIKE ?"; args.append(f"%{q.strip().lower()}%")
    total = store.q(f"SELECT COUNT(*) FROM kb_chunks c WHERE {where}", args)[0][0]
    names = adaptive.tree()["skills"]
    rows = []
    for c in store.q(f"SELECT c.id, c.loc, c.text, c.raw, COALESCE(k.skill,'') skill FROM kb_chunks c LEFT JOIN kb_topic k ON k.chunk_id=c.id WHERE {where} ORDER BY c.loc_n, c.id LIMIT ? OFFSET ?", (*args, n, max(0, offset))):
        rows.append({"id": c["id"], "loc": c["loc"], "text": c["text"], "edited": bool(c["raw"]) and c["raw"] != c["text"], "topic": names.get(c["skill"], {}).get("topic", "")})
    return {"doc": d, "stages": _stages(d, filed, topics), "review": review(d, filed, topics), "passages": rows, "total": total, "offset": offset, "n": n,
            "figures": store.q("SELECT COUNT(*) FROM kb_chunks WHERE doc_id=? AND img<>''", (doc_id,))[0][0], "subjects": [x["subject"] for x in adaptive.tree()["subjects"]]}


def _touch(subject: str) -> None:
    """Everything worked out before an edit is out of date: search tables for the subject, and stored answers."""
    kb._cache.pop(subject, None)
    store.kv_set("kb_edit_rev", int(store.kv_get("kb_edit_rev", 0) or 0) + 1)


class PassageIn(BaseModel):
    text: str
    by: str = ""


async def passage_edit(chunk_id: int, b: PassageIn) -> dict:
    r = store.q("SELECT c.id, c.doc_id, c.subject, c.loc, c.text, c.raw, c.head FROM kb_chunks c WHERE c.id=? AND c.img=''", (chunk_id,))
    if not r:
        raise LookupError("That passage was not found.")
    text = b.text.strip()
    if len(text) < 20:
        raise ValueError("A passage needs at least a sentence. To take it out altogether, delete it.")
    c = r[0]
    if text == c["text"]:
        return {"ok": True, "changed": False}
    vec = (await llm.embed([f"{c['head']}. {text}" if c["head"] and c["head"] != "from speech" else text]))[0]       # so search finds it by its new words
    store.x("UPDATE kb_chunks SET text=?, emb=?, raw=? WHERE id=?", (text, np.asarray(vec, dtype=np.float32).tobytes(), c["raw"] or c["text"], chunk_id))
    store.x("INSERT INTO kb_edits(doc_id,loc,heard,correct) VALUES(?,?,?,?)", (c["doc_id"], c["loc"], c["text"][:2000], text[:2000]))
    store.x("DELETE FROM kb_topic WHERE chunk_id=?", (chunk_id,))                      # it is filed again from its new wording
    store.x("DELETE FROM kg_edges WHERE chunk_id=?", (chunk_id,)); store.x("DELETE FROM kg_done WHERE chunk_id=?", (chunk_id,))
    _touch(c["subject"])
    return {"ok": True, "changed": True}


def passage_delete(chunk_id: int) -> dict:
    r = store.q("SELECT doc_id, subject FROM kb_chunks WHERE id=?", (chunk_id,))
    if not r:
        raise LookupError("That passage was not found.")
    store.x("DELETE FROM kb_chunks WHERE id=?", (chunk_id,)); store.x("DELETE FROM kb_topic WHERE chunk_id=?", (chunk_id,))
    store.x("DELETE FROM kg_edges WHERE chunk_id=?", (chunk_id,)); store.x("DELETE FROM kg_done WHERE chunk_id=?", (chunk_id,))
    store.x("UPDATE kb_docs SET chunks=(SELECT COUNT(*) FROM kb_chunks WHERE doc_id=? AND img='') WHERE id=?", (r[0]["doc_id"], r[0]["doc_id"]))
    _touch(r[0]["subject"])
    return {"ok": True}


class DocIn(BaseModel):
    name: str | None = None
    subject: str | None = None


def doc_update(doc_id: int, b: DocIn) -> dict:
    r = store.q("SELECT subject FROM kb_docs WHERE id=?", (doc_id,))
    if not r:
        raise LookupError("That source was not found.")
    if b.name is not None and b.name.strip():
        store.x("UPDATE kb_docs SET name=?, title=? WHERE id=?", (b.name.strip()[:160], b.name.strip()[:160], doc_id))
    if b.subject is not None and b.subject != r[0]["subject"]:
        if b.subject not in {x["subject"] for x in adaptive.tree()["subjects"]}:
            raise ValueError("Choose a subject from the course.")
        store.x("UPDATE kb_docs SET subject=? WHERE id=?", (b.subject, doc_id)); store.x("UPDATE kb_chunks SET subject=? WHERE doc_id=?", (b.subject, doc_id))
        store.x("UPDATE kg_edges SET subject=? WHERE doc_id=?", (b.subject, doc_id))
        store.x("DELETE FROM kb_topic WHERE doc_id=?", (doc_id,))                       # its passages are filed again under the new subject's topics
        _touch(r[0]["subject"]); _touch(b.subject)
    return {"ok": True}


async def doc_retry(doc_id: int) -> dict:
    r = store.q("SELECT status, path, url FROM kb_docs WHERE id=?", (doc_id,))
    if not r:
        raise LookupError("That source was not found.")
    if r[0]["status"] != "failed":
        raise ValueError("Only a source that failed can be read again.")
    if not r[0]["path"]:
        raise ValueError("Nothing was downloaded for this source. Remove it and add it again, with the transcript pasted.")
    store.x("DELETE FROM kb_chunks WHERE doc_id=?", (doc_id,))
    kb._set(doc_id, status="queued", progress=0, step="Reading again", error="")
    asyncio.create_task(_ingest_then_file(doc_id))
    return {"ok": True}


# ---------------------------------------------------------------- a source from a web address
_YT = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|live/|shorts/|embed/)|youtu\.be/)([A-Za-z0-9_-]{11})")


def _ytdlp() -> list[str] | None:
    if shutil.which("yt-dlp"):
        return ["yt-dlp"]
    if importlib.util.find_spec("yt_dlp"):
        return [sys.executable, "-m", "yt_dlp"]
    return None


class UrlIn(BaseModel):
    url: str
    subject: str
    title: str = ""
    transcript: str = ""          # pasted by the admin; when empty the app fetches the captions itself (needs yt-dlp)


async def add_url(b: UrlIn) -> dict:
    subject = b.subject.strip()
    m = _YT.search(b.url.strip())
    if not subject:
        raise ValueError("Choose the subject this lecture belongs to.")
    if not m:
        raise ValueError("That is not a YouTube video address. It should look like https://www.youtube.com/watch?v=… or https://youtu.be/…")
    vid = m.group(1)
    url = f"https://www.youtube.com/watch?v={vid}"
    if store.q("SELECT 1 FROM kb_docs WHERE url=?", (url,)):
        raise ValueError("That video is already added.")
    title = (b.title.strip() or f"YouTube lecture {vid}")[:120]
    text = b.transcript.strip()
    if text:
        if len(text) < 200:
            raise ValueError("That transcript is too short to learn from.")
        return {"id": _register_text(subject, title, url, text, "txt"), "how": "transcript you pasted"}
    tool = _ytdlp()
    if not tool:
        raise LookupError("To read a YouTube lecture straight from its address, the free tool yt-dlp must be installed on this computer once "
                          "(in a terminal: brew install yt-dlp). Until then, open the video, choose “Show transcript”, copy it, and paste it in the box below.")
    doc = store.x("INSERT INTO kb_docs(subject,name,kind,path,bytes,added,sha,status,step,url,title) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                  (subject, title, "transcript", "", 0, time.time(), "", "reading", "Fetching the lecture from YouTube", url, title)).lastrowid
    asyncio.create_task(_fetch(doc, tool, url, vid, title == f"YouTube lecture {vid}"))
    return {"id": doc, "how": "fetching from YouTube"}


def _register_text(subject: str, title: str, url: str, text: str, ext: str) -> int:
    dest = kb.DIR / f"{uuid.uuid4().hex[:10]}_youtube.{ext}"
    dest.write_text(text)
    doc = kb.register(subject, f"{title}.{ext}", str(dest), len(text.encode()), hashlib.sha256(text.encode()).hexdigest())
    store.x("UPDATE kb_docs SET url=?, title=? WHERE id=?", (url, title, doc))
    asyncio.create_task(_ingest_then_file(doc))
    return doc


async def _ingest_then_file(doc: int) -> None:
    await kb.ingest(doc)
    await build_topic_map()


async def _run(cmd: list[str], timeout: int = 900) -> tuple[int, str]:
    p = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        out, _ = await asyncio.wait_for(p.communicate(), timeout)
    except asyncio.TimeoutError:
        p.kill()
        return 1, "timed out"
    return p.returncode or 0, out.decode(errors="replace")


async def _fetch(doc: int, tool: list[str], url: str, vid: str, need_title: bool) -> None:
    """Captions first (quick, and written by the uploader or by YouTube); the sound only when there are no captions."""
    work = kb.DIR / f"yt_{vid}_{uuid.uuid4().hex[:6]}"
    work.mkdir(parents=True, exist_ok=True)
    try:
        if need_title:
            code, out = await _run([*tool, "--no-playlist", "--skip-download", "--print", "title", url], 120)
            title = out.strip().splitlines()[-1][:120] if code == 0 and out.strip() else ""
            if title:
                store.x("UPDATE kb_docs SET name=?, title=? WHERE id=?", (title, title, doc))
        code, out = await _run([*tool, "--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", "en.*,hi.*", "--sub-format", "vtt", "-o", str(work / "cap.%(ext)s"), url], 300)
        subs = sorted(work.glob("cap*.vtt"), key=lambda p: (".en" not in p.name, p.name))
        if subs:
            dest = kb.DIR / f"{uuid.uuid4().hex[:10]}_youtube.vtt"
            shutil.copyfile(subs[0], dest)
            store.x("UPDATE kb_docs SET path=?, kind='transcript', bytes=?, step='Reading the captions' WHERE id=?", (str(dest), dest.stat().st_size, doc))
        else:
            kb._set(doc, step="No captions on this video: fetching the sound to transcribe it here")
            code, out = await _run([*tool, "--no-playlist", "-f", "bestaudio[ext=m4a]/bestaudio", "-o", str(work / "audio.%(ext)s"), url], 1800)
            audio = next(iter(sorted(work.glob("audio.*"))), None)
            if not audio:
                raise ValueError("YouTube did not give captions or sound for this video: " + (out.strip().splitlines()[-1][:160] if out.strip() else "no reason given"))
            dest = kb.DIR / f"{uuid.uuid4().hex[:10]}_youtube{audio.suffix}"
            shutil.move(str(audio), dest)
            store.x("UPDATE kb_docs SET path=?, kind='video', bytes=? WHERE id=?", (str(dest), dest.stat().st_size, doc))
        await _ingest_then_file(doc)
    except Exception as e:
        kb._set(doc, status="failed", error=f"{e}"[:300])
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- routes
router = APIRouter()


def _g(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise HTTPException(404 if "not found" in str(e) else 409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/admin/sources/tree")
async def r_tree():
    # a source added since the last filing (by upload or by address) is filed now, without anyone having to ask
    if not _job["running"] and store.q("SELECT 1 FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE d.status='ready' AND c.emb IS NOT NULL AND c.id NOT IN (SELECT chunk_id FROM kb_topic) LIMIT 1"):
        asyncio.create_task(build_topic_map())
    return await asyncio.to_thread(tree)


@router.get("/api/admin/sources/topic")
def r_topic(skill: str):
    return _g(topic, skill)


@router.get("/api/admin/sources/subtopic")
def r_subtopic(skill: str, name: str):
    return _g(subtopic, skill, name)


@router.get("/api/admin/sources/doc/{doc_id}")
def r_doc(doc_id: int, offset: int = 0, q: str = ""):
    return _g(doc, doc_id, offset, q)


@router.post("/api/admin/sources/doc/{doc_id}")
def r_doc_update(doc_id: int, body: DocIn):
    return _g(doc_update, doc_id, body)


@router.post("/api/admin/sources/doc/{doc_id}/retry")
async def r_doc_retry(doc_id: int):
    try:
        return await doc_retry(doc_id)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/admin/sources/passage/{chunk_id}")
async def r_passage_edit(chunk_id: int, body: PassageIn):
    try:
        return await passage_edit(chunk_id, body)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(503, f"The change could not be saved because the search model did not answer: {e}")


@router.delete("/api/admin/sources/passage/{chunk_id}")
def r_passage_delete(chunk_id: int):
    return _g(passage_delete, chunk_id)


@router.post("/api/admin/sources/file-topics")
async def r_build(redo: bool = False):
    if not _job["running"]:
        asyncio.create_task(build_topic_map(redo))
    return {"started": True}


@router.post("/api/admin/sources/url")
async def r_url(body: UrlIn):
    try:
        return await add_url(body)
    except LookupError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
