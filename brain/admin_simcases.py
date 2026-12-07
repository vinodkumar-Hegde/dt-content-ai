"""Admin routes for authoring clinical scenarios (the "Cases" tab of the Admin portal).

The case format is in SIMCASE_SCHEMA.md. Everything the doctor types is cleaned on save (allowed values, sensible ranges, unique ids, no dangling
references) and the list of things that were fixed comes back as `warnings` so the Admin can say so in plain words.
"""
from __future__ import annotations

import copy
import json
import re
import uuid

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from . import modules, simcases

router = APIRouter()

CATS = ["assess", "investigate", "treat", "procedure", "consult", "support", "dispose"]
KINDS = ["critical", "helpful", "neutral", "unnecessary", "harmful"]
RHYTHMS = ["sinus", "st_elev", "af", "vt", "vf", "brady", "asystole", "sinus_tach"]
ORGANS = ["heart", "lungs", "brain", "kidney", "liver", "stomach", "intestine", "pancreas", "thyroid", "bone", "eye", "ear", "skin", "blood", "uterus", "whole"]
SECTIONS = ["history", "examination", "investigations", "management", "pearls"]
BASE_RANGE = {"hr": (0, 300), "sbp": (0, 300), "dbp": (0, 200), "spo2": (0, 100), "rr": (0, 80), "temp": (25, 45), "gcs": (3, 15)}
DEFAULT_ENDINGS = [("full", "Full recovery", 2), ("comp", "Recovers with complications", 5), ("bad", "Deteriorates", 8), ("death", "Dies", 10)]
LEADS = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]
MODALITIES = ["lab", "imaging", "ecg", "other"]
FLAGS = ["N", "H", "L", "C"]
KNOWN_TOP = {"id", "subject", "speciality", "disease", "title", "organ", "patient", "baseline", "intro", "triage", "sections", "images", "actions", "events", "endings", "ideal_path", "time_limit", "status", "reviewed_by", "verified"}
KNOWN_ACT = {"id", "category", "label", "detail", "minutes", "result", "kind", "effect", "severity", "why", "better", "requires", "blocked_if", "once", "dose", "image", "modality", "delay", "labs", "report", "ecg"}
KNOWN_IDEAL = {"action", "by_minute", "why", "outcome_if_done"}
MAX_IMG = 15 * 1024 * 1024


def _s(v, n=4000) -> str:
    return str(v if v is not None else "").strip()[:n]


def _num(v, lo, hi, default, integer=False):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return default
    x = max(lo, min(hi, x))
    return int(round(x)) if integer else round(x, 1)


