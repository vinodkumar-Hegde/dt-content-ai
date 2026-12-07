"""Mind map, flowchart and table questions.

A map of one sub-topic is written from passages of the verified books, and every line of it is then checked in code against those
passages: a line with a word or number the passages do not contain is dropped (with whatever hangs under it). What is left is kept
as a map. A question is that map with some boxes emptied; the student puts the removed words back.

A map is a draft until a named person approves it (Admin → Check and verify → Maps and tables). Students are told which it is.
The answer key never leaves the server before the student has answered.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import time
import uuid
from collections import Counter

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import adaptive, diagrams, kag, kb, llm, migrate, teach
from .memory import store
from .tests import _owner

migrate.run()
store.x("""CREATE TABLE IF NOT EXISTS mq_map(id INTEGER PRIMARY KEY AUTOINCREMENT, skill TEXT, name TEXT, kind TEXT, ver TEXT DEFAULT '', lines TEXT DEFAULT '[]',
    sources TEXT DEFAULT '[]', dropped INTEGER DEFAULT 0, status TEXT DEFAULT 'draft', reviewer TEXT DEFAULT '', note TEXT DEFAULT '', created REAL, edited REAL DEFAULT 0, UNIQUE(skill, name, kind))""")
store.x("""CREATE TABLE IF NOT EXISTS mq_try(token TEXT PRIMARY KEY, owner TEXT, map_id INTEGER, kind TEXT, subject TEXT, blanks TEXT, bank TEXT, created REAL,
    picks TEXT DEFAULT '', right INTEGER DEFAULT -1, total INTEGER DEFAULT 0, answered REAL DEFAULT 0)""")
store.x("CREATE INDEX IF NOT EXISTS mq_try_owner ON mq_try(owner, created)")

KINDS = {"mind": "Mind map", "flow": "Flowchart", "table": "Table"}
_W = re.compile(r"[a-z][a-z\-]{3,}")
_NUM = re.compile(r"\d+(?:\.\d+)?")              # a comma separates ("C7,8,T1"); only a point makes a decimal
_RANGE = re.compile(r"\b([A-Za-z]?\d+(?:\.\d+)?)\s*(?:-|to)\s*([A-Za-z]?\d+(?:\.\d+)?)\b")
_FILL = {"with", "from", "that", "this", "into", "than", "then", "when", "also", "and", "the", "both", "each", "more", "less", "most", "main", "type", "types", "other", "others",
         "feature", "features", "cause", "causes", "site", "sites", "example", "examples", "function", "functions", "structure", "location", "over", "under", "between", "through"}
_locks: dict[tuple, asyncio.Lock] = {}
_job = {"running": False, "done": 0, "total": 0, "made": 0, "now": "", "error": "", "finished": 0.0}


FLOW_Q = """Draw a FLOWCHART of the main SEQUENCE in "{name}" for medical students, using ONLY the facts in the SOURCE.
Choose the one sequence the SOURCE describes best: the steps of a mechanism or reflex, the course of a nerve or vessel from origin to end,
the stages of a process, or how a cause leads to its effects. Put the steps in the order they happen.

Write it as an outline in exactly this syntax, nothing else:
- one box per line, short (2 to 7 words), a concrete fact, never a heading such as "Factors" or "Outcome";
- "A -> B -> C" on one line makes a chain of boxes, each following the one before;
- a line indented by two spaces below a box is a branch from the end of that box's chain;
- only where the SOURCE gives a real either/or, start a decision with "? " and label each branch in square brackets, such as "[Yes] Primary PCI".
Most of the chart should be a chain. Keep it to 7-12 boxes. Example:
Fall in blood pressure -> Baroreceptors fire less
Vasomotor centre -> Sympathetic outflow rises
  Heart rate rises
  Arterioles constrict
Blood pressure restored

Write ONLY the outline lines: no title, no commentary, no code fences.

SOURCE:
{source}"""

TABLE_Q = """Make a comparison TABLE on "{name}" for medical students, using ONLY the facts in the SOURCE.
First pick what to compare: 2 or 3 closely related things that the SOURCE describes and students mix up (two nerves, two types, two phases,
two lesions), or, if there is only one thing, its named parts or branches. Those are the column headings.
Then each row is one feature (for example Root value, Supplies, Effect of injury, Site, Cause) and each cell says how that thing is for that feature.

Write it in exactly this syntax, nothing else:
- the first line holds the column headings, separated by " | ", starting with "Feature";
- every following line is one row: the feature, then one cell per column, separated by " | ";
- a cell is a concrete fact of at most 6 words taken from the SOURCE; write "-" if the SOURCE does not say (never "not specified");
- 2 or 3 columns after "Feature", and 4 to 7 rows.
Example:
Feature | Erb's palsy | Klumpke's palsy
Roots injured | C5, C6 | C8, T1
Usual cause | Traction on the shoulder | Hyperabduction of the arm
Deformity | Waiter's tip position | Claw hand

