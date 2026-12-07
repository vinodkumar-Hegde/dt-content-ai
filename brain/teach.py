"""The teaching engine: what to do when a student asks for help, and what to bring back for revision.

Who decides what:
  * The books decide the medicine. Every explanation comes from `kb.answer(..., verified_only=True)`: passages of files a named
    person has verified, a second model pass that judges the draft, and a check in code of every sentence against its passages.
  * Code decides the teaching step. `decide()` is a short ordered list of rules an admin can read and switch off. The model is
    never asked what to do next, whether an answer counts, or what a student knows.
  * The model only words an explanation that the passages support, and (for essays) says which listed point a paragraph covers.

Nothing a student types, saves or uploads here is added to the shared books or to any training data.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import statistics
import time
import uuid

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import adaptive, kag, kb, llm, migrate
from .config import CFG
from .memory import store
from .tests import _owner

migrate.run()

DAY = 86400.0
REV_GAPS = [1, 3, 7, 16, 35, 75]                # days until a saved item comes back, by how many times it has been recalled

# ---------------------------------------------------------------- the rules, in the order they are tried
RULES = [
    {"id": "direct", "action": "answer", "text": "The student asked a direct question: answer it from the verified books, then offer a check."},
    {"id": "clarify", "action": "clarify", "text": "A wrong answer can have several causes: ask once (optional) which two options the student was deciding between. Never assume the cause from one wrong answer."},
    {"id": "compare", "action": "compare", "text": "The student named two options: explain the exact difference between those two."},
    {"id": "prerequisite", "action": "prerequisite", "text": "A topic marked as needed first is not yet known: teach that one topic and offer a short check on it."},
    {"id": "visual", "action": "image", "text": "The difficulty is visual and a verified figure exists: give an image task on that figure."},
    {"id": "guess", "action": "check", "text": "Right answer but the student says it was a guess: keep the answer as given and offer an independent check."},
    {"id": "explain", "action": "explain", "text": "Otherwise: explain why the expected answer is right, from the verified books."},
]
AFTER = [
    {"id": "followup", "text": "After teaching, offer a different question on the same topic that the student has never seen (reviewed questions first). If there is none, record that transfer was not assessed."},
    {"id": "retention", "text": "When a saved item comes due, let the student recall it first, then check with a fresh question where one exists."},
]


def rules() -> list[dict]:
    off = set(store.kv_get("teach_rules_off", []) or [])
    return [{**r, "on": r["id"] not in off, "fixed": r["id"] in ("direct", "explain")} for r in RULES]


def set_rule(rid: str, on: bool) -> None:
    if rid in ("direct", "explain") or rid not in {r["id"] for r in RULES}:
        raise ValueError("That rule cannot be switched.")
    off = set(store.kv_get("teach_rules_off", []) or [])
    off.discard(rid) if on else off.add(rid)
    store.kv_set("teach_rules_off", sorted(off))


def decide(ctx: dict, off: set[str] | None = None) -> tuple[str, str]:
    """The teaching step for a request, and the rule that chose it. Pure: the same facts always give the same step."""
    off = set(store.kv_get("teach_rules_off", []) or []) if off is None else off
    req = ctx.get("request", "")
    if req == "direct":
        return "answer", "direct"
    if req == "mistake" and ctx.get("wrong") and not ctx.get("options_named") and ctx.get("n_options", 0) >= 3 and "clarify" not in off:
        return "clarify", "clarify"
    if ctx.get("options_named") and "compare" not in off:
        return "compare", "compare"
    if ctx.get("missing_prereq") and req in ("mistake", "explain") and "prerequisite" not in off:
        return "prerequisite", "prerequisite"
    if (req == "visual" or ctx.get("visual_item")) and ctx.get("has_figure") and "visual" not in off:
        return "image", "visual"
    if req == "guess" and not ctx.get("wrong") and "guess" not in off:
        return "check", "guess"
    return "explain", "explain"


# ---------------------------------------------------------------- evidence
def _opt(q: dict, letter: str) -> str:
    return next((o[1] for o in q["options"] if str(o[0]).upper() == (letter or "").upper()[:1]), "")


def _cites(found: dict) -> list[dict]:
    return [{"n": c["n"], "doc_id": c["doc_id"], "doc": c["doc"], "loc": c["loc"], "quote": c["quote"], "verified_source": bool(c.get("verified"))} for c in found.get("cites", [])]


def _figs(found: dict) -> list[dict]:
    return [{"id": f["id"], "image": f["image"], "caption": f.get("caption", ""), "labels": f.get("labels", []), "doc": f.get("doc", ""), "loc": f.get("loc", "")}
            for f in (found.get("figures") or []) if f.get("verified", True)]


async def _from_books(question: str, subject: str) -> tuple[dict, int]:
    """An answer from verified files only. Returns the result and how many model calls it cost (0 when it was already worked out)."""
    found = await kb.answer(question, [subject] if subject else None, verified_only=True, model=CFG["answer_model"])
    return found, 0 if found.get("cached") else 2


async def _figure_for(subject: str, text: str) -> dict | None:
    """The labelled figure from a verified book that best matches the words, found the same way passages are."""
    try:
        hits = await kb.retrieve(text, [subject] if subject else None, verified_only=True)
        figs = kb._figures(hits, [], text)
    except Exception:
        figs = []
    for f in figs:
        if f.get("labels") and f.get("verified", True):
            return {"id": f["id"], "image": f["image"], "caption": f.get("caption", ""), "labels": f["labels"], "doc": f.get("doc", ""), "loc": f.get("loc", "")}
    return None


def _missing_prereq(owner: str, skill: str) -> dict | None:
    sk = adaptive.tree()["skills"]
    for p in adaptive._prereqs().get(skill, []):
        if p in sk and not store.q("SELECT 1 FROM ad_state WHERE owner=? AND skill=? AND stage>=1", (owner, p)):
            return sk[p]
    return None


# ---------------------------------------------------------------- help
class HelpIn(BaseModel):
    owner: str
    key: str                      # made once by the page for each press of a button: the same key always gets the same reply
    request: str                  # direct | mistake | explain | compare | simpler | visual | apply | guess
    sid: str = ""
    qid: int = 0
    attempt: int = 0
    a: str = ""
    b: str = ""
    text: str = ""
    subject: str = ""
    prev: int = 0                 # an earlier help reply this one builds on (for "simpler")


async def help_(b: HelpIn) -> dict:
    owner = _owner(b.owner)
    key = re.sub(r"[^A-Za-z0-9_-]", "", b.key)[:64]
    if not key:
        raise ValueError("Missing request key.")
    old = store.q("SELECT id, owner, reply FROM tc_help WHERE key=?", (key,))
    if old:
        if old[0]["owner"] != owner:
            raise ValueError("That request belongs to someone else.")
        return {**json.loads(old[0]["reply"]), "id": old[0]["id"], "repeat_request": True}
    t0 = time.time()
    q = adaptive.get_q(b.qid) if b.qid else None
    skill, subject = "", b.subject
    picked = ""
    if q:
        row = store.q("SELECT skill, subject, pick, ok FROM ad_log WHERE owner=? AND qid=? ORDER BY id LIMIT 1", (owner, b.qid))
        if not row:
            raise ValueError("Answer the question first, then ask for help with it.")       # help never reveals a key before the first, unaided answer is recorded
        skill, subject, picked = row[0]["skill"], row[0]["subject"], row[0]["pick"]
        wrong = not row[0]["ok"]
    else:
        wrong = False
    named = bool(q and b.a and b.b and b.a != b.b and _opt(q, b.a) and _opt(q, b.b))
    pre = _missing_prereq(owner, skill) if skill else None
    stype = store.q("SELECT skilltype FROM tc_item WHERE qid=? AND status='reviewed'", (b.qid,)) if q else []
    fig = await _figure_for(subject, (q["stem"] + " " + _opt(q, q["answer"])) if q else b.text) if (b.request == "visual" or (stype and stype[0]["skilltype"] == "visual")) else None
    ctx = {"request": "compare" if named and b.request in ("mistake", "compare") else b.request, "wrong": wrong, "options_named": named and b.request in ("mistake", "compare"),
           "n_options": len(q["options"]) if q else 0, "missing_prereq": pre["topic"] if pre else "", "has_figure": bool(fig), "visual_item": bool(stype and stype[0]["skilltype"] == "visual")}
    action, rule = decide(ctx)
    reply: dict = {"action": action, "rule": rule, "rule_text": next(r["text"] for r in RULES if r["id"] == rule), "text": "", "cites": [], "figures": [], "abstained": False,
                   "skill": skill, "subject": subject, "topic": adaptive.tree()["skills"].get(skill, {}).get("topic", ""), "qid": b.qid, "note": ""}
    calls, status, ask = 0, "ok", ""
    if b.request == "simpler" and b.prev:
        reply, calls = await _simpler(owner, b.prev, reply)
        action, rule = reply["action"], reply["rule"]
    elif b.request == "apply":
        action, rule = "apply", "followup"
        reply.update(action=action, rule=rule, rule_text=AFTER[0]["text"], text="")
    elif action == "clarify":
        reply["options"] = q["options"]; reply["picked"] = picked; reply["key_letter"] = q["answer"]
        reply["text"] = "Which two options were you deciding between? Choose them and the explanation will be about exactly that difference. Or skip this."
    elif action == "check":
        if b.attempt:
            store.x("UPDATE ad_log SET guessed=1 WHERE id=? AND owner=? AND qid=?", (b.attempt, owner, b.qid))     # the answer itself is left exactly as given
        reply["text"] = "Noted as a guess. Your answer stays as it was. One fresh question on the same topic will show whether you know it."
    elif action == "image":
        reply["figures"] = [fig]
        reply["text"] = "Cover the labels. Name each numbered or lettered structure in this figure from memory, then reveal the labels printed in the book."
        reply["cites"] = [{"n": 1, "doc": fig["doc"], "loc": fig["loc"], "quote": fig["caption"], "doc_id": 0, "verified_source": True}]
    else:
        if action == "answer":
            ask = b.text.strip()
            if len(ask) < 8:
                raise ValueError("Type your doubt in a sentence.")
        elif action == "compare":
            ask = f"What is the difference between {_opt(q, b.a)} and {_opt(q, b.b)}? Asked about: {q['stem']}"
            reply["compared"] = [_opt(q, b.a), _opt(q, b.b)]
        elif action == "prerequisite":
            ask = f"Explain the essentials of {pre['topic']} ({pre['subject']})."
            reply["prerequisite"] = {"skill": pre["key"], "topic": pre["topic"]}
        else:
            if not q:
                raise ValueError("There is no question to explain.")
            ask = f"{q['stem']} The expected answer is: {_opt(q, q['answer'])}. Explain why this is the answer."
        found, calls = await _from_books(ask, subject or (pre["subject"] if pre else ""))
        reply["cites"], reply["figures"] = _cites(found), _figs(found)[:1]
        if found.get("abstained") and found.get("reasoned"):
            status = "insufficient"                                 # reasoned as far as the books allow, with no answer letter: shown as it is
            reply["abstained"] = True
            kb.log_gap(ask[:400])
            reply["text"] = found["answer"]
            reply["reasoned"] = found["reasoned"]
            reply["note"] = "The reasoning could not be completed from your verified books, so no answer is given. It has been sent to the faculty."
        elif found.get("abstained"):
            status = "insufficient"
            reply["abstained"] = True
            kb.log_gap(ask)                                         # goes to the admin's list of doubts the books could not answer
            reply["text"] = ""
            reply["note"] = "Your verified books do not contain a supported explanation for this. It has been sent to the faculty."
            if q:
                reply["supported"] = f"What can be said: the question bank's key is {q['answer']}. {_opt(q, q['answer'])}. The key gives the expected answer; it does not by itself explain the other options."
        else:
            reply["text"] = found["answer"]
            if found.get("worked"):
                reply["worked"] = found["worked"]
            if found.get("reasoned"):
                reply["reasoned"] = found["reasoned"]
    # what next: a fresh question on the same topic, or an honest note that there is none
    if skill and action not in ("clarify",):
        item, note = adaptive.followup_item(owner, skill, b.qid, "application" if action == "apply" else "")
        reply["followup"] = note
        if action == "apply" and not item:
            reply["text"] = "There is no reviewed application-type question on this topic that you have not seen yet."
        elif action == "apply":
            reply["text"] = "An exam-style question that applies this topic."
        if not item and action != "apply":
            reply["followup"]["transfer"] = "not assessed"
    reply["src_version"] = kb._kb_version()
    ms = int((time.time() - t0) * 1000)
    evidence = [{"doc": c["doc"], "loc": c["loc"], "doc_id": c.get("doc_id", 0)} for c in reply["cites"]] + [{"figure": f["id"]} for f in reply["figures"] if f]
    detail = {"a": b.a, "b": b.b, "text": b.text[:500], "attempt": b.attempt, "ctx": ctx, "asked_books": ask, "prev": b.prev}
    store.x("INSERT OR IGNORE INTO tc_help(key,owner,sid,qid,skill,request,detail,action,rule,evidence,reply,status,ms,calls,src_version,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, owner, b.sid, b.qid, skill, b.request, json.dumps(detail), action, rule, json.dumps(evidence), json.dumps(reply), status, ms, calls, reply["src_version"], time.time()))
    hid = store.q("SELECT id FROM tc_help WHERE key=?", (key,))[0]["id"]
    return {**reply, "id": hid, "ms": ms, "calls": calls}


SIMPLER = """Rewrite the explanation below in simpler words for a first-year medical student. Short sentences.
Rules: use ONLY the facts in the explanation. Do not add any fact, name, number or example. Keep every [n] marker with its sentence.

