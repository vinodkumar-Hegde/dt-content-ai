"""Saved drawings and background jobs.

A board / mind map / flowchart / table is generated once, kept in the database and served instantly to every student who asks
for the same thing. Generation runs as a background job on the server, so leaving the page does not stop it, and a student who
comes back (or a second student asking at the same moment) joins the same job instead of starting another.
"""
from __future__ import annotations

import asyncio
import json
import re
import time

from .config import CFG
from .memory import store

store.x("""CREATE TABLE IF NOT EXISTS viz_cache(key TEXT PRIMARY KEY, kind TEXT, topic TEXT, course TEXT, module_id INTEGER DEFAULT 0,
    events TEXT, stamp TEXT, created REAL, hits INTEGER DEFAULT 0, last_used REAL DEFAULT 0)""")

_STOP = {"the", "of", "a", "an", "on", "in", "and", "about", "to", "for", "me", "please", "explain", "draw", "show", "make", "give", "with", "board", "drawing"}
JOBS: dict[str, "Job"] = {}


def norm(topic: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9ऀ-ॿ]+", topic.lower()) if w not in _STOP]
    return " ".join(sorted(set(words)))[:120]


def key_for(kind: str, course: str, topic: str, module_id: int) -> str:
    return f"v6|{kind}|{course}|{module_id}|{norm(topic)}"


def stamp(module_id: int) -> str:
    """Changes whenever the material a drawing came from changes, so a saved drawing is never out of date."""
    if module_id:
        r = store.q("SELECT updated, reviewed_by FROM subtopics WHERE id=?", (module_id,))
        return f"m{module_id}:{r[0]['updated']}:{r[0]['reviewed_by']}" if r else "m0"
    a = store.q("SELECT COALESCE(MAX(updated),0) u, COUNT(*) n FROM subtopics WHERE status='published' AND COALESCE(reviewed_by,'')<>''")[0]
    b = store.q("SELECT COUNT(*) n, COALESCE(MAX(ts),0) t, COALESCE(SUM(chunks),0) c FROM sources WHERE verified=1")[0]
    from . import kb                                    # the verified books are now a source for drawings too
    return f"g{a['u']}:{a['n']}:{b['n']}:{b['t']}:{b['c']}:{kb._kb_version()}:{int(bool(CFG.get('ai_fallback', True)))}"


def saved(key: str, module_id: int) -> list[str] | None:
    r = store.q("SELECT events, stamp FROM viz_cache WHERE key=?", (key,))
    if not r:
        return None
    if r[0]["stamp"] != stamp(module_id):
        store.x("DELETE FROM viz_cache WHERE key=?", (key,))
        return None
    store.x("UPDATE viz_cache SET hits=hits+1, last_used=? WHERE key=?", (time.time(), key))
    return json.loads(r[0]["events"])


class Job:
    def __init__(self, key: str, kind: str, topic: str, course: str, module_id: int):
        self.key, self.kind, self.topic, self.course, self.module_id = key, kind, topic, course, module_id
        self.chunks: list[str] = []
        self.done = False
        self.ok = False
        self.started = time.time()
        self.finished = 0.0
        self.cond = asyncio.Condition()

    async def push(self, s: str):
        async with self.cond:
            self.chunks.append(s)
            self.cond.notify_all()

    async def finish(self):
        async with self.cond:
            self.done = True
            self.finished = time.time()
            self.cond.notify_all()


async def _run(job: Job, factory, stamp_at_start: str):
    try:
        async for s in factory():
            await job.push(s)
    except Exception as e:  # noqa: BLE001
        await job.push(json.dumps({"type": "error", "text": str(e)}) + "\n")
    types = [json.loads(c).get("type") for c in job.chunks]
    job.ok = "error" not in types and "none" not in types and "done" in types and types.count("line") >= 3
    if job.ok and stamp(job.module_id) == stamp_at_start:      # only what finished cleanly and is still current is kept
        store.x("INSERT OR REPLACE INTO viz_cache(key,kind,topic,course,module_id,events,stamp,created,hits,last_used) VALUES(?,?,?,?,?,?,?,?,0,?)",
                (job.key, job.kind, job.topic[:160], job.course, job.module_id, json.dumps(job.chunks), stamp_at_start, time.time(), time.time()))
    await job.finish()


async def serve(kind: str, topic: str, course: str, module_id: int, factory):
    """Yields NDJSON strings: from the saved copy if there is one, else from the running job (starting it if needed)."""
    key = key_for(kind, course, topic, module_id)
    hit = saved(key, module_id)
    if hit is not None:
        yield json.dumps({"type": "cached"}) + "\n"
        for s in hit:
            yield s
        return
    job = JOBS.get(key)
    if job is None or (job.done and not job.ok):
        job = JOBS[key] = Job(key, kind, topic, course, module_id)
        asyncio.get_running_loop().create_task(_run(job, factory, stamp(module_id)))
        for k in [k for k, j in JOBS.items() if j.done and time.time() - j.finished > 900]:
            JOBS.pop(k, None)
    else:
        yield json.dumps({"type": "joined"}) + "\n"
    i = 0
    while True:
        async with job.cond:
            while i >= len(job.chunks) and not job.done:
                await job.cond.wait()
            batch, i = job.chunks[i:], len(job.chunks)
            finished = job.done and i >= len(job.chunks)
        for s in batch:
            yield s
        if finished:
            return


def running() -> list[dict]:
    now = time.time()
    return [{"key": j.key, "kind": j.kind, "topic": j.topic, "module_id": j.module_id, "course": j.course, "lines": sum('"line"' in c[:20] for c in j.chunks),
             "done": j.done and j.ok, "failed": j.done and not j.ok, "none": any('"none"' in c[:20] for c in j.chunks), "seconds": int((j.finished or now) - j.started)}
            for j in JOBS.values() if not j.done or now - j.finished < 600]


def stats() -> dict:
    r = store.q("SELECT COUNT(*) n, COALESCE(SUM(hits),0) h FROM viz_cache")[0]
    return {"saved": r["n"], "served_again": r["h"]}