Write ONLY the table lines: no commentary, no code fences, no separator line.

SOURCE:
{source}"""


async def _write(kind: str, name: str, ctx: str) -> list[str]:
    """The model's lines for one map. Mind maps use the board's own outline format; flowcharts and tables use the stricter wording above."""
    if kind == "mind":
        return [l async for l in diagrams.stream(kind, name, ctx)]
    prompt = (FLOW_Q if kind == "flow" else TABLE_Q).format(name=name, source=ctx[:7000])
    text = ""
    async for tok in llm.chat_stream(prompt, model=diagrams._med(), temperature=0.1, max_tokens=600):
        text += tok
    return [diagrams._line(l) for l in text.split("\n") if diagrams._line(l)]


JUDGE = """You are checking a student {what} about "{name}" against the SOURCE it was written from. Be strict.
For each numbered statement decide whether the SOURCE says it about that very thing.
Mark a statement WRONG if the SOURCE does not say it, says something different, or says it about a different structure, nerve, drug or condition
(for example a fact about one nerve placed under another). A line that is only an organising heading (such as "Course" or "Branches") is not wrong.
Return JSON: {{"wrong": [the numbers of the wrong statements]}}. Return an empty list if all are supported.

STATEMENTS:
{facts}

SOURCE:
{source}"""


async def _judge(kind: str, name: str, lines: list[str], ctx: str) -> tuple[list[str], int]:
    """A second reading by the model: is each line said by the passages about this very thing? The word check above cannot see a fact
    that is true of a neighbouring structure and filed under the wrong one; this can. Lines it rejects are dropped, with what hangs under them."""
    facts, where = [], []                              # where[i] = (line index, column index or -1)
    if kind == "table":
        head = [c.strip() for c in lines[0].split("|")]
        for li, l in enumerate(lines[1:], 1):
            cells = [c.strip() for c in l.split("|")]
            for ci, c in enumerate(cells[1:], 1):
                if c != "-" and ci < len(head):
                    facts.append(f"{head[ci]}: {cells[0]} = {c}")
                    where.append((li, ci))
    else:
        trail: list[str] = []
        for li, l in enumerate(lines):
            d = _indent(l) if li else 0
            trail = trail[:d] + [l.strip()]
            if li or kind == "flow":
                facts.append(" > ".join(trail[-3:]) if kind == "mind" else l.strip())
                where.append((li, -1))
    if not facts:
        return lines, 0
    schema = {"type": "object", "properties": {"wrong": {"type": "array", "items": {"type": "integer"}}}, "required": ["wrong"]}
    prompt = JUDGE.format(what=KINDS[kind].lower(), name=name, facts="\n".join(f"{i + 1}. {f}" for i, f in enumerate(facts)), source=ctx[:7000])
    try:
        raw = await llm.chat_json(prompt, schema, model=diagrams._med(), temperature=0.0, max_tokens=200)
    except llm.LLMError:
        return lines, 0
    bad = {where[i - 1] for i in raw.get("wrong", []) if isinstance(i, int) and 1 <= i <= len(where)}
    if not bad:
        return lines, 0
    if kind == "table":
        out = [lines[0]]
        for li, l in enumerate(lines[1:], 1):
            cells = [c.strip() for c in l.split("|")]
            cells = [c if ci == 0 or (li, ci) not in bad else "-" for ci, c in enumerate(cells)]
            if any(c != "-" for c in cells[1:]):
                out.append(" | ".join(cells))
        return out, len(bad)
    out, cut, n = [], -1, 0
    for li, l in enumerate(lines):
        d = _indent(l) if li else 0
        if cut >= 0 and d > cut:
            n += 1
            continue
        cut = -1
        if (li, -1) in bad:
            cut, n = d, n + 1
            continue
        out.append(l)
    return out, n


def _context(hits: list[dict], name: str) -> str:
    """From each passage, the part around where the sub-topic is named. The map is written from exactly this text and checked against exactly this text."""
    keys = [w for w in re.findall(r"[a-z]{4,}", name.lower())] or [name.lower()]
    parts = []
    for h in hits[:6]:
        t = h["text"]
        if len(t) > 1150:
            at = min([i for i in (t.lower().find(k) for k in keys) if i >= 0] or [0])
            start = max(0, at - 250)
            cut = t.rfind(". ", 0, start + 1)
            start = cut + 2 if cut >= 0 and start - cut < 200 else start
            t = t[start:start + 1150]
        parts.append(t.strip())
    return "\n\n".join(parts)


# ---------------------------------------------------------------- is a line in the books?
def _in_books(text: str, ev: str) -> bool:
    """Every number and every real word of a map line must be in the passages it was written from. Stricter than the check on a sentence
    of an answer, because a map box is only a few words and each one carries the fact."""
    for a_, b_ in _RANGE.findall(text.replace("–", "-")):       # "C5-T1", "1-3": the range itself must be in the books, not just its two ends
        if not re.search(rf"{re.escape(a_.lower())}\s*(?:-|to|through|and)\s*{re.escape(b_.lower())}", ev):
            return False
    for n in _NUM.findall(text):
        if not re.search(rf"(?<![\d.]){re.escape(n)}(?!\.?\d)", ev):
            return False
    for w in _W.findall(text.lower()):
        if w in _FILL:
            continue
        stem = w[: max(4, len(w) - 3)]
        if stem not in ev:
            return False
    return True


def _ev(ctx: str, name: str) -> str:
    return re.sub(r"[^a-z0-9. \-]+", " ", (ctx + " " + name).lower().replace("–", "-").replace("—", "-")).replace(",", ".")


# ---------------------------------------------------------------- parsing the three shapes into boxes
def _indent(line: str) -> int:
    return (len(line) - len(line.lstrip(" "))) // 2


def _flow_boxes(body: str) -> tuple[bool, str, list[str]]:
    """One flowchart line → (is it a decision, its branch label, the chain of boxes on it)."""
    t = body.strip()
    label = ""
    m = re.match(r"\[([^\]]{1,24})\]\s*(.*)", t)
    if m:
        label, t = m.group(1).strip(), m.group(2).strip()
    decision = t.startswith("?")
    t = t.lstrip("? ").strip()
    return decision, label, [b.strip() for b in re.split(r"\s*(?:->|→)\s*", t) if b.strip()]


def _check(kind: str, raw: list[str], ev: str) -> tuple[list[str], int]:
    """Keeps the lines the passages support. A dropped line takes the lines under it with it."""
    out, dropped, cut = [], 0, -1
    if kind == "table":
        rows = [[c.strip() for c in l.split("|")] for l in raw if "|" in l and not re.fullmatch(r"[\s|:\-]+", l)]
        if len(rows) < 2:
            return [], 0
        ncol = len(rows[0])
        keep = [" | ".join(rows[0])]
        for r in rows[1:]:
            r = (r + ["-"] * ncol)[:ncol]
            if not r[0] or r[0] == "-":
                continue
            cells = [r[0]]
            for c in r[1:]:
                blank = c in ("", "-", "–") or bool(re.fullmatch(r"(not (specified|stated|mentioned|applicable|given)|none|n/?a|unknown|absent)\.?", c.lower()))
                good = not blank and _in_books(c, ev)
                dropped += int(not blank and not good)
                cells.append(c if good else "-")
            if any(c != "-" for c in cells[1:]):
                keep.append(" | ".join(cells))
        return keep, dropped
    for i, l in enumerate(raw):
        d = _indent(l)
        if cut >= 0 and d > cut:
            dropped += 1
            continue
        cut = -1
        if i == 0 and kind == "mind":
            out.append(l.strip())
            continue
        if kind == "flow":
            decision, label, boxes = _flow_boxes(l)
            good = []
            for b in boxes:                              # a chain is kept up to its first unsupported box
                if not _in_books(b, ev):
                    break
                good.append(b)
            dropped += len(boxes) - len(good)
            if not good:
                cut = d
                continue
            out.append("  " * d + (f"[{label}] " if label else "") + ("? " if decision else "") + " -> ".join(good))
            if len(good) < len(boxes):
                cut = d
            continue
        if _in_books(l, ev):
            out.append("  " * d + l.strip())
        else:
            dropped += 1
            cut = d
    return out, dropped


def _nodes(kind: str, lines: list[str]) -> dict:
    """The stored lines as boxes with numbers, ready to draw. Slot numbers are stable for a given set of lines."""
    if kind == "table":
        rows = [[c.strip() for c in l.split("|")] for l in lines]
        return {"head": rows[0], "rows": [[{"slot": f"{i}.{j}", "text": c} for j, c in enumerate(r)] for i, r in enumerate(rows[1:])]}
    out, n = [], 0
    for li, l in enumerate(lines):
        d = _indent(l)
        if kind == "mind":
            out.append({"slot": str(n), "depth": 0 if li == 0 else max(1, d), "text": l.strip()})
            n += 1
        else:
            decision, label, boxes = _flow_boxes(l)
            row = {"depth": d, "label": label, "decision": decision, "boxes": []}
            for b in boxes:
                row["boxes"].append({"slot": str(n), "text": b})
                n += 1
            out.append(row)
    return {"nodes": out} if kind == "mind" else {"rows": out}


def _enough(kind: str, lines: list[str]) -> bool:
    if kind == "table":
        cells = sum(1 for l in lines[1:] for c in l.split("|")[1:] if c.strip() != "-")
        return len(lines) >= 4 and len(lines[0].split("|")) >= 3 and cells >= 5
    if kind == "mind":
        return len(lines) >= 8
    return sum(len(_flow_boxes(l)[2]) for l in lines) >= 5


# ---------------------------------------------------------------- building a map from the verified books
def _row(r) -> dict:
    d = dict(r)
    d["lines"], d["sources"] = json.loads(d["lines"] or "[]"), json.loads(d["sources"] or "[]")
    sk = adaptive._skill(d["skill"]) if d["skill"] in adaptive.tree()["skills"] else {"subject": d["skill"].split("|")[0].title(), "topic": d["skill"].split("|")[-1]}
    d["subject"], d["topic"] = sk["subject"], sk["topic"]
    return d


def get(map_id: int) -> dict:
    r = store.q("SELECT * FROM mq_map WHERE id=?", (map_id,))
    if not r:
        raise LookupError("That map was not found.")
    return _row(r[0])


async def build(skill: str, name: str, kind: str, force: bool = False) -> dict:
    """Writes one map from the verified passages on a sub-topic and keeps only what those passages state.
    Returns the stored row; its status is 'empty' when the books do not hold enough for this shape."""
    if kind not in KINDS:
        raise ValueError("Choose a mind map, a flowchart or a table.")
    sk = adaptive._skill(skill)
    name = re.sub(r"\s+", " ", name or "").strip()[:80]
    if not name:
        raise ValueError("Which sub-topic?")
    lock = _locks.setdefault((skill, name, kind), asyncio.Lock())
    async with lock:
        ver = kb._kb_version()
        old = store.q("SELECT * FROM mq_map WHERE skill=? AND name=? AND kind=?", (skill, name, kind))
        if old and not force and (old[0]["ver"] == ver or old[0]["status"] == "approved" or old[0]["edited"]):
            return _row(old[0])                       # a map a person approved or corrected is never rewritten behind their back
        hits = await kb.retrieve(f"{name} ({sk['topic']})", [sk["subject"]], verified_only=True, k=8)
        hits = [h for h in hits if not h.get("img")]
        ctx = _context(hits, name)
        lines, dropped = [], 0
        if len(ctx) >= 500:
            kag.hold(180)                             # the background reading of new books waits while a map is written
            try:
                raw = await _write(kind, name, ctx)
                if kind != "table" and raw and (raw[0].lower().startswith("title") or (len(raw) > 1 and _indent(raw[1]) == 0 and kind == "mind")):
                    raw = raw[1:]                     # a title line the model added above the outline
                lines, dropped = _check(kind, raw, _ev(ctx, name))
                if lines and _enough(kind, lines):
                    lines, more = await _judge(kind, name, lines, ctx)
                    dropped += more
            finally:
                kag.hold(0)
        if kind == "mind" and lines:                  # a main branch left with nothing under it says nothing: leave it out
            lines = [l for i, l in enumerate(lines) if i == 0 or _indent(l) != 1 or (i + 1 < len(lines) and _indent(lines[i + 1]) > 1)]
        ok = bool(lines) and _enough(kind, lines)
        src = [{"doc": h["doc"], "loc": h.get("loc", ""), "doc_id": h["doc_id"]} for h in hits[:4]]
        vals = (ver, json.dumps(lines if ok else []), json.dumps(src), dropped, "draft" if ok else "empty", time.time())
        if old:
            store.x("UPDATE mq_map SET ver=?, lines=?, sources=?, dropped=?, status=?, created=?, reviewer='', edited=0 WHERE id=?", vals + (old[0]["id"],))
        else:
            store.x("INSERT INTO mq_map(ver,lines,sources,dropped,status,created,skill,name,kind) VALUES(?,?,?,?,?,?,?,?,?)", vals + (skill, name, kind))
        return _row(store.q("SELECT * FROM mq_map WHERE skill=? AND name=? AND kind=?", (skill, name, kind))[0])


def _candidates(subject: str = "", skill: str = "") -> list[tuple[str, str]]:
    """(topic, sub-topic) pairs the verified books have passages for: what a map could be built on."""
    skills = [skill] if skill else [r[0] for r in store.q(
        "SELECT k.skill, COUNT(*) n FROM kb_topic k JOIN kb_docs d ON d.id=k.doc_id WHERE d.verified=1 AND d.status='ready' GROUP BY 1 HAVING n>=10 ORDER BY n DESC")]
    out = []
    for s in skills:
        if s not in adaptive.tree()["skills"] or (subject and adaptive._skill(s)["subject"] != subject):
            continue
        try:
            out += [(s, m["name"]) for m in teach.lesson_menu(s) if m.get("passages", 0) >= 3]
        except (LookupError, ValueError):
            continue
    return out


def subjects() -> list[dict]:
    have = Counter()
    for r in store.q("SELECT skill, COUNT(*) n FROM mq_map WHERE status IN ('draft','approved') GROUP BY 1"):
        if r["skill"] in adaptive.tree()["skills"]:
            have[adaptive._skill(r["skill"])["subject"]] += r["n"]
    can = {r[0] for r in store.q("SELECT DISTINCT c.subject FROM kb_topic k JOIN kb_chunks c ON c.id=k.chunk_id JOIN kb_docs d ON d.id=k.doc_id WHERE d.verified=1 AND d.status='ready'")}
    return [{"subject": s, "maps": have.get(s, 0)} for s in sorted(can | set(have))]


# ---------------------------------------------------------------- one question: a map with boxes emptied
def _blankable(kind: str, m: dict) -> list[dict]:
    """Boxes that may be emptied, each with the group inside which answers may be swapped (children of one parent are in no fixed order)."""
    shape = _nodes(kind, m["lines"])
    out = []
    if kind == "table":
        for row in shape["rows"]:
            for c in row[1:]:
                if c["text"] != "-":
                    out.append({"slot": c["slot"], "text": c["text"], "group": "t" + c["slot"], "row": c["slot"].split(".")[0]})
        return out
    if kind == "mind":
        ns = shape["nodes"]
        parent, stack = {}, []
        for n in ns:
            while stack and stack[-1]["depth"] >= n["depth"]:
                stack.pop()
            parent[n["slot"]] = stack[-1]["slot"] if stack else ""
            stack.append(n)
        has_child = set(parent.values())
        for n in ns[1:]:
            leaf = n["slot"] not in has_child
            out.append({"slot": n["slot"], "text": n["text"], "group": "p" + parent[n["slot"]], "row": parent[n["slot"]], "leaf": leaf})
        return out
    first = True
    for ri, row in enumerate(shape["rows"]):
        for b in row["boxes"]:
            if not first:                             # the first box stays: it says where the chart starts
                out.append({"slot": b["slot"], "text": b["text"], "group": "f" + b["slot"], "row": str(ri)})
            first = False
    return out


LEVELS = {1: ("Starter", "Fewer boxes are emptied, because this topic is new or still weak for you."),
          2: ("Standard", "Set from your answers on this topic so far."),
          3: ("Stretch", "More boxes are emptied, including headings, because you are doing well on this topic.")}


def level(owner: str, skill: str) -> int:
    """How hard this student's next map on a topic should be: from their answers to its exam questions and their last maps on it."""
    s = adaptive._state(owner, skill)
    p = adaptive._sig(s["theta"])
    tries = store.q("SELECT t.right, t.total FROM mq_try t JOIN mq_map m ON m.id=t.map_id WHERE t.owner=? AND m.skill=? AND t.answered>0 ORDER BY t.created DESC LIMIT 3", (owner, skill))
    got = sum(t["right"] for t in tries) / max(1, sum(t["total"] for t in tries)) if tries else None
    if (got is not None and got >= 0.8 and len(tries) >= 2) or (s["n"] >= 5 and p >= 0.65 and (got is None or got >= 0.6)):
        return 3
    if (got is not None and got < 0.5) or (s["n"] >= 3 and p < 0.45) or (s["n"] == 0 and got is None):
        return 1
    return 2