EXPLANATION:
{text}"""


async def _simpler(owner: str, prev: int, reply: dict) -> tuple[dict, int]:
    r = store.q("SELECT reply, evidence FROM tc_help WHERE id=? AND owner=?", (prev, owner))
    if not r:
        raise ValueError("That explanation was not found.")
    base = json.loads(r[0]["reply"])
    if not base.get("text") or base.get("abstained"):
        raise ValueError("There is no supported explanation to simplify.")
    out = await llm.chat(SIMPLER.format(text=base["text"]), model=CFG["answer_model"], temperature=0.2, max_tokens=700)
    evidence = base["text"] + " " + " ".join(c.get("quote", "") for c in base.get("cites", []))
    sentences = [s for s in re.split(r"(?<=[.!?])\s+", out.strip()) if s.strip()]
    kept = [s for s in sentences if kb._grounded(s, evidence, "")]                # a simpler sentence that brings in a new number or term is dropped
    new = {**base, "action": "simpler", "rule": "explain", "rule_text": "The same supported explanation, reworded more simply. Sentences that added anything new were removed."}
    if len(kept) >= max(1, len(sentences) // 2):
        new["text"] = " ".join(kept)
        new["note"] = "" if len(kept) == len(sentences) else "Some reworded sentences were removed because they said more than the source."
    else:
        new["note"] = "A simpler wording could not be checked against the source, so the original explanation is shown."
    return new, 1


# ---------------------------------------------------------------- lessons before a task: what the exam asks most, taught from the books
_menu_cache: dict[str, tuple] = {}
_PLAIN = set("nerve nerves muscle muscles artery arteries vein veins bone bones joint joints patient injury fracture lesion structure region surface"
             " anterior posterior lateral medial superior inferior upper lower right left limb pain skin blood body side"
             " paralysis pressure contraction stimulation weakness function movement damage disease treatment diagnosis".split()) | {"nerve supply", "blood supply", "blood flow"}


def lesson_menu(skill: str) -> list[dict]:
    """The named things this topic's exam questions ask about most, counted from the question bank, kept only where the verified books say
    something about them. This is the list a student chooses a lesson from."""
    sk = adaptive._skill(skill)
    ids = adaptive.pool(skill)
    stamp = (len(ids), store.q("SELECT COUNT(*) FROM kg_edges")[0][0], kb._kb_version(), store.kv_get("cur_sub_rev", 0))
    if skill in _menu_cache and _menu_cache[skill][0] == stamp:
        return _menu_cache[skill][1]
    count: dict[int, int] = {}
    names: dict[int, str] = {}
    where: dict[int, set[int]] = {}
    for a in range(0, min(len(ids), 900), 300):
        part = ids[a:a + 300]
        for r in store.q(f"SELECT id, stem, options, answer FROM questions WHERE id IN ({','.join('?' * len(part))})", part):
            for nid, name, _ in {e[0]: e for e in kag.entities(_qa(r))}.values():
                if len(name) < 6 or name in _PLAIN or (" " not in name and len(name) < 8):
                    continue
                count[nid] = count.get(nid, 0) + 1; names[nid] = name; where.setdefault(nid, set()).add(r["id"])
    out, qids = [], {}
    for nid, c in sorted(count.items(), key=lambda kv: -kv[1]):
        if c < 3 or len(out) >= 16:
            break
        ok = store.q("SELECT COUNT(DISTINCT e.chunk_id) FROM kg_edges e JOIN kb_docs d ON d.id=e.doc_id WHERE (e.src=? OR e.dst=?) AND d.verified=1", (nid, nid))[0][0]
        if ok < 2:
            continue                                # the books say too little about it for a lesson
        out.append({"name": names[nid], "asked": c, "passages": ok}); qids[names[nid]] = where[nid]
    allq = {names[n]: where[n] for n in where}
    from . import structure
    out, qids = structure.apply_subs(skill, out, qids, allq)     # sub-topics a person added or removed in the course map
    _menu_cache[skill] = (stamp, out, qids, allq)                # the last holds every named thing, not only the listed ones
    return out


def _qa(r) -> str:
    try:
        ans = next((o[1] for o in json.loads(r["options"] or "[]") if str(o[0]).upper() == (r["answer"] or "").upper()[:1]), "")
    except Exception:
        ans = ""
    return f"{r['stem']} {ans}"


class LessonIn(BaseModel):
    owner: str
    key: str
    skill: str
    name: str


async def lesson(b: LessonIn) -> dict:
    owner = _owner(b.owner)
    key = re.sub(r"[^A-Za-z0-9_-]", "", b.key)[:64]
    old = store.q("SELECT id, owner, reply FROM tc_help WHERE key=?", (key,)) if key else []
    if old:
        if old[0]["owner"] != owner:
            raise ValueError("That request belongs to someone else.")
        return {**json.loads(old[0]["reply"]), "id": old[0]["id"], "repeat_request": True}
    sk = adaptive._skill(b.skill)
    menu = {m["name"]: m for m in lesson_menu(b.skill)}
    if b.name not in menu:
        raise ValueError("Choose one of the listed lessons.")
    t0 = time.time()
    ask = f"Describe the {b.name}: what it is, its structure and relations, and what it does."
    found, calls = await _from_books(ask, "")           # every verified book, whatever subject it was filed under: anatomy is also taught in the physiology texts
    reply = {"action": "lesson", "rule": "lesson", "rule_text": "A lesson the student chose before starting a task, taught from the verified books.", "text": "", "cites": _cites(found),
             "figures": _figs(found)[:1], "abstained": bool(found.get("abstained")), "skill": b.skill, "subject": sk["subject"], "topic": sk["topic"], "qid": 0, "note": "", "lesson": b.name, "asked": menu[b.name]["asked"]}
    status = "ok"
    if found.get("abstained"):
        status = "insufficient"; kb.log_gap(ask)
        reply["note"] = "Your verified books do not contain a supported lesson on this. It has been sent to the faculty."
    else:
        reply["text"] = found["answer"]
    item, note = adaptive.followup_item(owner, b.skill, 0, only=_menu_cache[b.skill][2].get(b.name, set()))
    reply["followup"] = note if item else {**note, "transfer": "not assessed"}
    reply["src_version"] = kb._kb_version()
    ms = int((time.time() - t0) * 1000)
    store.x("INSERT OR IGNORE INTO tc_help(key,owner,sid,qid,skill,request,detail,action,rule,evidence,reply,status,ms,calls,src_version,created) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (key, owner, "", 0, b.skill, "lesson", json.dumps({"lesson": b.name, "asked_books": ask, "ctx": {"request": "lesson", "asked_in_exam_questions": menu[b.name]["asked"]}}), "lesson", "lesson",
             json.dumps([{"doc": c["doc"], "loc": c["loc"], "doc_id": c.get("doc_id", 0)} for c in reply["cites"]] + [{"figure": f["id"]} for f in reply["figures"]]),
             json.dumps(reply), status, ms, calls, reply["src_version"], time.time()))
    return {**reply, "id": store.q("SELECT id FROM tc_help WHERE key=?", (key,))[0]["id"], "ms": ms, "calls": calls}


class FollowIn(BaseModel):
    owner: str
    help_id: int = 0
    rev_id: int = 0


def followup(b: FollowIn) -> dict:
    """Open the fresh question that was offered after help (or after a revision). It runs beside the student's task, which stays where it was."""
    owner = _owner(b.owner)
    only = None
    if b.help_id:
        h = store.q("SELECT * FROM tc_help WHERE id=? AND owner=?", (b.help_id, owner))
        if not h:
            raise ValueError("That explanation was not found.")
        reply, detail = json.loads(h[0]["reply"]), json.loads(h[0]["detail"])
        skill, avoid, parent = h[0]["skill"], h[0]["qid"], h[0]["sid"] or f"help:{b.help_id}"
        if detail.get("followup_sid"):
            return adaptive.resume(owner, detail["followup_sid"])
        want = "application" if h[0]["action"] == "apply" else ""
        if h[0]["action"] == "lesson":                 # after a lesson: a question that asks about the thing just taught
            lesson_menu(skill)
            only, avoid, parent = _menu_cache[skill][2].get(detail.get("lesson", ""), set()), 0, f"lesson:{b.help_id}"
    else:
        r = store.q("SELECT * FROM tc_rev WHERE id=? AND owner=?", (b.rev_id, owner))
        if not r:
            raise ValueError("That saved item was not found.")
        skill, avoid, parent, want = r[0]["skill"], json.loads(r[0]["ref"]).get("qid", 0), f"rev:{b.rev_id}", ""
    if not skill:
        raise ValueError("This item is not linked to a topic, so there is no question to check it with.")
    item, note = adaptive.followup_item(owner, skill, avoid, want, only)
    if not item:
        raise ValueError(note.get("reason", "No fresh question is available."))
    out = adaptive.start(owner, "followup", skill, parent=parent, qid=item["id"])
    if b.help_id:
        detail["followup_sid"] = out["sid"]; detail["followup_reviewed"] = note.get("reviewed", False)
        store.x("UPDATE tc_help SET detail=? WHERE id=?", (json.dumps(detail), b.help_id))
    out["reviewed"] = note.get("reviewed", False)
    return out


