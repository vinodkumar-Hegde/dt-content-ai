"""Faculty-authored clinical scenarios (the "Disease analysis" simulator).

A case is one JSON document (see SIMCASE_SCHEMA.md). Faculty write it in the Admin (Subject > Disease > Case), save it as a draft, then publish it;
students only ever see published cases. Cases that are not authored are generated on demand by brain/sim.py and are always marked unverified.
"""
from __future__ import annotations

import json
import re
import time
import uuid

from .memory import store

store.x("""CREATE TABLE IF NOT EXISTS sim_cases(id TEXT PRIMARY KEY, subject TEXT, speciality TEXT, disease TEXT, title TEXT, body TEXT,
  status TEXT DEFAULT 'draft', reviewed_by TEXT DEFAULT '', created REAL, updated REAL)""")


def _norm(s: str) -> str:
    return " ".join(sorted(set(re.findall(r"[a-z0-9]+", (s or "").lower()))))


_TITLES = r"(?:Mr|Mrs|Ms|Miss|Shri|Smt|Sri|Dr|Master|Baby)\.?"


def deidentify(case):
    """Remove the patient's name everywhere: students see only gender and age, never a person's name.
    The name field becomes "Male patient" / "Female patient"; the old name (and its parts) in any text becomes "the patient"."""
    if not isinstance(case, dict) or not isinstance(case.get("patient"), dict):
        return case
    p = case["patient"]
    sex = str(p.get("sex") or "").strip().upper()[:1]
    label = "Female patient" if sex == "F" else "Male patient" if sex == "M" else "The patient"
    old = re.sub(r"\s+", " ", str(p.get("name") or "")).strip()
    generic = {"", "the patient", "a patient", "patient", "male patient", "female patient"}
    if old.lower() not in generic:
        words = [w for w in re.split(r"\s+", old) if len(w) > 2]
        pat = re.compile(r"\b(?:" + _TITLES + r"\s*)?(?:" + "|".join(re.escape(w) for w in sorted({old, *words}, key=len, reverse=True)) + r")\b", re.I)

        def walk(x):
            if isinstance(x, str):
                return re.sub(r"(^|[.!?]\s+)the patient", lambda m: m.group(1) + "The patient", pat.sub("the patient", x))
            if isinstance(x, list):
                return [walk(i) for i in x]
            if isinstance(x, dict):
                return {k: walk(v) for k, v in x.items()}
            return x
        rest = {k: walk(v) for k, v in case.items() if k != "patient"}
        case = {**rest, "patient": {k: (walk(v) if k != "name" else v) for k, v in p.items()}}
    case["patient"]["name"] = label
    return case


def _row(r, full: bool = True) -> dict:
    d = {"id": r["id"], "subject": r["subject"], "speciality": r["speciality"], "disease": r["disease"], "title": r["title"],
         "status": r["status"], "reviewed_by": r["reviewed_by"], "updated": r["updated"]}
    if full:
        body = json.loads(r["body"] or "{}")
        body.update({k: d[k] for k in ("id", "subject", "speciality", "disease", "title", "status", "reviewed_by")})
        body["verified"] = r["status"] == "published" and bool(r["reviewed_by"])
        return deidentify(body)
    return d


def save(case: dict, status: str = "draft", reviewed_by: str = "") -> dict:
    """Create or update a case. The id is kept when given, else made. Returns the saved case."""
    cid = (case.get("id") or "").strip() or uuid.uuid4().hex[:12]
    now = time.time()
    old = store.q("SELECT created FROM sim_cases WHERE id=?", (cid,))
    body = {k: v for k, v in case.items() if k not in ("id", "subject", "speciality", "disease", "title", "status", "reviewed_by", "verified")}
    store.x("INSERT OR REPLACE INTO sim_cases(id, subject, speciality, disease, title, body, status, reviewed_by, created, updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (cid, (case.get("subject") or "").strip()[:60], (case.get("speciality") or "").strip()[:60], (case.get("disease") or "").strip()[:120],
             (case.get("title") or case.get("disease") or "Untitled case").strip()[:160], json.dumps(body), status, reviewed_by.strip()[:80],
             old[0]["created"] if old else now, now))
    return get(cid)


def get(case_id: str, published_only: bool = False) -> dict | None:
    r = store.q("SELECT * FROM sim_cases WHERE id=?" + (" AND status='published'" if published_only else ""), (case_id,))
    return _row(r[0]) if r else None


def delete(case_id: str) -> None:
    store.x("DELETE FROM sim_cases WHERE id=?", (case_id,))


def listing(subject: str = "", status: str = "") -> list[dict]:
    """For the Admin: every case (summary only), subject by subject."""
    sql, args = "SELECT * FROM sim_cases WHERE 1=1", []
    if subject:
        sql += " AND subject=?"; args.append(subject)
    if status:
        sql += " AND status=?"; args.append(status)
    return [_row(r, full=False) for r in store.q(sql + " ORDER BY subject, speciality, disease, title", args)]


def catalog() -> list[dict]:
    """For students: published cases grouped Subject > Disease > cases."""
    out: dict[str, dict[str, list[dict]]] = {}
    for r in store.q("SELECT * FROM sim_cases WHERE status='published' ORDER BY subject, disease, title"):
        out.setdefault(r["subject"] or "General", {}).setdefault(r["disease"] or r["title"], []).append(
            {"id": r["id"], "title": r["title"], "speciality": r["speciality"], "verified": bool(r["reviewed_by"])})
    return [{"subject": s, "diseases": [{"disease": d, "cases": cs} for d, cs in ds.items()]} for s, ds in out.items()]


def find(disease: str) -> list[dict]:
    """Published cases whose disease matches (word-for-word, order ignored)."""
    want = _norm(disease)
    return [_row(r) for r in store.q("SELECT * FROM sim_cases WHERE status='published'") if _norm(r["disease"]) == want or _norm(r["title"]) == want]
