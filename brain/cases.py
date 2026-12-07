"""Clinical cases: real cases written up by faculty, shown to students stage by stage.

A doctor uploads a case write-up. The language model only re-arranges it into the stages of a case
(history, examination, reports, imaging, diagnosis, treatment, recovery, outcome): it is told to use the
source alone, every line is checked against the source, and nothing reaches students until a reviewer approves it.
"""
from __future__ import annotations

import json
import re
import time

from . import library, llm, validated
from .bank import tokens
from .config import CFG
from .memory import store

SPECIALITIES = ["Cardiology", "Neurology", "Nephrology", "Gastroenterology & Hepatology", "Endocrinology", "Pulmonology & Critical Care",
                "Haematology", "Medical Oncology", "Rheumatology & Immunology", "Infectious Diseases", "Neonatology & Paediatric Specialities",
                "Cardiothoracic & Vascular Surgery", "Neurosurgery", "Urology", "Surgical Gastroenterology", "Surgical Oncology",
                "Plastic & Reconstructive Surgery", "Emergency Medicine"]
# the stages of a case, in the order a clinician meets them
STAGES = [("history", "History"), ("examination", "Examination"), ("reports", "Reports"), ("imaging", "Imaging"),
          ("diagnosis", "Diagnosis"), ("treatment", "Treatment and management"), ("recovery", "Recovery"), ("learning_points", "Learning points")]
LISTS = [k for k, _ in STAGES]

store.x("""CREATE TABLE IF NOT EXISTS cases(
    id INTEGER PRIMARY KEY, name TEXT, speciality TEXT, title TEXT, disease TEXT, content TEXT, source_text TEXT,
    flags TEXT DEFAULT '[]', images TEXT DEFAULT '[]', status TEXT DEFAULT 'in_review', uploaded_by TEXT DEFAULT '',
    reviewed_by TEXT DEFAULT '', reviewed_at REAL DEFAULT 0, created REAL, views INTEGER DEFAULT 0)""")

SCHEMA = {
    "type": "object",
    "properties": {
        "is_case": {"type": "boolean"}, "title": {"type": "string"}, "disease": {"type": "string"}, "patient": {"type": "string"},
        "abstract": {"type": "string"}, **{k: {"type": "array", "items": {"type": "string"}} for k in LISTS}, "outcome": {"type": "string"},
    },
    "required": ["is_case", "title", "disease", "patient", "abstract", *LISTS, "outcome"],
}

PROMPT = """You are a senior consultant preparing a clinical case for medical students and residents from a case write-up supplied by a colleague.
Re-arrange the write-up into the stages of the case.

STRICT RULE: use ONLY what is written in the SOURCE below. Do not add any finding, value, drug, dose or event from your own knowledge.
If the source says nothing for a stage, return an empty list for it. Keep every number and unit exactly as written.

Fields:
- is_case: false if the source is not a patient case.
- title: a short case title a student would remember, without giving away the diagnosis if the source presents it as a puzzle.
- disease: the final diagnosis.
- patient: one line: age, sex and presenting complaint. Never include a patient name or any identifying detail.
- abstract: 2-3 sentences summarising the whole case.
- history: presenting complaint, history of the illness, past, drug, family and personal history, one point per item.
- examination: vital signs and examination findings.
- reports: laboratory and bedside test results, one result per item, with the value.
- imaging: X-ray, ECG, echo, ultrasound, CT, MRI, endoscopy and biopsy findings.
- diagnosis: the diagnosis and the reasoning or criteria that support it.
- treatment: what was done, in the order it was done.
- recovery: the course in hospital and follow-up.
- outcome: one sentence on how the patient did.
- learning_points: the teaching points the source itself makes.

SOURCE:
{source}"""


def _row(r, full: bool = True) -> dict:
    d = dict(r)
    for k, empty in (("content", "{}"), ("flags", "[]"), ("images", "[]")):
        d[k] = json.loads(d.get(k) or empty)
    if not full:
        d.pop("source_text", None)
    return d


def unsupported(card: dict, source: str) -> list[str]:
    """Lines whose content words are mostly absent from the source: the reviewer sees these marked."""
    src = set(tokens(source))
    stem = {t[:6] for t in src}
    flags = []

    def check(key: str, text: str) -> None:
        words = [t for t in tokens(text) if len(t) > 3]
        if len(words) >= 2 and sum(1 for w in words if w in src or w[:6] in stem) / len(words) < 0.6:
            flags.append(key)

    for k in ("abstract", "outcome", "patient"):
        check(k, card.get(k, ""))
    for k in LISTS:
        for i, item in enumerate(card.get(k, [])):
            check(f"{k}.{i}", item)
    return flags