# ---------------------------------------------------------------- personal revision
class SaveIn(BaseModel):
    owner: str
    kind: str                     # mcq | doubt | topic | image | essay
    prompt: str = ""              # the student's own words: what they want to be asked
    note: str = ""                # the student's own note, always shown as theirs
    qid: int = 0
    help_id: int = 0
    skill: str = ""
    figure: int = 0
    essay_id: int = 0


def save(b: SaveIn) -> dict:
    owner = _owner(b.owner)
    if b.kind not in ("mcq", "doubt", "topic", "image", "essay"):
        raise ValueError("Unknown kind of item.")
    ref = {k: v for k, v in (("qid", b.qid), ("help_id", b.help_id), ("figure", b.figure), ("essay_id", b.essay_id)) if v}
    skill = b.skill
    if b.help_id:
        h = store.q("SELECT skill, qid FROM tc_help WHERE id=? AND owner=?", (b.help_id, owner))
        if not h:
            raise ValueError("That explanation was not found.")
        skill = skill or h[0]["skill"]; ref.setdefault("qid", h[0]["qid"]) if h[0]["qid"] else None
    if b.qid and not skill:
        r = store.q("SELECT skill FROM ad_log WHERE owner=? AND qid=? LIMIT 1", (owner, b.qid))
        skill = r[0]["skill"] if r else ""
    if b.essay_id and not store.q("SELECT 1 FROM tc_essay WHERE id=? AND owner=?", (b.essay_id, owner)):
        raise ValueError("That essay was not found.")
    prompt = b.prompt.strip()[:400]
    if not prompt:
        if b.qid:
            prompt = (adaptive.get_q(b.qid) or {}).get("stem", "")[:300]
        elif skill:
            prompt = "Recall the key points of " + adaptive.tree()["skills"].get(skill, {}).get("topic", "this topic")
    if not prompt:
        raise ValueError("Write what you want to be asked when this comes back.")
    same = store.q("SELECT id FROM tc_rev WHERE owner=? AND kind=? AND ref=? AND archived=0", (owner, b.kind, json.dumps(ref, sort_keys=True)))
    now = time.time()
    if same and ref:
        store.x("UPDATE tc_rev SET prompt=?, note=? WHERE id=?", (prompt, b.note.strip()[:2000], same[0]["id"]))
        return {"id": same[0]["id"], "already": True}
    store.x("INSERT INTO tc_rev(owner,kind,prompt,note,ref,skill,due,stage,created) VALUES(?,?,?,?,?,?,?,?,?)",
            (owner, b.kind, prompt, b.note.strip()[:2000], json.dumps(ref, sort_keys=True), skill, now + REV_GAPS[0] * DAY, 0, now))
    return {"id": store.q("SELECT last_insert_rowid()")[0][0], "already": False, "due": now + REV_GAPS[0] * DAY}


def _rev_row(r) -> dict:
    d = dict(r); d["ref"] = json.loads(d["ref"] or "{}"); d["tries"] = json.loads(d["tries"] or "[]")
    d["topic"] = adaptive.tree()["skills"].get(d["skill"], {}).get("topic", "")
    return d


def revision(owner: str, soon: bool = False) -> dict:
    owner = _owner(owner)
    now = time.time()
    rows = [_rev_row(r) for r in store.q("SELECT * FROM tc_rev WHERE owner=? AND archived=0 ORDER BY due", (owner,))]
    for r in rows:
        r["tries"] = len(r["tries"])
    return {"due": [r for r in rows if r["due"] <= now or soon], "later": [] if soon else [r for r in rows if r["due"] > now], "progress": progress(owner)}


def _mine(owner: str, rid: int) -> dict:
    r = store.q("SELECT * FROM tc_rev WHERE id=? AND owner=?", (rid, _owner(owner)))
    if not r:
        raise LookupError("That saved item was not found.")           # also the answer when it exists but belongs to another student
    return _rev_row(r[0])


class TryIn(BaseModel):
    owner: str
    recall: str = ""


def rev_try(rid: int, b: TryIn) -> dict:
    """The student writes what they remember; only then is the stored answer shown."""
    r = _mine(b.owner, rid)
    r["tries"].append({"at": time.time(), "recall": b.recall.strip()[:3000], "grade": ""})
    store.x("UPDATE tc_rev SET tries=?, last=? WHERE id=?", (json.dumps(r["tries"]), time.time(), rid))
    ref, out = r["ref"], {"id": rid, "kind": r["kind"], "prompt": r["prompt"], "my_note": r["note"], "my_recall": b.recall.strip(), "verified": None, "question": None, "figure": None, "essay": None}
    if ref.get("help_id"):
        h = store.q("SELECT reply FROM tc_help WHERE id=? AND owner=?", (ref["help_id"], r["owner"]))
        if h:
            rep = json.loads(h[0]["reply"])
            out["verified"] = {"text": rep.get("text", ""), "cites": rep.get("cites", []), "abstained": rep.get("abstained", False), "note": rep.get("note", "")}
            if rep.get("figures"):
                out["figure"] = rep["figures"][0]
    if ref.get("qid"):
        q = adaptive.get_q(ref["qid"])
        if q:
            out["question"] = {"stem": q["stem"], "options": q["options"], "answer": q["answer"], "explanation": q.get("explanation", ""), "reviewed": bool(adaptive.reviewed_ids([q["id"]]))}
    if ref.get("essay_id"):
        e = store.q("SELECT result FROM tc_essay WHERE id=? AND owner=?", (ref["essay_id"], r["owner"]))
        if e:
            res = json.loads(e[0]["result"]); out["essay"] = {"question": res.get("question", ""), "points": res.get("points", []), "score": res.get("score"), "marks": res.get("marks")}
    item, note = (adaptive.followup_item(r["owner"], r["skill"], ref.get("qid", 0)) if r["skill"] else (None, {"available": False, "reason": "Not linked to a topic."}))
    out["fresh_check"] = note
    return out


