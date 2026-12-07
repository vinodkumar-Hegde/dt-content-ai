"""Content Studio: the one simple path for an admin.

    upload files  ->  processed automatically  ->  mapped to the syllabus  ->  review and publish  ->  trained

Each section of an uploaded document becomes a draft study module (a subtopic with text blocks and real exam
questions), filed under the syllabus topic it belongs to: the one the admin chose, or the best match found
automatically. Publishing makes it visible to students; training puts it in the tutor's memory so chat answers use it.
"""
from __future__ import annotations

import json
import re
import time

from . import llm, modules, syllabus, validated
from .bank import tokens
from .config import CFG
from .memory import store

for _c, _d in (("material", "''"), ("indexed", "0")):
    try:
        store.x(f"ALTER TABLE subtopics ADD COLUMN {_c} DEFAULT {_d}")
    except Exception:
        pass

SCHEMA = {"type": "object", "properties": {
    "is_topic": {"type": "boolean"}, "name": {"type": "string"}, "map": {"type": "integer"}, "simple": {"type": "string"},
    "sections": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "body": {"type": "string"}}, "required": ["title", "body"]}},
    "clinical": {"type": "string"}, "high_yield": {"type": "array", "items": {"type": "string"}}},
    "required": ["is_topic", "name", "map", "simple", "sections", "clinical", "high_yield"]}
PROMPT = """You are a senior medical professor turning a colleague's notes into one study module for MBBS students.
Use ONLY the facts in the SOURCE; add nothing from your own knowledge. Make the complicated simple: one plain idea first, then small steps.

Return:
- is_topic: false if the source is only a contents page, references or admin text.
- name: a short name for this module (the subtopic it teaches).
- map: the NUMBER of the syllabus topic below that this module belongs to.
- simple: 2 sentences a beginner understands.
- sections: 3 to 6 sections in the order a student should learn them; each a short title and 50-120 words of Markdown (short paragraphs or "- " bullets, **bold** the terms examiners ask).
- clinical: clinical correlation found in the source, 40-100 words (empty if none).
- high_yield: 4 to 8 one-line facts from the source.

SYLLABUS TOPICS:
{topics}

SOURCE:
{source}"""


def _candidates(text: str, subject: str, topic: str, course: str = "mbbs") -> list[tuple[str, str]]:
    """Syllabus topics this text could belong to, best first. A topic chosen by the admin is the only candidate."""
    tree = syllabus.tree(course)
    rows = [(s["name"], t["name"], " ".join([t["name"]] + [x["name"] for x in t["subtopics"]])) for ph in tree["phases"] for s in ph["subjects"] for t in s["topics"]]
    if subject:
        rows = [r for r in rows if r[0] == subject] or rows
    if topic:
        pick = [r for r in rows if r[1] == topic]
        if pick:
            return [(pick[0][0], pick[0][1])]
    have = set(tokens(text[:6000]))
    stem = {w[:6] for w in have}
    scored = sorted(rows, key=lambda r: -sum(2 if w in have else 1 if w[:6] in stem else 0 for w in set(tokens(r[2])) if len(w) > 3))
    return [(r[0], r[1]) for r in scored[:14]]


