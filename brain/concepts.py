"""Concept tags for exam questions: which medical concepts a question tests.

A concept is a term the knowledge map already knows from the verified books (kg_nodes with at least MIN_N mentions).
A question gets the concepts whose names appear in its text (stem, options, explanation), as whole words, longest first,
so "ulnar nerve" wins over "nerve". Tags are a starting point for a faculty check; they are not shown to students.

    tag(subject)            tags every question of a subject again
    sample(subject, n)      a random sample with its tags, for a person to judge the quality
"""
from __future__ import annotations

import random
import re

from .memory import store

MIN_N = 3
MAX_PER_Q = 8
_TABLE = """CREATE TABLE IF NOT EXISTS q_concept(qid INTEGER, concept TEXT, subject TEXT, PRIMARY KEY(qid, concept))"""
store.x(_TABLE)
store.x("CREATE INDEX IF NOT EXISTS q_concept_subject ON q_concept(subject, concept)")

# words so common in exam text that a concept made of them says nothing
_GENERIC = set("the and of in a an to with for from by on at is are was were be as or not no all any one two more most common name type role function".split())
# words that name a whole body system or a bulk material, not a concept a student can be weak in
_TOO_BROAD = set(("blood cells cell muscle muscles protein proteins contraction plasma body hormone hormones action glucose nerve nerves system systems "
                  "function normal cause causes effect effects membrane membranes fluid fluids pressure rate gland glands tissue tissues heart lung lungs "
                  "kidney kidneys liver stomach brain bone bones skin ion ions energy oxygen water sodium potassium calcium enzyme enzymes receptor receptors "
                  "signal signals pathway pathways disease diseases condition patient increase decrease level levels increased decreased").split())


def concepts(subject: str) -> list[str]:
    """The concept names of a subject's books, longest first."""
    names = [r["name"] for r in store.q("SELECT name FROM kg_nodes WHERE n>=? AND length(name)>=4", (MIN_N,))]
    names = [n for n in names if n.strip().lower() not in _GENERIC and n.strip().lower() not in _TOO_BROAD]
    names.sort(key=lambda n: -len(n))
    return names


def _patterns(names: list[str]) -> list[tuple[str, re.Pattern]]:
    return [(n, re.compile(r"(?<![A-Za-z])" + re.escape(n) + r"(?![A-Za-z])", re.I)) for n in names]


def tag(subject: str) -> dict:
    """Tags every MCQ of the subject (replaces its earlier tags)."""
    pats = _patterns(concepts(subject))
    rows = store.q("SELECT id, stem, options, explanation FROM questions WHERE subject=? AND kind='mcq' AND quality=''", (subject,))
    store.x("DELETE FROM q_concept WHERE subject=?", (subject,))
    tagged = 0
    for r in rows:
        text = " ".join([r["stem"] or "", r["options"] or "", r["explanation"] or ""])
        found: list[str] = []
        covered = [False] * len(text)
        for name, p in pats:
            for m in p.finditer(text):
                if any(covered[m.start():m.end()]):
                    continue                                  # a shorter name inside a longer one already counted
                for i in range(m.start(), m.end()):
                    covered[i] = True
                found.append(name)
                break
            if len(found) >= MAX_PER_Q:
                break
        if found:
            tagged += 1
            store.x("INSERT OR IGNORE INTO q_concept(qid, concept, subject) VALUES " + ",".join("(?,?,?)" for _ in found),
                    tuple(v for n in found for v in (r["id"], n, subject)))
    return {"subject": subject, "questions": len(rows), "tagged": tagged, "concepts": len({r[0] for r in store.q("SELECT concept FROM q_concept WHERE subject=?", (subject,))})}


def sample(subject: str, n: int = 20, seed: int = 1) -> list[dict]:
    """A random sample of tagged questions, so a person can judge whether the tags are right."""
    rows = store.q("SELECT q.id, q.stem FROM questions q WHERE q.subject=? AND q.kind='mcq' AND q.quality='' AND EXISTS (SELECT 1 FROM q_concept c WHERE c.qid=q.id)", (subject,))
    random.Random(seed).shuffle(rows)
    out = []
    for r in rows[:n]:
        out.append({"id": r["id"], "stem": (r["stem"] or "")[:220], "concepts": [c["concept"] for c in store.q("SELECT concept FROM q_concept WHERE qid=?", (r["id"],))]})
    return out