class GradeIn(BaseModel):
    owner: str
    grade: str                    # got | partly | forgot  (the student's own judgement: it moves this item's date and nothing else)


def rev_grade(rid: int, b: GradeIn) -> dict:
    r = _mine(b.owner, rid)
    if b.grade not in ("got", "partly", "forgot"):
        raise ValueError("Unknown grade.")
    if not r["tries"] or r["tries"][-1].get("grade"):
        raise ValueError("Try to recall it first.")
    r["tries"][-1]["grade"] = b.grade
    stage = min(len(REV_GAPS) - 1, r["stage"] + 1) if b.grade == "got" else r["stage"] if b.grade == "partly" else 0
    due = time.time() + (REV_GAPS[stage] if b.grade != "forgot" else 1) * DAY
    store.x("UPDATE tc_rev SET tries=?, stage=?, due=? WHERE id=?", (json.dumps(r["tries"]), stage, due, rid))
    return {"id": rid, "due": due, "stage": stage}


def rev_delete(owner: str, rid: int) -> dict:
    _mine(owner, rid)
    store.x("UPDATE tc_rev SET archived=1 WHERE id=?", (rid,))
    return {"ok": True}


def progress(owner: str) -> dict:
    """What the evidence shows, kept apart: unaided first answers, fresh questions after help, and checks after a delay. Empty where there is no evidence."""
    owner = _owner(owner)
    one = lambda sql, a=(): store.q(sql, a)[0]
    ind = one("SELECT COUNT(*) n, COALESCE(SUM(ok),0) r FROM ad_log WHERE owner=? AND qid>0 AND helped=0 AND repeat=0 AND kind<>'followup'", (owner,))
    gui = one("SELECT COUNT(*) n FROM ad_log WHERE owner=? AND qid>0 AND (helped=1 OR repeat=1)", (owner,))
    aft = one("SELECT COUNT(*) n, COALESCE(SUM(l.ok),0) r FROM ad_log l JOIN ad_session s ON s.sid=l.sid WHERE l.owner=? AND s.kind='followup' AND s.parent NOT LIKE 'rev:%' AND l.repeat=0", (owner,))
    ret = one("SELECT COUNT(*) n, COALESCE(SUM(l.ok),0) r FROM ad_log l JOIN ad_session s ON s.sid=l.sid WHERE l.owner=? AND s.kind='followup' AND s.parent LIKE 'rev:%' AND l.repeat=0", (owner,))
    gue = one("SELECT COUNT(*) n FROM ad_log WHERE owner=? AND guessed=1", (owner,))
    return {"independent": dict(ind), "guided": gui["n"], "after_help": dict(aft), "delayed": dict(ret), "guessed": gue["n"]}


# ---------------------------------------------------------------- essays: a marking list from the books, then the student's answer marked against it
RUBRIC = """You are preparing a marking list for this MBBS university theory question.
QUESTION: {question}

Below are passages from the student's verified textbooks. List the separate points a full answer should contain, ONLY points that these passages state.
For each: the point as one plain sentence, the section of the answer it belongs under (for example Definition, Formation, Branches, Relations, Blood supply, Applied anatomy), and the number of the passage that states it.
Give 8 to 14 points, spread over every part the question asks for, drawing on as many different passages as state something relevant. Do not add anything the passages do not say.

PASSAGES:
{passages}"""
RUBRIC_SCHEMA = {"type": "object", "properties": {"points": {"type": "array", "items": {"type": "object", "properties": {
    "point": {"type": "string"}, "section": {"type": "string"}, "source": {"type": "integer"}}, "required": ["point", "section", "source"]}}}, "required": ["points"]}
MARK = """A student wrote the answer below to an MBBS theory question. For each numbered marking point, decide whether the student's answer states it.
Judge the meaning, not the wording: the student may use different words, a list, or a shorter form.
"yes" = the student states this fact (a small missing detail still counts as yes); "partly" = only part of the fact is there; "no" = absent or wrong.
For "yes" or "partly", copy the exact words from the STUDENT'S ANSWER that show it (a short phrase, copied letter for letter). For "no", leave the quote empty.

MARKING POINTS:
{points}

STUDENT'S ANSWER:
{text}"""
MARK_SCHEMA = {"type": "object", "properties": {"marks": {"type": "array", "items": {"type": "object", "properties": {
    "i": {"type": "integer"}, "covered": {"type": "string", "enum": ["yes", "partly", "no"]}, "quote": {"type": "string"}}, "required": ["i", "covered", "quote"]}}}, "required": ["marks"]}


def _support(point: str, passage: str) -> float:
    """How much of a marking point is in a passage, by its words: every number must be there, and this is the share of its longer words that are.
    Looser than the check on explanations (a marking point is a paraphrase), which is why a marking list stays a draft until a person reviews it."""
    text = passage.lower()
    if any(n not in text for n in re.findall(r"\d+(?:\.\d+)?", point)):
        return 0.0
    words = [w for w in re.findall(r"[a-z]+", point.lower()) if len(w) >= 5]
    if not words:
        return 0.0
    return sum(w[:6] in text for w in words) / len(words)


def _parts(question: str) -> list[str]:
    """The headings an essay question asks for, e.g. 'under the headings: formation, branches and applied anatomy'."""
    m = re.search(r"headings?\s*:?\s*(.+)$", question, re.I) or re.search(r"(?:under|with reference to|regarding)\s*:?\s*(.+)$", question, re.I)
    return [p for p in (x.strip(" .") for x in re.split(r",|;|\band\b", m.group(1))) if 3 < len(p) < 60][:5] if m else []


def _qnorm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", s.lower()))[:300]


class RubricIn(BaseModel):
    question: str
    subject: str = ""
    marks: int = 10


async def rubric(b: RubricIn, rebuild: bool = False) -> dict:
    question = b.question.strip()
    if len(question) < 12:
        raise ValueError("Type the full essay question.")
    qn = _qnorm(question)
    old = store.q("SELECT * FROM tc_rubric WHERE qnorm=?", (qn,))
    if old and not rebuild and (old[0]["status"] == "reviewed" or old[0]["src_version"] == kb._kb_version()):
        return _rubric_out(old[0])
    subs = [b.subject] if b.subject else None
    hits = [h for h in await kb.retrieve(question, subs, verified_only=True) if not h.get("img")][:6]
    m = re.search(r"headings?\s*:?\s*(.+)$", question, re.I) or re.search(r"(?:under|with reference to|regarding)\s*:?\s*(.+)$", question, re.I)
    parts = [p.strip(" .") for p in re.split(r",|;|\band\b", m.group(1))] if m else []
    lead = re.split(r"\b(?:under|with reference to|regarding)\b", re.sub(r"^(describe|discuss|write (?:a |an )?(?:short )?(?:note|essay) on|explain|enumerate)\s+", "", question, flags=re.I), flags=re.I)[0].strip(" .:")
    seen = {h["id"] for h in hits}
    for part in [p for p in parts if 3 < len(p) < 60][:5]:           # one more search per heading, so every part of the question has passages to draw on
        for h in [h for h in await kb.retrieve(f"{part} of the {lead}", subs, verified_only=True) if not h.get("img") and h["id"] not in seen][:2]:
            seen.add(h["id"]); hits.append(h)
    hits = hits[:12]
    if len(hits) < 2:
        kb.log_gap(question)
        raise LookupError("Your verified books do not cover this question well enough to mark an essay on it. It has been sent to the faculty.")
    passages = "\n\n".join(f"[{i + 1}] ({h['doc']}, {h['loc']}) {h['text'][:900]}" for i, h in enumerate(hits))
    got = await llm.chat_json(RUBRIC.format(question=question, passages=passages), RUBRIC_SCHEMA, model=CFG["reason_model"], max_tokens=2200)
    points, dropped = [], []
    for p in got.get("points", []):
        n = int(p.get("source") or 0)
        if len(p.get("point", "")) < 12:
            continue
        order = ([hits[n - 1]] if 1 <= n <= len(hits) else []) + hits
        h = max(order, key=lambda x: _support(p["point"], x["text"]), default=None)        # the passage that really states it; a point no passage states is left out
        if h and _support(p["point"], h["text"]) < 0.75:
            h = None
        if not h or any(p["point"].strip().lower() == x["point"].lower() for x in points):
            dropped.append(p.get("point", "")[:160])
            continue
        points.append({"point": p["point"].strip(), "section": (p.get("section") or "").strip()[:40], "weight": 1, "doc": h["doc"], "doc_id": h["doc_id"], "loc": h["loc"], "quote": h["text"][:420]})
    if len(points) < 3:
        kb.log_gap(question)
        raise LookupError("Too few points could be supported from your verified books to mark this essay fairly. It has been sent to the faculty.")
    marks = max(2, min(20, int(b.marks or 10)))
    if old and old[0]["status"] != "reviewed":
        store.x("UPDATE tc_rubric SET points=?, src_version=?, marks=?, created=? WHERE id=?", (json.dumps(points), kb._kb_version(), marks, time.time(), old[0]["id"]))
    elif not old:
        store.x("INSERT INTO tc_rubric(qnorm,question,subject,marks,points,status,src_version,created) VALUES(?,?,?,?,?,?,?,?)",
                (qn, question, b.subject, marks, json.dumps(points), "draft", kb._kb_version(), time.time()))
    return {**_rubric_out(store.q("SELECT * FROM tc_rubric WHERE qnorm=?", (qn,))[0]), "built": {"passages": [f"{h['doc'][:30]} {h['loc']}" for h in hits], "proposed": len(got.get("points", [])), "dropped": dropped}}