async def ingest(name: str, text: str, subject: str, topic: str, course: str = "mbbs") -> None:
    """One uploaded document: every section becomes a draft module under its syllabus topic."""
    key = f"studio-{time.time_ns()}"
    job = validated.jobs[key] = {"id": key, "name": name, "stage": "Waiting in the queue", "done": 0, "total": 0, "topics": 0, "skipped": 0, "finished": False, "error": ""}
    try:
        parts = validated.split_sections(text)
        job["total"] = len(parts)
        for i, part in enumerate(parts):
            cands = _candidates(part, subject, topic, course)
            async with validated._pipeline:
                job["stage"] = f"Writing module {i + 1} of {len(parts)}"
                out = await llm.chat_json(PROMPT.format(topics="\n".join(f"{k}. {s}: {t}" for k, (s, t) in enumerate(cands)), source=part[:6500]), SCHEMA,
                                          model=CFG.get("transform_model") or CFG["reason_model"], temperature=0.0, max_tokens=2000)
            job["done"] = i + 1
            sections = [s for s in (out.get("sections") or []) if isinstance(s, dict) and str(s.get("body", "")).strip()]
            if not str(out.get("name", "")).strip() or len(sections) < 2:       # judged on what was written, not on the model's own yes/no
                job["skipped"] += 1
                job["why"] = json.dumps(out)[:400]
                continue
            out["sections"] = sections
            k = out.get("map") if isinstance(out.get("map"), int) and 0 <= out["map"] < len(cands) else 0
            subj, top = cands[k]
            blocks = [{"kind": "text", "title": "In simple words", "body": out.get("simple", "")}]
            blocks += [{"kind": "text", "title": s["title"], "body": s["body"]} for s in out["sections"] if s.get("body")]
            if out.get("clinical"):
                blocks.append({"kind": "text", "title": "Clinical correlation", "body": out["clinical"]})
            if out.get("high_yield"):
                blocks.append({"kind": "text", "title": "High-yield points", "body": "\n".join("- " + x for x in out["high_yield"])})
            ids = validated.link_mcqs(str(out["name"]), 3)
            for q in (store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids) if ids else []):
                opts = json.loads(q["options"])
                keys = [o[0] for o in opts]
                if q["answer"] in keys:
                    blocks.append({"kind": "qa", "type": "mcq", "q": q["stem"], "options": [o[1] for o in opts], "answer": keys.index(q["answer"]),
                                   "explain": re.sub(r"\s+", " ", q["explanation"] or "")[:600]})
            sub = modules.create(subj, top, str(out["name"]).strip(), course)
            modules.save(sub["id"], blocks=blocks, sources=[{"title": name, "url": "", "licence": "uploaded by admin"}])
            store.x("UPDATE subtopics SET material=? WHERE id=?", (name, sub["id"]))
            job["topics"] += 1
        job["stage"] = f"Done: {job['topics']} module(s) ready for review" + (f", {job['skipped']} section(s) skipped" if job["skipped"] else "")
    except Exception as e:
        job.update(stage="Failed", error=f"{e.__class__.__name__}: {e}"[:220])
    job["finished"] = True


def move(sub_id: int, subject: str, topic: str) -> None:
    store.x("UPDATE subtopics SET subject=?, topic=?, pos=(SELECT COALESCE(MAX(pos), -1) + 1 FROM subtopics WHERE subject=? AND topic=?) WHERE id=?",
            (subject, topic, subject, topic, sub_id))


def overview() -> dict:
    rows = [dict(r) for r in store.q("SELECT s.id, s.course, s.subject, s.topic, s.name, s.status, s.material, s.indexed, s.updated, s.reviewed_by, "
                                     "(SELECT COUNT(*) FROM blocks b WHERE b.subtopic_id=s.id) AS n FROM subtopics s ORDER BY s.updated DESC")]
    filled = [r for r in rows if r["n"]]
    pub = [r for r in filled if r["status"] == "published"]
    return {"drafts": [r for r in filled if r["status"] != "published"], "published": pub, "empty": len(rows) - len(filled),
            "untrained": sum(1 for r in pub if r["reviewed_by"] and (r["indexed"] or 0) < (r["updated"] or 0)),
            "unreviewed": sum(1 for r in pub if not r["reviewed_by"]),
            "jobs": [j for j in validated.jobs.values() if str(j["id"]).startswith(("studio-", "draft-", "src-", "train-"))][-12:]}