def _clean(card: dict) -> dict:
    out = {k: re.sub(r"\s+", " ", str(card.get(k, ""))).strip() for k in ("patient", "abstract", "outcome")}
    for k in LISTS:
        out[k] = [re.sub(r"\s+", " ", str(x)).strip() for x in (card.get(k) or []) if str(x).strip()][:14]
    return out


def suggest_images(disease: str, n: int = 4) -> list[int]:
    """Library images offered for a case: only those whose own topic is named in the diagnosis.
    A loose match (ventricular infarction -> ventricles of the brain) would mislead, so none is better than a wrong one."""
    want = set(tokens(disease))
    want |= {w[:-1] for w in want if w.endswith("s")}
    out = []
    for im in library.find(disease, 12):
        have = [t for t in tokens(im["topic"]) if len(t) > 3]
        if have and sum(1 for t in have if t in want or t.rstrip("s") in want) / len(have) >= 0.75:
            out.append(im["id"])
    return out[:n]


async def process(name: str, text: str, speciality: str, by: str) -> None:
    """One uploaded write-up becomes one case in the review queue. Progress is reported in the shared job list."""
    key = f"case-{time.time_ns()}"
    job = validated.jobs[key] = {"id": key, "name": name, "stage": "Waiting in the queue", "done": 0, "total": 1, "topics": 0,
                                 "skipped": 0, "finished": False, "error": ""}
    async with validated._pipeline:
        try:
            job["stage"] = "Arranging the case into stages"
            source = text[:9000]
            card = await llm.chat_json(PROMPT.format(source=source), SCHEMA, model=CFG.get("transform_model") or CFG["reason_model"],
                                       temperature=0.0, max_tokens=1800)
            if not card.get("is_case") or not str(card.get("title", "")).strip():
                job["skipped"] = 1
                job["stage"] = "Not a patient case; nothing was added"
            else:
                content = _clean(card)
                title, disease = str(card["title"]).strip()[:140], str(card.get("disease", "")).strip()[:140]
                images = suggest_images(disease or title)
                store.x("INSERT INTO cases(name,speciality,title,disease,content,source_text,flags,images,uploaded_by,created) VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (name, speciality, title, disease, json.dumps(content), source, json.dumps(unsupported(content, source)),
                         json.dumps(images), by, time.time()))
                job["topics"] = job["done"] = 1
                job["stage"] = "Ready for review"
        except Exception as e:
            job["error"] = f"{e.__class__.__name__}: {e}"[:200]
            job["stage"] = "Failed"
    job["finished"] = True


def listing(status: str = "approved", speciality: str = "") -> list[dict]:
    sql, args = "SELECT * FROM cases WHERE status=?", [status]
    if speciality:
        sql += " AND speciality=?"
        args.append(speciality)
    return [_row(r, full=False) for r in store.q(sql + " ORDER BY speciality, id DESC", args)]


def get(case_id: int) -> dict | None:
    r = store.q("SELECT * FROM cases WHERE id=?", (case_id,))
    if not r:
        return None
    d = _row(r[0])
    ids = d["images"]
    d["image_rows"] = [dict(x) for x in store.q(f"SELECT * FROM images WHERE id IN ({','.join('?' * len(ids))})", ids)] if ids else []
    d["mcq_rows"] = []
    if d["disease"]:
        q = validated.link_mcqs(d["disease"], 3)
        d["mcq_rows"] = [{"id": x["id"], "stem": x["stem"], "options": json.loads(x["options"]), "answer": x["answer"],
                          "explanation": re.sub(r"\s+", " ", x["explanation"] or "")[:500], "source": x["source"]}
                         for x in store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(q))})", q)] if q else []
    return d


def view(case_id: int) -> dict | None:
    d = get(case_id)
    if not d or d["status"] != "approved":
        return None
    store.x("UPDATE cases SET views=views+1 WHERE id=?", (case_id,))
    d.pop("source_text", None)
    return d


def save(case_id: int, title: str, disease: str, speciality: str, content: dict, images: list[int]) -> None:
    src = store.q("SELECT source_text FROM cases WHERE id=?", (case_id,))
    content = _clean(content)
    store.x("UPDATE cases SET title=?, disease=?, speciality=?, content=?, flags=?, images=? WHERE id=?",
            (title.strip()[:140], disease.strip()[:140], speciality, json.dumps(content),
             json.dumps(unsupported(content, src[0]["source_text"]) if src else []), json.dumps(images[:8]), case_id))