def _rubric_out(r, full: bool = False) -> dict:
    pts = json.loads(r["points"] or "[]")
    d = {"id": r["id"], "question": r["question"], "subject": r["subject"], "marks": r["marks"], "status": r["status"], "reviewer": r["reviewer"], "n_points": len(pts),
         "sections": list(dict.fromkeys(p["section"] for p in pts if p["section"]))}
    have = " ".join(d["sections"]).lower()
    d["uncovered"] = [p for p in _parts(r["question"]) if p.lower().split()[0][:6] not in have]      # headings the question asks for that the books gave no points on
    if full:
        d["points"] = pts
    return d


class EssayIn(BaseModel):
    owner: str
    key: str
    rubric_id: int
    text: str
    drawing: str = ""             # the hand-drawn diagram, as a PNG data address; empty when nothing was drawn
    strokes: int = 0
    secs: float = 0
    limit: float = 0


def _save_drawing(data: str) -> str:
    """Keeps the student's diagram as a picture file; returns its address, or '' if there is none or it is not a PNG of sensible size."""
    import base64
    from .modules import MEDIA
    head = "data:image/png;base64,"
    if not data.startswith(head) or len(data) > 4_000_000:
        return ""
    try:
        raw = base64.b64decode(data[len(head):], validate=True)
    except Exception:
        return ""
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or len(raw) < 2000:
        return ""
    name = f"essay-{uuid.uuid4().hex[:16]}.png"
    (MEDIA / name).write_bytes(raw)
    return f"/media/{name}"


def _structure(text: str, marks: int) -> list[dict]:
    """Checks done by counting, not by a model."""
    words = len(re.findall(r"\w+", text))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    heads = [ln for ln in lines if (len(ln) < 60 and (ln.endswith(":") or ln.isupper() or re.match(r"^(\d+[.)]|[A-Za-z][.)]|#+)\s", ln)))]
    bullets = [ln for ln in lines if re.match(r"^([-*•]|\d+[.)])\s", ln)]
    lo, hi = marks * 30, marks * 70
    out = [{"ok": lo <= words <= hi, "text": f"Length: {words} words. For {marks} marks aim for about {lo} to {hi}."},
           {"ok": len(heads) >= 3, "text": f"Headings: {len(heads)} found. Examiners mark faster when each part has its own heading."},
           {"ok": len(bullets) >= 3, "text": f"Points written as a list: {len(bullets)}. Lists make branches, causes and features easy to count."},
           {"ok": bool(re.search(r"\b(diagram|figure|fig\.|flow ?chart|table)\b", text, re.I)), "text": "A labelled diagram, flowchart or table: say where you would draw one. It often carries marks on its own."}]
    return out


async def essay_mark(b: EssayIn) -> dict:
    owner = _owner(b.owner)
    key = re.sub(r"[^A-Za-z0-9_-]", "", b.key)[:64]
    old = store.q("SELECT id, owner, result FROM tc_essay WHERE key=?", (key,)) if key else []
    if old:
        if old[0]["owner"] != owner:
            raise ValueError("That request belongs to someone else.")
        return {**json.loads(old[0]["result"]), "id": old[0]["id"], "repeat_request": True}
    r = store.q("SELECT * FROM tc_rubric WHERE id=?", (b.rubric_id,))
    if not r:
        raise ValueError("That question was not found.")
    text = b.text.strip()
    if len(re.findall(r"\w+", text)) < 40:
        raise ValueError("Write at least a few sentences before asking for it to be marked.")
    pts = json.loads(r[0]["points"])
    got = await llm.chat_json(MARK.format(points="\n".join(f"{i + 1}. {p['point']}" for i, p in enumerate(pts)), text=text[:9000]), MARK_SCHEMA, model=CFG["reason_model"], max_tokens=1800)
    by = {int(m.get("i") or 0): m for m in got.get("marks", [])}
    words = set(re.findall(r"[a-z0-9]+", text.lower()))
    total = sum(p.get("weight", 1) for p in pts) or 1
    earned, out_pts = 0.0, []
    for i, p in enumerate(pts, 1):
        m = by.get(i, {"covered": "no", "quote": ""})
        cov, quote = m.get("covered", "no"), re.sub(r"\s+", " ", (m.get("quote") or "").strip())
        qw = re.findall(r"[a-z0-9]+", quote.lower())
        if cov in ("yes", "partly") and (len(qw) < 2 or sum(w in words for w in qw) < 0.8 * len(qw)):
            cov, quote = "no", ""                                   # credit is given only where the model can point to the student's own words
        earned += p.get("weight", 1) * {"yes": 1.0, "partly": 0.5, "no": 0.0}[cov]
        out_pts.append({"point": p["point"], "section": p["section"], "covered": cov, "your_words": quote, "doc": p["doc"], "loc": p["loc"], "quote": p["quote"] if cov != "yes" else ""})
    prev = store.q("SELECT result FROM tc_essay WHERE owner=? AND rubric_id=? ORDER BY id DESC LIMIT 1", (owner, b.rubric_id))
    marks = r[0]["marks"]
    drawn = _save_drawing(b.drawing) if b.strokes >= 3 else ""
    structure = _structure(text, marks)
    if drawn:
        structure[-1] = {"ok": True, "text": "Diagram: drawn by hand. It is not marked automatically: compare it with the book's figure below."}
    try:
        fig = await _figure_for(r[0]["subject"], r[0]["question"])
    except Exception:
        fig = None
    res = {"question": r[0]["question"], "marks": marks, "score": round(marks * earned / total * 2) / 2, "points": out_pts, "structure": structure,
           "drawing": drawn, "figure": fig, "seconds": int(max(0, min(b.secs or 0, 7200))), "limit": int(b.limit or 0),
           "rubric_status": r[0]["status"], "reviewer": r[0]["reviewer"], "previous": json.loads(prev[0]["result"]).get("score") if prev else None,
           "attempt": store.q("SELECT COUNT(*) FROM tc_essay WHERE owner=? AND rubric_id=?", (owner, b.rubric_id))[0][0] + 1, "rubric_id": b.rubric_id}
    store.x("INSERT OR IGNORE INTO tc_essay(key,owner,rubric_id,text,result,created) VALUES(?,?,?,?,?,?)", (key, owner, b.rubric_id, text, json.dumps(res), time.time()))
    eid = store.q("SELECT id FROM tc_essay WHERE key=?", (key,))[0]["id"]
    return {**res, "id": eid}


def essays(owner: str) -> list[dict]:
    owner = _owner(owner)
    out = []
    for e in store.q("SELECT id, rubric_id, result, created FROM tc_essay WHERE owner=? ORDER BY id DESC LIMIT 30", (owner,)):
        res = json.loads(e["result"])
        out.append({"id": e["id"], "rubric_id": e["rubric_id"], "question": res.get("question", ""), "score": res.get("score"), "marks": res.get("marks"), "created": e["created"], "attempt": res.get("attempt")})
    return out


# ---------------------------------------------------------------- admin: the pilot unit, reviewed questions, corrections, the trace
def _mentions(topic: str, subject: str, figures: bool = False) -> int:
    words = [w for w in re.findall(r"[a-z]+", topic.lower()) if len(w) > 3 and w not in ("general", "system", "anatomy", "physiology")]
    if not words:
        return 0
    like = " AND ".join("lower(c.text) LIKE ?" for _ in words)
    return store.q(f"SELECT COUNT(*) FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE d.verified=1 AND d.status='ready' AND c.img{'<>' if figures else '='}'' AND c.subject=? AND {like}",
                   [subject, *[f"%{w}%" for w in words]])[0][0]


def _unit(skill: dict) -> dict:
    ids = adaptive.pool(skill["key"])
    rev = adaptive.reviewed_ids(ids)
    types = {r["skilltype"]: r["c"] for r in store.q(f"SELECT skilltype, COUNT(*) c FROM tc_item WHERE status='reviewed' AND skilltype<>'' AND qid IN ({','.join('?' * len(ids))}) GROUP BY skilltype", ids)} if ids else {}
    figs = _mentions(skill["topic"], skill["subject"], figures=True)
    return {"key": skill["key"], "topic": skill["topic"], "subject": skill["subject"], "questions": len(ids), "reviewed": len(rev), "types": types,
            "passages": _mentions(skill["topic"], skill["subject"]), "figures": figs,
            "prereqs": len(adaptive._prereqs().get(skill["key"], []))}


