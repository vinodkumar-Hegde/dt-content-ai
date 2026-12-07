"""Everything a source needs after it is added, done by the app itself.

The admin adds a source and verifies it. Nothing else is theirs to press. Every two minutes this module looks at what is missing and starts it:

  1. a source left half-read (the app was stopped)         → read it again                    (also done at start-up)
  2. a book whose figures are not yet found and labelled   → find and label them, resuming where it stopped
  3. passages not yet filed under a topic                  → file them
  4. exam questions added since the last sort              → file them under topics
  5. a topic of a verified book with no map or table yet   → build a first few (they wait for review as drafts)
  6. a figure the image analyser has not read              → analyse it (kind, region, visible features, the book's description)

The knowledge map between medical terms resumes by itself as well (kag.kick at start-up and after every read).
Heavy steps wait while a source is still being read, so they do not slow the read down. status() says what each step is doing,
in words the Processing page shows as it is.
"""
from __future__ import annotations

import asyncio
import time

from . import adaptive, figlab, kag, kb, mapq, srcmap
from .memory import store

EVERY = 120
_state = {"last": 0.0, "error": "", "maps_note": ""}


def _reading() -> int:
    return store.q("SELECT COUNT(*) n FROM kb_docs WHERE status IN ('queued','reading','learning')")[0]["n"]


def _pics_running() -> list[dict]:
    return [j for j in kb.pic_jobs.values() if not j.get("finished")]


def _unfiled() -> int:
    return store.q("SELECT COUNT(*) n FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE d.status='ready' AND c.emb IS NOT NULL AND c.img='' AND c.id NOT IN (SELECT chunk_id FROM kb_topic)")[0]["n"]


def _questions() -> int:
    return store.q("SELECT COUNT(*) n FROM questions WHERE kind='mcq' AND quality=''")[0]["n"]


def _map_todo(limit_topics: int = 3) -> list[tuple[str, str, str]]:
    """For topics of verified books that have no map of any kind yet: the first two sub-topics, in all three kinds."""
    have = {r["skill"] for r in store.q("SELECT DISTINCT skill FROM mq_map")}
    todo: list[tuple[str, str, str]] = []
    seen: dict[str, int] = {}
    for skill, name in mapq._candidates():
        if skill in have:
            continue
        if skill not in seen and len(seen) >= limit_topics:
            continue
        seen[skill] = seen.get(skill, 0) + 1
        if seen[skill] <= 2:
            todo += [(skill, name, k) for k in mapq.KINDS]
    return todo


async def tick() -> None:
    reading = _reading()
    kb.resume_pictures()                                           # 2: cheap to ask; it starts only what is missing and not already running
    if not reading and not srcmap._job["running"]:                 # 3
        if store.kv_get("auto_filed_ver") != _docs_ver():       # a source was added, removed or re-read since passages were last filed
            store.kv_set("auto_filed_ver", _docs_ver())
            asyncio.create_task(srcmap.build_topic_map())
    n = _questions()                                               # 4
    last = store.kv_get("auto_q_count")
    if last is None:
        store.kv_set("auto_q_count", n)
    elif n > last and not reading and not adaptive._sort["running"] and not adaptive._build["running"]:
        store.kv_set("auto_q_count", n)
        await adaptive.build_labels()
        asyncio.create_task(adaptive.sort_unfiled())
    if not reading and not _pics_running() and not mapq._job["running"] and not srcmap._job["running"]:   # 5
        todo = _map_todo()
        if todo:
            _state["maps_note"] = f"first maps for {len({t[0] for t in todo})} topic(s) that had none"
            asyncio.create_task(mapq._run_job(todo, False))
    if not reading and not figlab._job["running"] and not mapq._job["running"] and (figlab.pending() or not store.kv_get("figlab_scan_once")):
        store.kv_set("figlab_scan_once", 1)      # 6: every figure is read by the image analyser
        asyncio.create_task(figlab.run(30))
    kag.kick()


def _docs_ver() -> str:
    r = store.q("SELECT COUNT(*) n, COALESCE(SUM(chunks),0) c FROM kb_docs WHERE status='ready'")[0]
    return f"{r['n']}:{r['c']}"


async def keeper() -> None:
    await asyncio.sleep(25)                                        # let the app finish starting
    while True:
        try:
            await tick()
            _state.update(last=time.time(), error="")
        except Exception as e:                                     # one bad pass must not end the supervision
            _state["error"] = f"{e.__class__.__name__}: {e}"[:200]
        await asyncio.sleep(EVERY)


def status() -> list[dict]:
    """The automatic steps as the Processing page shows them: name, whether it is working, and one plain line."""
    reading = store.q("SELECT name, step, progress FROM kb_docs WHERE status IN ('queued','reading','learning')")
    pics = _pics_running()
    figs = store.q("SELECT COUNT(*) n FROM kb_chunks WHERE img<>''")[0]["n"]
    filed = store.q("SELECT COUNT(*) n FROM kb_topic")[0]["n"]
    left = store.q("SELECT COUNT(*) n " + kag.PENDING)[0]["n"]
    read = store.q("SELECT COUNT(*) n FROM kg_done")[0]["n"]
    graph_on = bool(kag.job.get("running")) and left > 0
    mj, sj, fj = mapq._job, adaptive._sort, srcmap._job
    maps = store.q("SELECT SUM(status='draft') d, SUM(status='approved') a FROM mq_map")[0]
    out = [
        {"name": "Reading sources", "state": "now" if reading else "done",
         "note": (f"{reading[0]['name'][:40]}: {reading[0]['step'] or 'starting'} ({round((reading[0]['progress'] or 0) * 100)}%)" if reading else "Every source has been read.")},
        {"name": "Pictures", "state": "now" if pics else "done",
         "note": (f"Reading the labels: {pics[0].get('done', 0)} of {pics[0]['total']}" if pics and pics[0].get("total") else pics[0].get("step", "Finding the pictures") if pics else f"{figs:,} figures found and labelled.")},
        {"name": "Filing under topics", "state": "now" if fj["running"] else "done", "note": (fj.get("step") or "Filing passages") if fj["running"] else f"{filed:,} passages filed."},
        {"name": "Knowledge map", "state": "now" if graph_on else "done", "note": f"{read:,} passages read for links, {left:,} to go. Answers already work without it." if graph_on else (f"{left:,} passages waiting to be read." if left else "Up to date.")},
        {"name": "Sorting questions", "state": "now" if sj["running"] else "done", "note": f"{sj.get('subject') or 'Starting'}: {sj.get('done', 0)} of {sj.get('total', 0)}" if sj["running"] else "Every question added so far has been sorted."},
        {"name": "Maps and tables", "state": "now" if mj["running"] else "done",
         "note": f"Building {mj['done'] + 1} of {mj['total']}: {mj['now']}" if mj["running"] else f"{(maps['d'] or 0)} waiting for your review, {(maps['a'] or 0)} approved."},
    ]
    fl = figlab.summary()
    out.insert(2, {"name": "Image analysis", "state": "now" if fl["job"]["running"] or fl["pending"] else "done",
                   "note": f"{fl['read']:,} figures analysed, {fl['pending']:,} to go (about 20 seconds each)." if fl["pending"] else f"{fl['read']:,} figures analysed; {fl['usable']:,} can be asked as image questions."})
    if _state["error"]:
        out.append({"name": "Automatic work", "state": "failed", "note": _state["error"]})
    return out