def _need(owner: str, skill: str) -> int:
    """Order of topics for one student: 0 weak or being learnt, 1 not started, 2 already known."""
    s = adaptive._state(owner, skill)
    if s["stage"] >= 1:
        return 2
    return 0 if s["n"] else 1


def _pick_blanks(kind: str, m: dict, lv: int = 2) -> list[dict]:
    can = _blankable(kind, m)
    can = [c for c in can if len(c["text"]) <= 48]
    if kind == "mind" and lv < 3:                     # headings are emptied only at the stretch level
        leaves = [c for c in can if c.get("leaf")]
        can = leaves if len(leaves) >= 4 else can
    share, lo, hi = {1: (0.3, 2, 4), 2: (0.45, 3, 6), 3: (0.62, 4, 8)}[lv]
    want = max(lo, min(hi, round(len(can) * share)))
    random.shuffle(can)
    out, per = [], Counter()
    for c in can:
        cap = (2 if kind != "flow" else 3) + (lv == 3) - (lv == 1 and kind != "flow")
        if per[c["row"]] >= cap and len(can) > want + 2:
            continue                                  # spread the gaps out, so each one still has neighbours to reason from
        out.append(c)
        per[c["row"]] += 1
        if len(out) >= want:
            break
    return out


def _source(m: dict) -> str:
    docs: dict[str, list[str]] = {}
    for x in m["sources"][:4]:
        locs = docs.setdefault(x["doc"].replace("_", " ").rsplit(".", 1)[0][:50], [])
        if x.get("loc") and x["loc"] not in locs:
            locs.append(x["loc"])
    return "; ".join(f"{d}{', ' + ', '.join(l[:3]) if l else ''}" for d, l in list(docs.items())[:2])