def _text(sub: dict) -> str:
    out = [f"{sub['subject']} - {sub['topic']} - {sub['name']}"]
    for b in sub["blocks"]:
        if b["kind"] == "text":
            out.append(f"{b['title']}: {b['body']}")
        elif b["kind"] == "diagram":
            out.append(f"Diagram ({b['type']}) {b.get('title', '')}:\n" + b["text"])
        elif b["kind"] == "image" and b.get("annotations"):
            out.append(f"Figure ({b.get('caption', '')}) shows: " + "; ".join(f"{p['label']} - {p['note']}" for p in b["annotations"]))
    return "\n\n".join(out)


async def train() -> dict:
    """Puts every published module that changed since it was last trained into the tutor's memory, so chat answers come from it."""
    from . import mind
    done = 0
    for r in store.q("SELECT id FROM subtopics WHERE status='published' AND COALESCE(reviewed_by,'')<>'' AND COALESCE(indexed, 0) < updated"):
        sub = modules.get(r["id"])
        if not sub or not sub["blocks"]:
            continue
        source = f"module: {sub['name']}"
        await mind.perceive(_text(sub), kind="semantic", modality="document", source=source, importance=0.9, split=True, quiet=True)
        store.x("UPDATE subtopics SET indexed=? WHERE id=?", (time.time() + 1, r["id"]))
        done += 1
    return {"trained": done, **{k: len(v) if isinstance(v, list) else v for k, v in overview().items() if k in ("published", "untrained")}}


def find(q: str, course: str = "") -> dict | None:
    """A published module whose name is what the student typed (every key word of the name is in the question)."""
    want = set(tokens(q))
    want |= {w[:-1] for w in want if w.endswith("s")}
    best = None
    for r in store.q("SELECT id, subject, topic, name FROM subtopics WHERE status='published' AND (?='' OR course=?)", (course, course)):
        have = {w[:-1] if w.endswith("s") and len(w) > 4 else w for w in tokens(r["name"]) if len(w) > 2}
        if have and have <= want and (best is None or len(have) > best[0]):
            best = (len(have), dict(r))
    return best[1] if best else None


def _stats() -> dict[int, dict]:
    out: dict[int, dict] = {}
    for b in store.q("SELECT subtopic_id, kind, data FROM blocks"):
        s = out.setdefault(b["subtopic_id"], {"text": 0, "image": 0, "pins": 0, "video": 0, "qa": 0, "diagram": 0, "words": 0})
        s[b["kind"]] += 1
        d = json.loads(b["data"])
        if b["kind"] == "image":
            s["pins"] += len(d.get("annotations") or [])
        elif b["kind"] == "text":
            s["words"] += len((d.get("body") or "").split())
    return out


def course_map(course: str = "mbbs") -> dict:
    """The whole syllabus as the admin dashboard needs it: every subtopic with what it contains and when it last changed."""
    tree, st = syllabus.tree(course), _stats()
    zero = {"text": 0, "image": 0, "pins": 0, "video": 0, "qa": 0, "diagram": 0, "words": 0}
    recent = []
    for ph in tree["phases"]:
        for sub in ph["subjects"]:
            sub["published"] = sub["drafts"] = 0
            for t in sub["topics"]:
                for x in t["subtopics"]:
                    x.update(st.get(x["id"], zero))
                    x["subject"], x["topic"] = sub["name"], t["name"]
                    if x["blocks"]:
                        sub["published" if x["status"] == "published" else "drafts"] += 1
                        recent.append(x)
                t.pop("validated", None)
    recent.sort(key=lambda x: -(x.get("updated") or 0))
    tree["recent"] = recent[:8]
    return tree


def enforce_reviewed() -> int:
    """The tutor only knows modules a named reviewer has published. Anything else it learned is taken back out."""
    n = 0
    for r in store.q("SELECT id, name FROM subtopics WHERE COALESCE(indexed,0)>0 AND (status!='published' OR COALESCE(reviewed_by,'')='')"):
        store.delete_source("module: " + r["name"])
        store.x("UPDATE subtopics SET indexed=0 WHERE id=?", (r["id"],))
        n += 1
    return n


enforce_reviewed()
