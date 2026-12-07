"""The exam question bank as a source of truth.

Questions with answer keys and expert explanations are searched by keyword (SQLite FTS5 / BM25).
They ground MCQ solving, lessons and answers, so medical facts come from vetted material
instead of the language model's memory.
"""
from __future__ import annotations

import json
import re

from .memory import STOP, store

_WORD = re.compile(r"[a-z0-9][a-z0-9\-']+")
_EXTRA_STOP = STOP | set("following most common commonly true false except not all seen due cause causes used year old man woman patient "
                         "presents presented history which one best likely associated feature features type following is are".split())


# every question carries a quality flag: '' = fit to show students; anything else = held back, with the reason
if not any(r["name"] == "quality" for r in store.q("PRAGMA table_info(questions)")) and store.q("SELECT name FROM sqlite_master WHERE name='questions'"):
    store.x("ALTER TABLE questions ADD COLUMN quality TEXT DEFAULT ''")
    store.x("CREATE INDEX IF NOT EXISTS q_quality ON questions(quality, source)")

_LEAD = re.compile(r"\s*(?:ans(?:wer)?\.?\s*(?:is|[-–:.])?\s*|correct\s+(?:answer|option)\s*(?:is)?\s*)[\(\['\"]?([a-dA-D])[\)\]'\"]?(?=[\s.,:)\-–]|$)", re.I)
_MBBS_OUT = {"Dental", ""}          # BDS and unclassified questions are not part of the MBBS / NEET PG bank


def audit() -> dict:
    """Hold back questions a student should not be given. Nothing is deleted: the reason is kept in `quality` so a person can review it.
    - key_mismatch: the explanation itself names a different option from the answer key (the key or the explanation is wrong)
    - duplicate:    the same question text again (the real-exam copy is kept)
    - no_solution:  no explanation to show with the answer
    - bad_text:     stem too short or visibly garbled
    - not_mbbs:     dental / unclassified subject"""
    rows = store.q("SELECT id, source, subject, stem, options, answer, explanation FROM questions WHERE kind='mcq'")
    flag: dict[int, str] = {}
    seen: dict[str, tuple[int, bool]] = {}
    for r in sorted(rows, key=lambda r: (not (r["source"] or "").startswith("NEET PG exam"), r["id"])):   # exam copies win ties
        stem = r["stem"] or ""
        key = " ".join(_WORD.findall(stem.lower())) + "|" + " ".join(sorted(" ".join(_WORD.findall(str(o[1]).lower())) for o in json.loads(r["options"] or "[]")))
        if key in seen:
            flag[r["id"]] = "duplicate"; continue
        seen[key] = (r["id"], True)
        exp = r["explanation"] or ""
        m = _LEAD.match(exp)
        if m and m.group(1).upper() != r["answer"]:
            flag[r["id"]] = "key_mismatch"
        elif (r["subject"] or "") in _MBBS_OUT:
            flag[r["id"]] = "not_mbbs"
        elif len(stem.strip()) < 15 or stem.count("(") < stem.count(")") or stem.strip().endswith(("')", '")')):
            flag[r["id"]] = "bad_text"
        elif len(exp.strip()) < 20:
            flag[r["id"]] = "no_solution"
    store.x("UPDATE questions SET quality=''")
    for i, why in flag.items():
        store.x("UPDATE questions SET quality=? WHERE id=?", (why, i))
    out = {w: sum(1 for v in flag.values() if v == w) for w in sorted(set(flag.values()))}
    out["ready"] = store.q("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality=''")[0][0]
    out["ready_exam"] = store.q("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality='' AND source LIKE 'NEET PG exam%'")[0][0]
    return out


_HYPH = re.compile(r"\b([a-z]{3,})-([a-z]{2,})\b")


def repair_hyphens(apply: bool = False, sample: int = 12) -> dict:
    """Source PDFs split words at line ends ("progres-sive", "pancre-atic"). Join `a-b` back to `ab` only when the joined word is
    clearly a real word used elsewhere in the bank and the hyphenated form is not itself a normal compound there."""
    rows = store.q("SELECT id, stem, options, explanation FROM questions")
    joined: dict[str, int] = {}
    hyph: dict[str, int] = {}
    for r in rows:
        txt = f"{r['stem']} {r['options']} {r['explanation']}".lower()
        for w in _WORD.findall(txt):
            joined[w] = joined.get(w, 0) + 1
        for a, b in _HYPH.findall(txt):
            hyph[a + "-" + b] = hyph.get(a + "-" + b, 0) + 1
    fix = lambda m: (m.group(1) + m.group(2)) if joined.get(m.group(1) + m.group(2), 0) >= 3 * hyph.get(m.group(0), 1) + 3 else m.group(0)
    changed, shown = 0, []
    for r in rows:
        new = {k: _HYPH.sub(fix, r[k] or "") for k in ("stem", "options", "explanation")}
        if all(new[k] == (r[k] or "") for k in new):
            continue
        changed += 1
        if len(shown) < sample:
            shown.append([m.group(0) for m in _HYPH.finditer(r["stem"] or "") if fix(m) != m.group(0)][:3])
        if apply:
            store.x("UPDATE questions SET stem=?, options=?, explanation=? WHERE id=?", (new["stem"], new["options"], new["explanation"], r["id"]))
            if store.q("SELECT name FROM sqlite_master WHERE name='questions_fts'"):
                store.x("UPDATE questions_fts SET stem=?, explanation=? WHERE rowid=?", (new["stem"], new["explanation"], r["id"]))
    return {"questions_changed": changed, "applied": apply, "examples": shown}