def _view(m: dict, blanks: dict[str, dict] | None, reveal: bool) -> dict:
    """The map as drawn for the student: an emptied box carries no text until the answer is in."""
    shape = _nodes(m["kind"], m["lines"])

    def box(b):
        if blanks and b["slot"] in blanks and not reveal:
            return {"slot": b["slot"], "blank": True}
        return {"slot": b["slot"], "text": b["text"], **({"blank": True} if blanks and b["slot"] in blanks else {})}
    if m["kind"] == "table":
        shape["rows"] = [[box(c) for c in r] for r in shape["rows"]]
    elif m["kind"] == "mind":
        shape["nodes"] = [{**box(n), "depth": n["depth"]} for n in shape["nodes"]]
    else:
        shape["rows"] = [{**r, "boxes": [box(b) for b in r["boxes"]]} for r in shape["rows"]]
    return shape


async def make(owner: str, kind: str, subject: str = "", skill: str = "") -> dict:
    owner = _owner(owner)
    if kind not in KINDS:
        raise ValueError("Choose a mind map, a flowchart or a table.")
    if skill:
        subject = adaptive._skill(skill)["subject"]
    if not subject:
        subs = subjects()
        if not subs:
            raise LookupError("No verified book is filed under a topic yet, so there is nothing to build a map from.")
        subject = max(subs, key=lambda s: s["maps"])["subject"]
    recent = [r[0] for r in store.q("SELECT map_id FROM mq_try WHERE owner=? AND kind=? ORDER BY created DESC LIMIT 60", (owner, kind))]
    rows = [_row(r) for r in store.q("SELECT * FROM mq_map WHERE kind=? AND status IN ('draft','approved')", (kind,))]
    rows = [r for r in rows if r["subject"] == subject and (not skill or r["skill"] == skill)]
    if not rows:                                      # maps are prepared ahead by the admin and the app; a student never waits for one to be written
        raise LookupError(f"No {KINDS[kind].lower()} is ready for {subject} yet. Your teachers are preparing them; try another subject or kind.")
    fresh = [r for r in rows if r["id"] not in recent]
    if fresh:
        need = {sk: _need(owner, sk) for sk in {r["skill"] for r in fresh}}
        fresh.sort(key=lambda r: (need[r["skill"]], r["status"] != "approved", random.random()))   # this student's weak topics first, then new ones; checked maps first
        m = fresh[0]
    else:
        m = max(rows, key=lambda r: recent.index(r["id"]))                                       # all done: the one answered longest ago
    lv = level(owner, m["skill"])
    picked = _pick_blanks(kind, m, lv)
    if len(picked) < 2:
        raise LookupError("That map is too small to make a question from.")
    blanks = {p["slot"]: {"text": p["text"], "group": p["group"]} for p in picked}
    bank = [p["text"] for p in picked]
    random.shuffle(bank)
    token = uuid.uuid4().hex[:18]
    store.x("INSERT INTO mq_try(token,owner,map_id,kind,subject,blanks,bank,created,total) VALUES(?,?,?,?,?,?,?,?,?)",
            (token, owner, m["id"], kind, subject, json.dumps(blanks), json.dumps(bank), time.time(), len(blanks)))
    return {"token": token, "kind": kind, "kind_name": KINDS[kind], "name": m["name"], "subject": m["subject"], "topic": m["topic"], "map": _view(m, blanks, False), "bank": bank,
            "checked": m["status"] == "approved", "reviewer": m["reviewer"], "source": _source(m), "stats": stats(owner),
            "level": lv, "level_name": LEVELS[lv][0], "level_why": LEVELS[lv][1]}