def pilot() -> dict:
    """The one unit the first release is built around, chosen from what actually exists, with what is still missing from it."""
    t = adaptive.tree()
    have = {r["subject"] for r in store.q("SELECT DISTINCT subject FROM kb_docs WHERE verified=1 AND status='ready'")}
    cands = [_unit(x) for s in t["subjects"] if s["subject"] in have for x in s["topics"]]
    cands.sort(key=lambda u: -(min(u["passages"], 150) * 2 + min(u["questions"], 400) + min(u["figures"], 60) * 3))
    chosen = store.kv_get("teach_pilot", "") or (cands[0]["key"] if cands else "")
    unit = next((u for u in cands if u["key"] == chosen), cands[0] if cands else None)
    missing = []
    if unit:
        if unit["reviewed"] < 30:
            missing.append(f"Reviewed questions: {unit['reviewed']} of at least 30. Until a doctor reviews questions, follow-ups use unreviewed bank questions and are marked so.")
        for k, name in (("recall", "recall"), ("visual", "visual identification"), ("application", "application")):
            if not unit["types"].get(k):
                missing.append(f"No reviewed question is tagged '{name}': that skill stays unknown for every student.")
        if not unit["prereqs"]:
            missing.append("No 'needs this first' links: the prerequisite rule cannot fire for this unit.")
        if not unit["figures"]:
            missing.append("No verified figure matches this topic: the image task cannot be offered.")
        n_rub = store.q("SELECT COUNT(*) FROM tc_rubric WHERE subject=? AND status='reviewed'", (unit["subject"],))[0][0]
        if not n_rub:
            missing.append("No essay marking list has been reviewed for this subject: essay marks are shown as unreviewed.")
        if not store.q("SELECT 1 FROM tc_eval WHERE status='reviewed' LIMIT 1"):
            missing.append("No faculty-reviewed evaluation doubts: retrieval quality is not measured.")
    return {"chosen": chosen, "unit": unit, "candidates": cands[:12], "missing": missing,
            "sources": [dict(r) for r in store.q("SELECT id, name, subject, verified, verified_by, verified_at, chunks FROM kb_docs WHERE status='ready' ORDER BY subject, name")]}


def items(skill: str, offset: int = 0, only: str = "", qid: int = 0) -> dict:
    ids = [qid] if qid else adaptive.pool(skill)
    rev = {r["qid"]: dict(r) for r in store.q(f"SELECT * FROM tc_item WHERE qid IN ({','.join('?' * len(ids))})", ids)} if ids else {}
    if only == "reviewed":
        ids = [i for i in ids if i in rev]
    elif only == "todo":
        ids = [i for i in ids if i not in rev]
    out = []
    for i in ids[offset:offset + 15]:
        q0 = store.q("SELECT * FROM questions WHERE id=?", (i,))
        if not q0:
            continue
        q = adaptive.get_q(i)
        st = store.q("SELECT n, right, flagged FROM ad_qstat WHERE qid=?", (i,))
        fx = [dict(f) for f in store.q("SELECT id, version, status, reviewer, explanation, answer, note, created, published FROM tc_fix WHERE qid=? ORDER BY version DESC", (i,))]
        out.append({"id": i, "stem": q["stem"], "options": q["options"], "answer": q["answer"], "explanation": q.get("explanation", ""), "bank_answer": q0[0]["answer"],
                    "bank_explanation": q0[0]["explanation"], "review": rev.get(i), "stats": dict(st[0]) if st else None, "fixes": fx, "exam": (q.get("source") or "").startswith("NEET PG exam")})
    return {"total": len(ids), "offset": offset, "items": out}


WHY_OUT = {"duplicate": "Duplicate of another question", "no_solution": "No answer key or explanation", "not_mbbs": "Not MBBS (dental or unclassified)",
           "bad_text": "Broken text", "key_mismatch": "Key does not match its own explanation"}


def bank_browse(subject: str = "", skill: str = "", q: str = "", state: str = "", offset: int = 0, n: int = 8) -> dict:
    """The whole imported question bank, for the admin to search and page through: what is in use, what was left out and why."""
    where, args = ["kind='mcq'"], []
    where.append("quality<>''" if state == "excluded" else "quality=''")
    if subject:
        where.append("subject=?"); args.append(subject)
    if skill:
        sk = adaptive._skill(skill)
        labels = [r["label"] for r in store.q("SELECT label FROM ad_label WHERE subject=? AND skill=?", (sk["subject"], skill))]
        where.append(f"((subject=? AND topic IN ({','.join('?' * len(labels)) or 'NULL'})) OR id IN (SELECT qid FROM ad_qtopic WHERE skill=?))"); args += [sk["subject"], *labels, skill]
    if state == "reviewed":
        where.append("id IN (SELECT qid FROM tc_item WHERE status='reviewed')")
    elif state == "corrected":
        where.append("id IN (SELECT qid FROM tc_fix WHERE status='published')")
    elif state == "flagged":
        where.append("id IN (SELECT qid FROM ad_qstat WHERE flagged=1)")
    elif state == "exam":
        where.append("source LIKE 'NEET PG exam%'")
    elif state == "unfiled":
        where.append("id NOT IN (SELECT qid FROM ad_qtopic WHERE skill<>'') AND NOT EXISTS (SELECT 1 FROM ad_label l WHERE l.subject=questions.subject AND l.label=questions.topic AND l.skill<>'')")
    words = [w for w in re.findall(r"[A-Za-z0-9]+", q) if len(w) > 1][:8]
    if words:
        where.append("id IN (SELECT rowid FROM questions_fts WHERE questions_fts MATCH ?)"); args.append(" AND ".join(f'"{w}"' for w in words))
    w = " AND ".join(where)
    total = store.q(f"SELECT COUNT(*) FROM questions WHERE {w}", args)[0][0]
    rows = store.q(f"SELECT id, quality, topic, subject, source FROM questions WHERE {w} ORDER BY (source LIKE 'NEET PG exam%') DESC, id LIMIT ? OFFSET ?", (*args, n, max(0, offset)))
    out = []
    sk_all = adaptive.tree()["skills"]
    for r in rows:
        it = items("", qid=r["id"])["items"]
        if not it:
            continue
        d = it[0]
        f = store.q("SELECT skill FROM ad_qtopic WHERE qid=? AND skill<>''", (r["id"],)) or store.q("SELECT skill FROM ad_label WHERE subject=? AND label=? AND skill<>''", (r["subject"], r["topic"]))
        d.update(subject=r["subject"], bank_label=r["topic"], filed=sk_all.get(f[0]["skill"], {}).get("topic", "") if f else "", left_out=WHY_OUT.get(r["quality"], r["quality"]) if r["quality"] else "", source=r["source"])
        out.append(d)
    return {"total": total, "offset": offset, "n": n, "items": out}


_sum_cache: tuple[float, dict] | None = None


def bank_summary() -> dict:
    global _sum_cache
    if _sum_cache and time.time() - _sum_cache[0] < 120:          # counting 187,000 rows several ways is slow: one count serves two minutes
        return _sum_cache[1]
    _sum_cache = (time.time(), _bank_summary())
    return _sum_cache[1]


def _bank_summary() -> dict:
    one = lambda sql: store.q(sql)[0][0]
    t = adaptive.tree()
    return {"imported": one("SELECT COUNT(*) FROM questions WHERE kind='mcq'"), "usable": one("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality=''"),
            "exam": one("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality='' AND source LIKE 'NEET PG exam%'"),
            "left_out": [{"why": WHY_OUT.get(r["quality"], r["quality"]), "n": r["c"]} for r in store.q("SELECT quality, COUNT(*) c FROM questions WHERE kind='mcq' AND quality<>'' GROUP BY quality ORDER BY c DESC")],
            "filed": sum(len(adaptive.pool(k)) for k in t["skills"]), "reviewed": one("SELECT COUNT(*) FROM tc_item WHERE status='reviewed'"), "corrected": one("SELECT COUNT(DISTINCT qid) FROM tc_fix WHERE status='published'"),
            "flagged": one("SELECT COUNT(*) FROM ad_qstat WHERE flagged=1"),
            "subjects": [{"subject": s["subject"], "topics": [{"key": x["key"], "topic": x["topic"]} for x in s["topics"]]} for s in t["subjects"]]}


class ItemIn(BaseModel):
    qid: int
    reviewer: str
    skilltype: str = ""           # '' | recall | visual | application
    on: bool = True


def item_review(b: ItemIn) -> dict:
    if not b.reviewer.strip():
        raise ValueError("The reviewer's name is needed.")
    if b.skilltype not in ("", "recall", "visual", "application"):
        raise ValueError("Unknown skill.")
    if b.on:
        store.x("INSERT INTO tc_item(qid,skilltype,status,reviewer,at) VALUES(?,?,?,?,?) ON CONFLICT(qid) DO UPDATE SET skilltype=excluded.skilltype, status='reviewed', reviewer=excluded.reviewer, at=excluded.at",
                (b.qid, b.skilltype, "reviewed", b.reviewer.strip()[:60], time.time()))
    else:
        store.x("DELETE FROM tc_item WHERE qid=?", (b.qid,))
    return {"ok": True}


class FixIn(BaseModel):
    qid: int
    explanation: str = ""
    answer: str = ""
    skill: str = ""
    note: str = ""


def fix_draft(b: FixIn) -> dict:
    if not store.q("SELECT 1 FROM questions WHERE id=?", (b.qid,)):
        raise ValueError("That question was not found.")
    ans = b.answer.strip().upper()[:1]
    if ans and ans not in "ABCDE":
        raise ValueError("The key must be a letter.")
    if b.skill:
        adaptive._skill(b.skill)
    v = store.q("SELECT COALESCE(MAX(version),0) FROM tc_fix WHERE qid=?", (b.qid,))[0][0] + 1
    store.x("DELETE FROM tc_fix WHERE qid=? AND status='draft'", (b.qid,))
    store.x("INSERT INTO tc_fix(qid,version,explanation,answer,skill,note,status,created) VALUES(?,?,?,?,?,?,?,?)", (b.qid, v, b.explanation.strip(), ans, b.skill, b.note.strip()[:500], "draft", time.time()))
    fid = store.q("SELECT last_insert_rowid()")[0][0]
    q = adaptive.get_q(b.qid)
    return {"id": fid, "version": v, "preview": {"stem": q["stem"], "options": q["options"], "answer": ans or q["answer"], "explanation": b.explanation.strip() or q.get("explanation", "")}}