def decide(case_id: int, action: str, reviewer: str) -> None:
    store.x("UPDATE cases SET status=?, reviewed_by=?, reviewed_at=? WHERE id=?",
            ("approved" if action == "approve" else "rejected", reviewer.strip()[:80], time.time(), case_id))


def summary() -> dict:
    by = {r["status"]: r["c"] for r in store.q("SELECT status, COUNT(*) c FROM cases GROUP BY status")}
    return {"approved": by.get("approved", 0), "in_review": by.get("in_review", 0),
            "by_speciality": [dict(r) for r in store.q("SELECT speciality, COUNT(*) c FROM cases WHERE status='approved' GROUP BY speciality ORDER BY speciality")]}


SYN_SCHEMA = {"type": "object", "properties": {
    "one_liner": {"type": "string"},
    "key_features": {"type": "array", "items": {"type": "string"}},
    "differentials": {"type": "array", "items": {"type": "object", "properties": {"dx": {"type": "string"}, "for": {"type": "string"}, "against": {"type": "string"}}, "required": ["dx", "for", "against"]}},
    "red_flags": {"type": "array", "items": {"type": "string"}},
    "investigations": {"type": "array", "items": {"type": "object", "properties": {"test": {"type": "string"}, "finding": {"type": "string"}}, "required": ["test", "finding"]}},
    "management": {"type": "array", "items": {"type": "string"}},
    "mnemonic": {"type": "string"},
    "pearls": {"type": "array", "items": {"type": "string"}}},
    "required": ["one_liner", "key_features", "differentials", "red_flags", "investigations", "management", "mnemonic", "pearls"]}

SYN_PROMPT = """You are a teacher summarising one clinical case for a medical student. Use ONLY facts stated in the CASE below; you may add the standard
textbook differential diagnoses, and the standard name of a mnemonic, but nothing about this patient that is not in the CASE.
one_liner: one sentence (age, sex, presenting problem, diagnosis). key_features: 4 to 6 short points that point to the diagnosis. differentials: 3 or 4
conditions that could look similar, with one short line each for and against, using the CASE. red_flags: 3 to 5 danger signs or complications to watch for.
investigations: the tests that matter, with the finding in this case (use the CASE; write "not given" if absent). management: the key steps in order.
mnemonic: a standard mnemonic if one exists for this disease, else an empty string. pearls: 2 or 3 exam pearls.

CASE
Title: {title}
Diagnosis: {disease}
{body}"""


def _case_text(c: dict) -> str:
    k = c["content"]
    parts = [f"Patient: {k.get('patient', '')}", f"Summary: {k.get('abstract', '')}"]
    for key, label in STAGES:
        if k.get(key):
            parts.append(f"{label}: " + "; ".join(k[key]))
    if k.get("outcome"):
        parts.append("Outcome: " + k["outcome"])
    return "\n".join(parts)


def related_images(c: dict, n: int = 8) -> list[dict]:
    """More pictures from the library for this disease, other than those the faculty attached."""
    have = {r["id"] for r in c.get("image_rows", [])}
    out: list[dict] = []
    seen = set()
    qs = [c["disease"], c["title"], f"{c['disease']} ECG", f"{c['disease']} imaging", f"{c['disease']} specimen", f"{c['disease']} histology"]
    for q in qs:
        for r in library.find(q, 4):
            if r["id"] not in have and r["id"] not in seen and library.score(q, r) >= 1:
                seen.add(r["id"])
                out.append({"id": r["id"], "file": r["file"], "topic": r["topic"], "caption": r["caption"]})
    return out[:n]


async def synthesis(c: dict) -> dict:
    data = await llm.chat_json(SYN_PROMPT.format(title=c["title"], disease=c["disease"], body=_case_text(c)[:6000]), SYN_SCHEMA, model=CFG["reason_model"], temperature=0.1, max_tokens=1400)
    for k in ("key_features", "red_flags", "management", "pearls"):
        data[k] = [str(x)[:220] for x in data.get(k, [])][:7]
    data["differentials"] = [{"dx": str(d.get("dx", ""))[:80], "for": str(d.get("for", ""))[:200], "against": str(d.get("against", ""))[:200]} for d in data.get("differentials", [])][:5]
    data["investigations"] = [{"test": str(d.get("test", ""))[:80], "finding": str(d.get("finding", ""))[:200]} for d in data.get("investigations", [])][:8]
    data["one_liner"] = str(data.get("one_liner", ""))[:300]
    data["mnemonic"] = str(data.get("mnemonic", ""))[:200]
    return data