def answer(owner: str, token: str, picks: dict[str, str]) -> dict:
    owner = _owner(owner)
    r = store.q("SELECT * FROM mq_try WHERE token=? AND owner=?", (token, owner))
    if not r:
        raise LookupError("That question was not found.")
    r = dict(r[0])
    blanks = json.loads(r["blanks"])
    if r["right"] < 0:                                # the first answer stands; sending again returns the same marking
        picks = {str(k): str(v)[:120] for k, v in (picks or {}).items() if str(k) in blanks}
        right = len(_mark(blanks, picks))
        store.x("UPDATE mq_try SET picks=?, right=?, answered=? WHERE token=?", (json.dumps(picks), right, time.time(), token))
        r.update(picks=json.dumps(picks), right=right)
    picks = json.loads(r["picks"] or "{}")
    ok = _mark(blanks, picks)
    try:
        m = get(r["map_id"])
    except LookupError:
        raise LookupError("That map has been removed by a teacher.")
    return {"right": len(ok), "total": len(blanks), "slots": {s: {"ok": s in ok, "answer": b["text"], "pick": picks.get(s, "")} for s, b in blanks.items()},
            "map": _view(m, blanks, True), "source": _source(m), "checked": m["status"] == "approved", "reviewer": m["reviewer"], "stats": stats(owner)}