def fix_publish(fid: int, reviewer: str) -> dict:
    f = store.q("SELECT * FROM tc_fix WHERE id=? AND status='draft'", (fid,))
    if not f:
        raise ValueError("That draft was not found.")
    if not reviewer.strip():
        raise ValueError("The reviewer's name is needed.")
    f = f[0]
    store.x("UPDATE tc_fix SET status='published', reviewer=?, published=? WHERE id=?", (reviewer.strip()[:60], time.time(), fid))
    if f["skill"]:
        q = store.q("SELECT subject FROM questions WHERE id=?", (f["qid"],))[0]
        store.x("INSERT OR REPLACE INTO ad_qtopic(qid,subject,skill,lead) VALUES(?,?,?,1.0)", (f["qid"], q["subject"], f["skill"]))
        adaptive._pool_cache.clear()
    # explanations already given for this question were built on the old key or wording: they are marked stale so they are not reused
    n = store.x("UPDATE tc_help SET status='stale' WHERE qid=? AND status IN ('ok','insufficient')", (f["qid"],)).rowcount
    return {"ok": True, "version": f["version"], "stale_explanations": n}


def fix_unpublish(fid: int) -> dict:
    store.x("UPDATE tc_fix SET status='withdrawn' WHERE id=? AND status='published'", (fid,))
    return {"ok": True}


def fix_delete(fid: int) -> dict:
    """Remove a correction that is not in force (a draft, or one already withdrawn)."""
    if store.q("SELECT 1 FROM tc_fix WHERE id=? AND status='published'", (fid,)):
        raise ValueError("Withdraw the correction first.")
    store.x("DELETE FROM tc_fix WHERE id=?", (fid,))
    return {"ok": True}


def trace(owner: str = "", limit: int = 40) -> list[dict]:
    """For the admin: each time the engine chose a teaching step, why, on what evidence, and what happened next."""
    rows = store.q("SELECT * FROM tc_help " + ("WHERE owner=? " if owner else "") + "ORDER BY id DESC LIMIT ?", ((owner, limit) if owner else (limit,)))
    out = []
    sk = adaptive.tree()["skills"]
    for h in rows:
        detail, reply = json.loads(h["detail"]), json.loads(h["reply"])
        first = store.q("SELECT id, pick, ok, guessed, ts FROM ad_log WHERE owner=? AND qid=? ORDER BY id LIMIT 1", (h["owner"], h["qid"])) if h["qid"] else []
        fu = None
        if detail.get("followup_sid"):
            s = store.q("SELECT asked, done FROM ad_session WHERE sid=?", (detail["followup_sid"],))
            if s:
                asked = json.loads(s[0]["asked"] or "[]")
                fu = {"answered": bool(asked), "ok": bool(asked and asked[0]["ok"]), "qid": asked[0]["qid"] if asked else 0, "reviewed": detail.get("followup_reviewed", False)}
        st = store.q("SELECT theta, n, right, stage FROM ad_state WHERE owner=? AND skill=?", (h["owner"], h["skill"])) if h["skill"] else []
        out.append({"id": h["id"], "when": h["created"], "student": "Student " + h["owner"][-5:], "owner": h["owner"], "topic": sk.get(h["skill"], {}).get("topic", ""), "qid": h["qid"],
                    "request": h["request"], "action": h["action"], "rule": h["rule"], "rule_text": reply.get("rule_text", ""), "facts": detail.get("ctx", {}), "asked_books": detail.get("asked_books", ""),
                    "evidence": json.loads(h["evidence"]), "status": h["status"], "ms": h["ms"], "calls": h["calls"], "src_version": h["src_version"],
                    "first_attempt": dict(first[0]) if first else None, "followup": fu, "followup_offer": reply.get("followup"),
                    "now": {"pct": round(100 * adaptive._sig(st[0]["theta"])), "answers": st[0]["n"], "right": st[0]["right"], "known": st[0]["stage"] >= 1} if st else None})
    return out


# ---------------------------------------------------------------- evaluation: replayable, reviewed items only count
EVAL_KINDS = ("direct", "ambiguous", "wrong_answer", "unsupported", "image", "delayed")
_eval = {"running": False, "done": 0, "total": 0, "error": ""}


class EvalIn(BaseModel):
    kind: str
    prompt: str
    subject: str = ""
    doc: str = ""                 # for retrieval items: part of the file name that must be found ...
    loc: str = ""                 # ... and the page, written as the app shows it (for example p.212)
    action: str = ""              # for teaching-step items: the step a reviewer says is right ...
    facts: dict = {}              # ... given these facts (the same fields decide() reads)
    reviewer: str = ""


def eval_add(b: EvalIn) -> dict:
    if b.kind not in EVAL_KINDS or len(b.prompt.strip()) < 8:
        raise ValueError("Choose a kind and write the doubt.")
    expect = {"subject": b.subject, "doc": b.doc.strip(), "loc": b.loc.strip(), "action": b.action.strip(), "facts": b.facts or {}}
    store.x("INSERT INTO tc_eval(kind,prompt,expect,status,reviewer,created) VALUES(?,?,?,?,?,?)",
            (b.kind, b.prompt.strip(), json.dumps(expect), "reviewed" if b.reviewer.strip() else "draft", b.reviewer.strip()[:60], time.time()))
    return {"id": store.q("SELECT last_insert_rowid()")[0][0]}


def eval_set(eid: int, reviewer: str = "", delete: bool = False) -> dict:
    if delete:
        store.x("DELETE FROM tc_eval WHERE id=?", (eid,))
    else:
        store.x("UPDATE tc_eval SET status=?, reviewer=? WHERE id=?", ("reviewed" if reviewer.strip() else "draft", reviewer.strip()[:60], eid))
    return {"ok": True}


def _loc_ok(hit_loc: str, want: str) -> bool:
    a, b = re.findall(r"\d+", hit_loc or ""), re.findall(r"\d+", want or "")
    return bool(a and b and abs(int(a[0]) - int(b[0])) <= 1)                    # a passage often runs over a page break


async def eval_run(include_drafts: bool = False) -> None:
    if _eval["running"]:
        return
    rows = [dict(r) for r in store.q("SELECT * FROM tc_eval" + ("" if include_drafts else " WHERE status='reviewed'") + " ORDER BY id")]
    _eval.update(running=True, done=0, total=len(rows), error="")
    store.x("INSERT INTO tc_evalrun(started) VALUES(?)", (time.time(),))
    rid = store.q("SELECT last_insert_rowid()")[0][0]
    per: dict = {}
    try:
        for r in rows:
            e = json.loads(r["expect"]); kind = r["kind"]
            slot = per.setdefault(kind, {"n": 0, "reviewed": 0, "drafts": 0, "hybrid": {"found": 0, "supported": 0, "abstained": 0, "ms": [], "n": 0, "failed": 0},
                                         "graph": {"found": 0, "supported": 0, "abstained": 0, "ms": [], "n": 0, "failed": 0}, "action": {"n": 0, "right": 0}})
            slot["n"] += 1; slot["reviewed" if r["status"] == "reviewed" else "drafts"] += 1
            if e.get("action"):
                slot["action"]["n"] += 1
                slot["action"]["right"] += int(decide(e.get("facts") or {}, off=set())[0] == e["action"])
            if e.get("doc") or kind == "unsupported":
                subs = [e["subject"]] if e.get("subject") else None
                for name, g in (("hybrid", False), ("graph", True)):
                    c = slot[name]; c["n"] += 1
                    t0 = time.time()
                    try:
                        hits = [h for h in await kb.retrieve(r["prompt"], subs, verified_only=True, graph_on=g) if not h.get("img")][:6]
                        res = await kb._answer_fresh(r["prompt"], subs, True, CFG["answer_model"], graph_on=g)       # never the stored answer: each run reads the books again
                    except Exception:
                        c["failed"] += 1
                        continue
                    c["ms"].append(int((time.time() - t0) * 1000))
                    if res.get("abstained") and not res.get("stats"):
                        c["failed"] += 1
                        continue
                    if e.get("doc"):
                        c["found"] += int(any(e["doc"].lower() in h["doc"].lower() and (not e.get("loc") or _loc_ok(h["loc"], e["loc"])) for h in hits))
                    c["supported"] += int(not res.get("abstained"))
                    c["abstained"] += int(bool(res.get("abstained")))
            _eval["done"] += 1
        for slot in per.values():
            for name in ("hybrid", "graph"):
                ms = slot[name].pop("ms"); slot[name]["median_ms"] = int(statistics.median(ms)) if ms else None
            h, g = slot["hybrid"], slot["graph"]
            slot["better"] = None if not h["n"] else ("graph" if (g["found"], g["supported"], -(g["median_ms"] or 0)) > (h["found"], h["supported"], -(h["median_ms"] or 0)) else "hybrid")
        store.x("UPDATE tc_evalrun SET finished=?, report=? WHERE id=?", (time.time(), json.dumps({"kinds": per, "include_drafts": include_drafts, "items": len(rows), "calls_per_answer": 2,
                                                                                                    "src_version": kb._kb_version(), "model": CFG["answer_model"]}), rid))
    except Exception as ex:
        _eval["error"] = f"{ex.__class__.__name__}: {ex}"[:300]
        store.x("UPDATE tc_evalrun SET finished=?, error=? WHERE id=?", (time.time(), _eval["error"], rid))
    finally:
        _eval["running"] = False