def ready() -> bool:
    return bool(store.q("SELECT name FROM sqlite_master WHERE name='questions_fts'"))


def tokens(text: str) -> list[str]:
    return [t for t in dict.fromkeys(_WORD.findall(text.lower())) if t not in _EXTRA_STOP and len(t) > 2]


def row(r) -> dict:
    d = dict(r)
    d["options"] = json.loads(d.get("options") or "[]")
    return d


def search(text: str, limit: int = 8, exclude: int = 0, need_explanation: bool = False, subject: str = "") -> list[dict]:
    toks = tokens(text)[:28]
    if not toks or not ready():
        return []
    match = " OR ".join('"' + t.replace('"', "") + '"' for t in toks)
    # Rank inside the full-text index alone (fast), then load and filter that shortlist.
    try:
        ids = [r[0] for r in store.q("SELECT rowid FROM questions_fts WHERE questions_fts MATCH ? AND rank MATCH 'bm25(4.0, 1.5, 1.0, 2.0)' "
                                     "ORDER BY rank LIMIT ?", (match, max(60, limit * 6)))]
    except Exception:
        return []
    if not ids:
        return []
    rows = {r["id"]: r for r in store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids)}
    out = []
    for i in ids:
        r = rows.get(i)
        if (not r or i == exclude or r["kind"] != "mcq" or r["quality"] or (subject and r["subject"] != subject)
                or (need_explanation and len(r["explanation"] or "") <= 80)):
            continue
        out.append(row(r))
        if len(out) >= limit:
            break
    return out


def _norm(s: str) -> str:
    return " ".join(_WORD.findall(s.lower()))


def match(stem: str, options: list[list[str]]) -> tuple[dict, str] | None:
    """Is this the same question as one in the bank? Returns (bank question, answer letter in the caller's option order)."""
    want, mine = set(tokens(stem)), {_norm(o[1]): o[0] for o in options}
    for cand in search(stem, 6):
        have = set(tokens(cand["stem"]))
        if not want or len(want & have) / len(want) < 0.85:      # the bank's wording may carry extras such as the exam date
            continue
        theirs = {o[0]: _norm(o[1]) for o in cand["options"]}
        if len(set(theirs.values()) & set(mine)) < min(3, len(mine)):
            continue
        letter = mine.get(theirs.get(cand["answer"], ""))
        if letter:
            return cand, letter
    return None


def references(text: str, n: int = 4, exclude: int = 0, chars: int = 600) -> list[dict]:
    """Solved bank questions that are really about the same thing as `text`."""
    want = set(tokens(text))
    if len(want) < 1:
        return []
    out = []
    for cand in search(text, 14, exclude, need_explanation=True):
        have = set(tokens(cand["stem"] + " " + (cand.get("topic") or "") + " " + cand["explanation"][:1500]))
        hit = want & have
        strong = [t for t in hit if len(t) >= 6]
        if len(hit) >= max(2, round(0.5 * min(len(want), 8))) or (len(want) <= 2 and strong):
            answer = dict(cand["options"]).get(cand["answer"], "")
            exp = re.sub(r"\s+", " ", cand["explanation"])[:chars]
            out.append({"id": cand["id"], "subject": cand["subject"], "text": f"Q: {cand['stem']}\nCorrect answer: {answer}\nExplanation: {exp}"})
        if len(out) >= n:
            break
    return out


def block(refs: list[dict], heading: str) -> str:
    if not refs:
        return ""
    return f"\n{heading}\n" + "\n\n".join(f"[R{i + 1}] {r['text']}" for i, r in enumerate(refs)) + "\n"


def random_question(subject: str = "", topic: str = "") -> dict | None:
    if topic.strip():
        hits = search(topic, 30, subject=subject, need_explanation=True) or search(topic, 30, subject=subject)
        if hits:
            import random
            return random.choice(hits)
    r = store.q("SELECT * FROM questions WHERE kind='mcq' AND quality='' AND source LIKE '%MedMCQA%'" + (" AND subject=?" if subject else "")
                + " ORDER BY (source LIKE 'NEET PG exam%' AND length(explanation)>80) DESC, RANDOM() LIMIT 1", ((subject,) if subject else ()))
    return row(r[0]) if r else None


def counts() -> dict:
    if not ready():
        return {"total": 0}
    return {"total": store.q("SELECT COUNT(*) FROM questions WHERE kind='mcq' AND quality=''")[0][0],
            "exam": store.q("SELECT COUNT(*) FROM questions WHERE source LIKE 'NEET PG exam%' AND quality=''")[0][0],
            "explained": store.q("SELECT COUNT(*) FROM questions WHERE length(explanation)>80 AND quality=''")[0][0]}