def _mark(blanks: dict, picks: dict) -> set[str]:
    """The boxes filled correctly. Words that belong under the same parent may sit in any order among that parent's empty boxes."""
    norm = lambda t: re.sub(r"\s+", " ", (t or "").strip().lower())
    ok = {s for s, b in blanks.items() if norm(picks.get(s)) == norm(b["text"])}
    groups: dict[str, list[str]] = {}
    for s, b in blanks.items():
        groups.setdefault(b["group"], []).append(s)
    for slots in groups.values():
        left = Counter(norm(blanks[s]["text"]) for s in slots if s not in ok)
        for s in slots:
            p = norm(picks.get(s))
            if s not in ok and p and left[p] > 0:
                left[p] -= 1
                ok.add(s)
    return ok


def stats(owner: str) -> dict:
    s = store.q("SELECT COUNT(*) n, COALESCE(SUM(right),0) r, COALESCE(SUM(total),0) t FROM mq_try WHERE owner=? AND right>=0", (owner,))[0]
    return {"done": s["n"], "right": s["r"], "boxes": s["t"]}


# ---------------------------------------------------------------- the admin's side: see, build, correct, approve, remove
def admin_list(subject: str = "", kind: str = "", status: str = "", offset: int = 0, n: int = 8) -> dict:
    rows = [_row(r) for r in store.q("SELECT * FROM mq_map WHERE status<>'empty' ORDER BY (status='draft') DESC, created DESC")]
    counts = Counter(r["status"] for r in rows)
    by_kind = Counter(r["kind"] for r in rows)
    rows = [r for r in rows if (not subject or r["subject"] == subject) and (not kind or r["kind"] == kind) and (not status or r["status"] == status)]
    tries = {r["map_id"]: (r["n"], r["r"], r["t"]) for r in store.q("SELECT map_id, COUNT(*) n, SUM(right) r, SUM(total) t FROM mq_try WHERE right>=0 GROUP BY 1")}
    page = rows[offset:offset + n]
    for r in page:
        t = tries.get(r["id"], (0, 0, 0))
        r["tries"], r["right_pct"] = t[0], round(100 * t[1] / t[2]) if t[2] else None
        r["source"] = _source(r)
        r["shape"] = _nodes(r["kind"], r["lines"])
    empty = store.q("SELECT COUNT(*) n FROM mq_map WHERE status='empty'")[0]["n"]
    cands = _candidates()
    return {"maps": page, "total": len(rows), "offset": offset, "counts": {"draft": counts["draft"], "approved": counts["approved"], "hidden": counts["hidden"], "empty": empty},
            "kinds": {k: by_kind[k] for k in KINDS}, "subjects": [s["subject"] for s in subjects()], "could": len(cands) * len(KINDS), "job": dict(_job)}