def _slug(text: str, taken: set[str], fallback: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")[:30] or fallback
    cid, i = base, 2
    while cid in taken:
        cid = f"{base}_{i}"; i += 1
    taken.add(cid)
    return cid


def _effect(e) -> dict:
    e = e if isinstance(e, dict) else {}
    out = {k: _num(e.get(k), -(60 if k != "temp" else 8), 60 if k != "temp" else 8, 0, k != "temp") for k in ("hr", "sbp", "dbp", "spo2", "rr", "temp")}
    if e.get("rhythm") in RHYTHMS:
        out["rhythm"] = e["rhythm"]
    return out


def _labs(v) -> list[dict]:
    rows = []
    for r in (v if isinstance(v, list) else [])[:40]:
        if not isinstance(r, dict) or not (_s(r.get("test"), 120) or _s(r.get("value"), 60)):
            continue
        f = _s(r.get("flag"), 3).upper()
        rows.append({"test": _s(r.get("test"), 120), "value": _s(r.get("value"), 60), "unit": _s(r.get("unit"), 40), "ref": _s(r.get("ref"), 60), "flag": f if f in FLAGS else "N"})
    return rows


def _ecg(v) -> dict | None:
    if not isinstance(v, dict) or not v:
        return None
    leads = lambda k: [x for x in LEADS if x in (v.get(k) if isinstance(v.get(k), list) else [])]
    return {"rate": _num(v.get("rate"), 20, 250, 80, True), "rhythm": v.get("rhythm") if v.get("rhythm") in RHYTHMS else "sinus", "st_elevation": leads("st_elevation"),
            "st_depression": leads("st_depression"), "t_inversion": leads("t_inversion"), "q_waves": leads("q_waves"), "note": _s(v.get("note"), 400)}


def clean(case: dict) -> tuple[dict, list[str]]:
    """Returns (clean case, warnings). Never raises on bad data; it repairs."""
    w: list[str] = []
    c = copy.deepcopy(case) if isinstance(case, dict) else {}
    out: dict = {"id": _s(c.get("id"), 40)}
    for k, n in (("subject", 60), ("speciality", 60), ("disease", 120), ("title", 160)):
        out[k] = _s(c.get(k), n)
    out["organ"] = c.get("organ") if c.get("organ") in ORGANS else "whole"
    p = c.get("patient") if isinstance(c.get("patient"), dict) else {}
    out["patient"] = {"name": _s(p.get("name"), 80), "age": _num(p.get("age"), 0, 120, 40, True), "sex": "F" if _s(p.get("sex")).upper().startswith("F") else "M" if _s(p.get("sex")).upper().startswith("M") else _s(p.get("sex"), 10),
                      "occupation": _s(p.get("occupation"), 80), "setting": _s(p.get("setting"), 200), "background": _s(p.get("background")), "complaint": _s(p.get("complaint"), 300)}
    b = c.get("baseline") if isinstance(c.get("baseline"), dict) else {}
    dflt = {"hr": 90, "sbp": 120, "dbp": 80, "spo2": 98, "rr": 16, "temp": 37.0, "gcs": 15}
    out["baseline"] = {k: _num(b.get(k), lo, hi, dflt[k], k != "temp") for k, (lo, hi) in BASE_RANGE.items()}
    out["baseline"]["rhythm"] = b.get("rhythm") if b.get("rhythm") in RHYTHMS else "sinus"
    out["intro"] = _s(c.get("intro"))
    out["triage"] = _s(c.get("triage"), 1500)
    sec = c.get("sections") if isinstance(c.get("sections"), dict) else {}
    out["sections"] = {k: _s(sec.get(k), 20000) for k in SECTIONS}
    # images
    imgs, ids = [], set()
    for i, im in enumerate(c.get("images") or []):
        if not isinstance(im, dict) or not _s(im.get("file")).startswith("/media/"):
            continue
        imgs.append({"id": _slug(_s(im.get("id"), 30) or f"img{i + 1}", ids, f"img{i + 1}"), "file": _s(im["file"], 200), "caption": _s(im.get("caption"), 300)})
    out["images"] = imgs
    # actions
    acts, taken, keep_ids = [], set(), {}
    for i, a in enumerate(c.get("actions") or []):
        if not isinstance(a, dict) or not _s(a.get("label"), 200):
            continue
        aid = _slug(_s(a.get("id"), 30) if _s(a.get("id"), 30) not in taken else _s(a.get("label"), 30), taken, f"a{i + 1}")
        keep_ids[_s(a.get("id"), 30)] = aid
        cat = a.get("category") if a.get("category") in CATS else "assess"
        kind = a.get("kind") if a.get("kind") in KINDS else "neutral"
        row = {"id": aid, "category": cat, "label": _s(a.get("label"), 200), "detail": _s(a.get("detail"), 300), "minutes": _num(a.get("minutes"), 0, 600, 5, True),
               "result": _s(a.get("result")), "kind": kind, "effect": _effect(a.get("effect")), "severity": _num(a.get("severity"), -3, 3, 0, True),
               "why": _s(a.get("why")), "better": _s(a.get("better")), "requires": a.get("requires") or [], "blocked_if": a.get("blocked_if") or [], "once": bool(a.get("once", True)), "dose": _s(a.get("dose"), 300)}
        row["image"] = _s(a.get("image"), 30)
        if cat == "investigate" or a.get("modality") in MODALITIES:
            mod = a.get("modality") if a.get("modality") in MODALITIES else ("ecg" if a.get("ecg") else "lab" if a.get("labs") else "other")
            row["modality"] = mod
            row["minutes"] = _num(a.get("minutes") if a.get("minutes") not in (None, "") else 1, 0, 240, 1, True)
            row["delay"] = _num(a.get("delay"), 0, 240, {"ecg": 5, "lab": 25, "imaging": 30}.get(mod, 15), True)
            row["labs"] = _labs(a.get("labs"))
            row["report"] = _s(a.get("report"), 6000)
            ecg = _ecg(a.get("ecg"))
            if ecg:
                row["ecg"] = ecg
        row.update({k: copy.deepcopy(v) for k, v in a.items() if k not in KNOWN_ACT})
        acts.append(row)
    img_ids = {i["id"] for i in imgs}
    idset = {a["id"] for a in acts}
    for a in acts:
        if a["image"] and a["image"] not in img_ids:
            if a["image"]:
                w.append(f"“{a['label']}” used a picture that is no longer in the case. It was detached.")
            a["image"] = ""
        for f in ("requires", "blocked_if"):
            good = [x for x in (a[f] if isinstance(a[f], list) else []) if x in idset and x != a["id"]]
            if len(good) != len(a[f] if isinstance(a[f], list) else []):
                w.append(f"“{a['label']}” pointed at an action that no longer exists. That link was removed.")
            a[f] = good
        if not a["image"]:
            a.pop("image")
    out["actions"] = acts
    # events
    evs, etaken = [], set()
    for i, e in enumerate(c.get("events") or []):
        if not isinstance(e, dict):
            continue
        eid = _slug(_s(e.get("id"), 30), etaken, f"ev{i + 1}")
        unless = [x for x in (e.get("unless") or []) if x in idset]
        need = [x for x in (e.get("needs_action") or []) if x in idset]
        if len(unless) != len(e.get("unless") or []) or len(need) != len(e.get("needs_action") or []):
            w.append(f"Event at minute {_num(e.get('at_minute'), 0, 600, 0, True)} pointed at an action that no longer exists. That link was removed.")
        evs.append({"id": eid, "at_minute": _num(e.get("at_minute"), 0, 600, 10, True), "unless": unless, "narrative": _s(e.get("narrative")), "effect": _effect(e.get("effect")),
                    "severity": _num(e.get("severity"), -3, 3, 0, True), "needs_action": need, "needs_within": _num(e.get("needs_within"), 1, 300, 5, True)})
    out["events"] = evs
    # endings
    given = {x.get("id"): x for x in (c.get("endings") or []) if isinstance(x, dict)}
    ends = []
    for eid, title, ms in DEFAULT_ENDINGS:
        g = given.get(eid, {})
        ends.append({"id": eid, "title": _s(g.get("title"), 80) or title, "max_severity": _num(g.get("max_severity"), 0, 10, ms, True), "narrative": _s(g.get("narrative"))})
    ends.sort(key=lambda x: x["max_severity"])
    out["endings"] = ends
    # ideal path
    ideal = []
    for s in c.get("ideal_path") or []:
        if not isinstance(s, dict):
            continue
        if s.get("action") not in idset:
            w.append("A step of the ideal approach pointed at an action that no longer exists and was removed.")
            continue
        ideal.append({"action": s["action"], "by_minute": _num(s.get("by_minute"), 0, 600, 10, True), "why": _s(s.get("why")),
                      "outcome_if_done": _s(s.get("outcome_if_done"), 1500), **{k: copy.deepcopy(v) for k, v in s.items() if k not in KNOWN_IDEAL}})
    out["ideal_path"] = ideal
    out["time_limit"] = _num(c.get("time_limit"), 5, 1440, 120, True)
    for k, v in c.items():
        if k not in KNOWN_TOP and k not in out:
            out[k] = v
    return out, w


def _problems(case: dict) -> list[str]:
    """What is still missing, for publishing."""
    p = []
    if not case.get("disease"):
        p.append("The disease is not named.")
    if not any(a["kind"] == "critical" for a in case.get("actions", [])):
        p.append("No action is marked Essential.")
    if not case.get("actions"):
        p.append("There are no actions for the student to take.")
    return p


def _wrap(case: dict | None, warnings=None) -> dict:
    if not case:
        raise HTTPException(404, "That case was not found.")
    return {"case": case, "warnings": warnings or []}


def _save(body: dict, cid: str | None = None) -> dict:
    if cid:
        body = {**body, "id": cid}
    cleaned, warnings = clean(body)
    status = body.get("status") if body.get("status") in ("draft", "published") else "draft"
    old = simcases.get(cleaned["id"]) if cleaned["id"] else None
    if old and "status" not in body:
        status = old["status"]
    reviewed = _s(body.get("reviewed_by"), 80) if "reviewed_by" in body else (old or {}).get("reviewed_by", "")
    if status == "published" and _problems(cleaned):
        raise HTTPException(400, "Cannot publish yet: " + " ".join(_problems(cleaned)))
    saved = simcases.save(cleaned, status, reviewed)
    return {"case": saved, "warnings": warnings}


# NB: fixed paths (image, draft, import) are declared before the /{case_id} routes.
@router.get("/api/admin/simcases")
async def list_cases(subject: str = "", status: str = ""):
    return {"cases": simcases.listing(subject, status)}


@router.post("/api/admin/simcases")
async def create_case(body: dict | None = None):
    body = body or {}
    blank, _ = clean({"subject": body.get("subject"), "speciality": body.get("speciality"), "disease": body.get("disease"),
                      "title": _s(body.get("title")) or _s(body.get("disease")) or "New case"})
    saved = simcases.save(blank)
    return {"case": saved}


@router.post("/api/admin/simcases/image")
async def upload_image(file: UploadFile = File(...)):
    raw = await file.read()
    name = (file.filename or "").lower()
    ext = name.rsplit(".", 1)[-1] if "." in name else ""
    if ext == "jpeg":
        ext = "jpg"
    if ext not in ("jpg", "png", "webp"):
        raise HTTPException(400, "Please choose a JPG, PNG or WebP picture.")
    if len(raw) > MAX_IMG:
        raise HTTPException(400, "That picture is larger than 15 MB. Please make it smaller.")
    magic = {"jpg": raw[:3] == b"\xff\xd8\xff", "png": raw[:8] == b"\x89PNG\r\n\x1a\n", "webp": raw[:4] == b"RIFF" and raw[8:12] == b"WEBP"}[ext]
    if not magic:
        raise HTTPException(400, "That file does not look like a real picture.")
    stem = re.sub(r"[^a-z0-9]+", "-", name.rsplit(".", 1)[0]).strip("-")[:30] or "image"
    fname = f"case-{stem}-{uuid.uuid4().hex[:8]}.{ext}"
    (modules.MEDIA / fname).write_bytes(raw)
    return {"file": "/media/" + fname, "id": "img" + uuid.uuid4().hex[:5]}


@router.post("/api/admin/simcases/draft")
async def draft_case(body: dict):
    disease, subject, spec = _s(body.get("disease"), 120), _s(body.get("subject"), 60), _s(body.get("speciality"), 60)
    if not disease:
        raise HTTPException(400, "Please type the disease first.")
    try:
        from . import sim
        gen = sim.generate_case
    except Exception:
        raise HTTPException(503, "Drafting is not switched on yet. You can still write the case yourself, or import one.")
    try:
        case = await gen(disease, subject, spec)
    except Exception:
        raise HTTPException(502, "The tutor could not draft this case just now. Please try again in a minute, or write it yourself.")
    if not isinstance(case, dict) or not case.get("actions"):
        raise HTTPException(502, "The tutor could not draft this case just now. Please try again in a minute, or write it yourself.")
    case = {**case, "id": "", "disease": case.get("disease") or disease, "subject": case.get("subject") or subject, "speciality": case.get("speciality") or spec}
    cleaned, warnings = clean(case)
    return {"case": cleaned, "warnings": warnings}


@router.post("/api/admin/simcases/import")
async def import_case(body: dict):
    case = body.get("case") if isinstance(body.get("case"), dict) else body
    if not isinstance(case, dict) or not _s(case.get("disease")) or not isinstance(case.get("actions"), list):
        raise HTTPException(400, "This file is not a case. It needs a disease and a list of actions.")
    case = {**case, "id": "", "status": "draft", "reviewed_by": ""}
    r = _save(case)
    return r


@router.get("/api/admin/simcases/{case_id}")
async def get_case(case_id: str):
    return _wrap(simcases.get(case_id))


@router.put("/api/admin/simcases/{case_id}")
async def put_case(case_id: str, body: dict):
    return _save(body, case_id)


@router.post("/api/admin/simcases/{case_id}/publish")
async def publish(case_id: str, body: dict | None = None):
    c = simcases.get(case_id)
    if not c:
        raise HTTPException(404, "That case was not found.")
    bad = _problems(c)
    if bad:
        raise HTTPException(400, "Cannot publish yet: " + " ".join(bad))
    return _wrap(simcases.save(c, "published", _s((body or {}).get("reviewed_by"), 80) or c.get("reviewed_by", "")))


@router.post("/api/admin/simcases/{case_id}/unpublish")
async def unpublish(case_id: str):
    c = simcases.get(case_id)
    if not c:
        raise HTTPException(404, "That case was not found.")
    return _wrap(simcases.save(c, "draft", c.get("reviewed_by", "")))


@router.post("/api/admin/simcases/{case_id}/duplicate")
async def duplicate(case_id: str):
    c = simcases.get(case_id)
    if not c:
        raise HTTPException(404, "That case was not found.")
    c = {**c, "id": "", "title": (c.get("title") or "Case") + " (copy)"}
    return _wrap(simcases.save(c, "draft", ""))


@router.delete("/api/admin/simcases/{case_id}")
async def remove(case_id: str):
    simcases.delete(case_id)
    return {"ok": True}


@router.get("/api/admin/simcases/{case_id}/export")
async def export(case_id: str):
    c = simcases.get(case_id)
    if not c:
        raise HTTPException(404, "That case was not found.")
    for k in ("status", "reviewed_by", "verified"):
        c.pop(k, None)
    name = re.sub(r"[^a-z0-9]+", "-", (c.get("title") or "case").lower()).strip("-")[:50] or "case"
    return Response(json.dumps(c, indent=2, ensure_ascii=False), media_type="application/json", headers={"Content-Disposition": f'attachment; filename="{name}.json"'})