def usage() -> dict:
    """Numbers from real use. Where nothing has happened yet the number is None, shown to the admin as 'not measured'."""
    one = lambda sql, a=(): store.q(sql, a)[0]
    h = one("SELECT COUNT(*) n, COALESCE(SUM(status='insufficient'),0) ins, COALESCE(AVG(calls),0) calls FROM tc_help WHERE action NOT IN ('clarify','check')")
    ms = [r[0] for r in store.q("SELECT ms FROM tc_help WHERE calls>0 ORDER BY id DESC LIMIT 200")]
    aft = one("SELECT COUNT(*) n, COALESCE(SUM(l.ok),0) r, COUNT(DISTINCT l.owner) s FROM ad_log l JOIN ad_session s ON s.sid=l.sid WHERE s.kind='followup' AND s.parent NOT LIKE 'rev:%' AND l.repeat=0")
    ret = one("SELECT COUNT(*) n, COALESCE(SUM(l.ok),0) r, COUNT(DISTINCT l.owner) s FROM ad_log l JOIN ad_session s ON s.sid=l.sid WHERE s.kind='followup' AND s.parent LIKE 'rev:%' AND l.repeat=0")
    elig = one("SELECT COUNT(DISTINCT owner) s, COUNT(*) n FROM tc_rev WHERE archived=0 AND due<=? AND skill<>''", (time.time(),))
    na = one("SELECT COUNT(*) n FROM tc_help WHERE reply LIKE '%\"transfer\": \"not assessed\"%'")
    return {"help": {"n": h["n"], "insufficient": h["ins"], "calls_avg": round(h["calls"], 2) if h["n"] else None, "median_ms": int(statistics.median(ms)) if ms else None},
            "after_help": {"n": aft["n"], "right": aft["r"], "students": aft["s"]} if aft["n"] else None,
            "delayed": {"n": ret["n"], "right": ret["r"], "students": ret["s"], "eligible_students": elig["s"], "eligible_items": elig["n"]} if (ret["n"] or elig["n"]) else None,
            "transfer_not_assessed": na["n"], "comparison_with_standard_explanation": None}


def admin() -> dict:
    last = store.q("SELECT * FROM tc_evalrun ORDER BY id DESC LIMIT 1")
    return {"pilot": pilot(), "rules": rules(), "after": AFTER, "trace": trace(limit=30), "usage": usage(), "migrations": migrate.status(),
            "rubrics": [_rubric_out(r, full=True) for r in store.q("SELECT * FROM tc_rubric ORDER BY (status='draft') DESC, id DESC LIMIT 40")],
            "eval": {"items": [{**dict(r), "expect": json.loads(r["expect"])} for r in store.q("SELECT * FROM tc_eval ORDER BY id DESC")], "job": dict(_eval),
                     "last": ({"started": last[0]["started"], "finished": last[0]["finished"], "error": last[0]["error"], "report": json.loads(last[0]["report"] or "{}")} if last else None)},
            "gaps": [dict(r) for r in store.q("SELECT id, question, asked, last FROM kb_gaps WHERE status='open' ORDER BY asked DESC, last DESC LIMIT 15")]}


class RubricEdit(BaseModel):
    points: list[dict] | None = None
    marks: int | None = None
    reviewer: str | None = None   # a name publishes the list as reviewed; an empty string returns it to draft


def rubric_edit(rid: int, b: RubricEdit) -> dict:
    r = store.q("SELECT * FROM tc_rubric WHERE id=?", (rid,))
    if not r:
        raise ValueError("That marking list was not found.")
    pts = json.loads(r[0]["points"])
    if b.points is not None:
        pts = [{**(pts[i] if i < len(pts) else {"doc": "Added by the reviewer", "doc_id": 0, "loc": "", "quote": ""}), "point": str(p.get("point", "")).strip()[:400], "section": str(p.get("section", "")).strip()[:40],
                "weight": max(0.5, min(5.0, float(p.get("weight", 1) or 1)))} for i, p in enumerate(b.points) if str(p.get("point", "")).strip() and p.get("keep", True)]
    status, reviewer, when = r[0]["status"], r[0]["reviewer"], r[0]["reviewed"]
    if b.points is not None and b.reviewer is None:
        status, reviewer = "draft", ""                              # an edit after review needs a fresh review
    if b.reviewer is not None:
        status, reviewer, when = ("reviewed", b.reviewer.strip()[:60], time.time()) if b.reviewer.strip() else ("draft", "", 0)
    store.x("UPDATE tc_rubric SET points=?, marks=?, status=?, reviewer=?, reviewed=? WHERE id=?", (json.dumps(pts), b.marks or r[0]["marks"], status, reviewer, when, rid))
    return _rubric_out(store.q("SELECT * FROM tc_rubric WHERE id=?", (rid,))[0], full=True)


# ---------------------------------------------------------------- routes
router = APIRouter()


def _g(fn, *a):
    try:
        return fn(*a)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))


async def _ga(coro):
    try:
        return await coro
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(503, f"The model did not answer: {e}")


@router.post("/api/teach/help")
async def r_help(body: HelpIn):
    return await _ga(help_(body))


@router.get("/api/teach/lessons")
def r_lessons(skill: str):
    return _g(lesson_menu, skill)


@router.post("/api/teach/lesson")
async def r_lesson(body: LessonIn):
    return await _ga(lesson(body))


@router.post("/api/teach/followup")
def r_followup(body: FollowIn):
    return _g(followup, body)


@router.post("/api/teach/save")
def r_save(body: SaveIn):
    return _g(save, body)


@router.get("/api/teach/revision")
def r_revision(owner: str):
    return _g(revision, owner)


@router.post("/api/teach/revision/{rid}/try")
def r_try(rid: int, body: TryIn):
    return _g(rev_try, rid, body)


@router.post("/api/teach/revision/{rid}/grade")
def r_grade(rid: int, body: GradeIn):
    return _g(rev_grade, rid, body)


@router.delete("/api/teach/revision/{rid}")
def r_rev_delete(rid: int, owner: str):
    return _g(rev_delete, owner, rid)


@router.post("/api/teach/essay/rubric")
async def r_rubric(body: RubricIn):
    return await _ga(rubric(body))


@router.post("/api/teach/essay/mark")
async def r_essay(body: EssayIn):
    return await _ga(essay_mark(body))


@router.get("/api/teach/essays")
def r_essays(owner: str):
    return _g(essays, owner)


@router.get("/api/admin/teach")
def a_teach():
    return admin()


@router.post("/api/admin/teach/pilot")
def a_pilot(skill: str):
    _g(adaptive._skill, skill)
    store.kv_set("teach_pilot", skill)
    return {"ok": True}


@router.post("/api/admin/teach/rule")
def a_rule(rid: str, on: bool):
    return _g(set_rule, rid, on) or {"ok": True}


@router.get("/api/admin/teach/items")
def a_items(skill: str, offset: int = 0, only: str = "", qid: int = 0):
    return _g(items, skill, offset, only, qid)


@router.get("/api/admin/teach/bank")
def a_bank(subject: str = "", skill: str = "", q: str = "", state: str = "", offset: int = 0):
    return _g(bank_browse, subject, skill, q, state, offset)


@router.get("/api/admin/teach/bank-summary")
def a_bank_summary():
    return bank_summary()


@router.post("/api/admin/teach/item")
def a_item(body: ItemIn):
    return _g(item_review, body)


@router.post("/api/admin/teach/fix")
def a_fix(body: FixIn):
    return _g(fix_draft, body)


@router.post("/api/admin/teach/fix/{fid}/publish")
def a_fix_publish(fid: int, reviewer: str):
    return _g(fix_publish, fid, reviewer)


@router.post("/api/admin/teach/fix/{fid}/withdraw")
def a_fix_withdraw(fid: int):
    return _g(fix_unpublish, fid)


@router.delete("/api/admin/teach/fix/{fid}")
def a_fix_delete(fid: int):
    return _g(fix_delete, fid)


@router.get("/api/admin/teach/trace")
def a_trace(owner: str = ""):
    return trace(owner, 80)


@router.post("/api/admin/teach/rubric/{rid}")
def a_rubric(rid: int, body: RubricEdit):
    return _g(rubric_edit, rid, body)


@router.post("/api/admin/teach/rubric/{rid}/rebuild")
async def a_rubric_rebuild(rid: int):
    r = store.q("SELECT question, subject, marks FROM tc_rubric WHERE id=?", (rid,))
    if not r:
        raise HTTPException(404, "Not found.")
    store.x("UPDATE tc_rubric SET status='draft', reviewer='' WHERE id=?", (rid,))
    return await _ga(rubric(RubricIn(question=r[0]["question"], subject=r[0]["subject"], marks=r[0]["marks"]), rebuild=True))


@router.post("/api/admin/teach/eval")
def a_eval_add(body: EvalIn):
    return _g(eval_add, body)


@router.post("/api/admin/teach/eval/{eid}")
def a_eval_set(eid: int, reviewer: str = "", delete: bool = False):
    return eval_set(eid, reviewer, delete)


@router.post("/api/admin/teach/eval-run")
async def a_eval_run(include_drafts: bool = False):
    if not _eval["running"]:
        asyncio.create_task(eval_run(include_drafts))
    return {"started": True}