def admin_topics(subject: str) -> list[dict]:
    """Topics and sub-topics a map can be built on, for the 'Build' dialog."""
    have = {(r["skill"], r["name"], r["kind"]): r["status"] for r in store.q("SELECT skill, name, kind, status FROM mq_map")}
    out: dict[str, dict] = {}
    for s, nm in _candidates(subject):
        t = out.setdefault(s, {"skill": s, "topic": adaptive._skill(s)["topic"], "subs": []})
        t["subs"].append({"name": nm, "have": {k: have.get((s, nm, k), "") for k in KINDS}})
    return list(out.values())


async def _run_job(todo: list[tuple[str, str, str]], force: bool):
    _job.update(running=True, done=0, total=len(todo), made=0, now="", error="", finished=0.0)
    try:
        for s, nm, k in todo:
            _job["now"] = f"{KINDS[k]}: {nm}"
            try:
                got = await build(s, nm, k, force)
                _job["made"] += int(got["status"] != "empty")
            except Exception as e:                    # one sub-topic failing must not stop the rest
                _job["error"] = str(e)[:160]
            _job["done"] += 1
    finally:
        _job.update(running=False, now="", finished=time.time())


def admin_build(subject: str = "", skill: str = "", name: str = "", kinds: list[str] | None = None, limit: int = 12, force: bool = False) -> dict:
    if _job["running"]:
        raise ValueError("Maps are already being built. Wait for that to finish.")
    kinds = [k for k in (kinds or list(KINDS)) if k in KINDS]
    pairs = [(skill, name)] if skill and name else _candidates(subject, skill)
    have = {(r["skill"], r["name"], r["kind"]) for r in store.q("SELECT skill, name, kind FROM mq_map")}
    todo = [(s, nm, k) for s, nm in pairs for k in kinds if force or (s, nm, k) not in have][:max(1, min(60, limit))]
    if not todo:
        raise ValueError("Every sub-topic your verified books cover already has these maps.")
    asyncio.get_event_loop().create_task(_run_job(todo, force))
    return {"started": len(todo)}


def admin_save(map_id: int, lines: list[str] | None, status: str, reviewer: str) -> dict:
    m = get(map_id)
    sets, vals = [], []
    if lines is not None:
        clean = [l.rstrip() for l in lines if l.strip()]
        if not _enough(m["kind"], clean):
            raise ValueError("That leaves too little to ask a question on. Keep at least a few lines, or remove the map instead.")
        try:
            _nodes(m["kind"], clean)
        except Exception:
            raise ValueError("Those lines could not be read. Keep the same layout: one box per line, two spaces to go one level in.")
        sets += ["lines=?", "edited=?"]
        vals += [json.dumps(clean), time.time()]
    if status:
        if status not in ("draft", "approved", "hidden"):
            raise ValueError("Unknown status.")
        if status == "approved" and not reviewer.strip():
            raise ValueError("Give your name: a map is approved by a named person.")
        sets += ["status=?", "reviewer=?"]
        vals += [status, reviewer.strip()[:60] if status == "approved" else ""]
    if sets:
        store.x(f"UPDATE mq_map SET {', '.join(sets)} WHERE id=?", tuple(vals) + (map_id,))
    return get(map_id)


def admin_delete(map_id: int) -> dict:
    get(map_id)
    store.x("DELETE FROM mq_map WHERE id=?", (map_id,))
    return {"ok": True}


def summary() -> dict:
    c = Counter(r["status"] for r in store.q("SELECT status FROM mq_map"))
    return {"draft": c["draft"], "approved": c["approved"], "hidden": c["hidden"]}


router = APIRouter()


class MakeIn(BaseModel):
    owner: str
    kind: str
    subject: str = ""
    skill: str = ""


class AnsIn(BaseModel):
    owner: str
    token: str
    picks: dict[str, str] = {}


class BuildIn(BaseModel):
    subject: str = ""
    skill: str = ""
    name: str = ""
    kinds: list[str] = []
    limit: int = 12
    force: bool = False


class SaveIn(BaseModel):
    lines: list[str] | None = None
    status: str = ""
    reviewer: str = ""


def _g(fn, *a, **k):
    try:
        return fn(*a, **k)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/api/mapq/subjects")
def r_subjects():
    return subjects()


@router.post("/api/mapq/next")
async def r_next(body: MakeIn):
    try:
        return await make(body.owner, body.kind, body.subject, body.skill)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/api/mapq/answer")
def r_answer(body: AnsIn):
    return _g(answer, body.owner, body.token, body.picks)


@router.get("/api/admin/mapq")
def r_admin(subject: str = "", kind: str = "", status: str = "", offset: int = 0):
    return _g(admin_list, subject, kind, status, offset)


@router.get("/api/admin/mapq/topics")
def r_topics(subject: str):
    return _g(admin_topics, subject)


@router.post("/api/admin/mapq/build")
async def r_build(body: BuildIn):
    return _g(admin_build, body.subject, body.skill, body.name, body.kinds, body.limit, body.force)


@router.post("/api/admin/mapq/{map_id}")
def r_save(map_id: int, body: SaveIn):
    return _g(admin_save, map_id, body.lines, body.status, body.reviewer)


@router.delete("/api/admin/mapq/{map_id}")
def r_delete(map_id: int):
    return _g(admin_delete, map_id)
