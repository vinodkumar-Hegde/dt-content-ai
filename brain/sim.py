"""Scenario engine, generator side: deep, situation-based cases in the SIMCASE_SCHEMA.md format.

`generate_case(disease, subject, speciality)` builds a full case in three stages (patient, actions, events/endings/ideal path), repairs everything
server-side, and caches it in sim_cache2 so the next student gets it instantly. Generated cases are never marked verified.
"""
from __future__ import annotations

import asyncio
import json
import re
import time

from . import llm, medboard
from .memory import store

store.x("""CREATE TABLE IF NOT EXISTS sim_cache2(key TEXT PRIMARY KEY, disease TEXT, subject TEXT, body TEXT, created REAL)""")

# (subject, speciality, [diseases])
CATALOG = [
    ("Medicine", "Cardiology", ["Acute myocardial infarction", "Heart failure", "Atrial fibrillation", "Infective endocarditis"]),
    ("Medicine", "Pulmonology", ["Pulmonary embolism", "Asthma exacerbation", "Community-acquired pneumonia", "Tension pneumothorax"]),
    ("Medicine", "Neurology", ["Ischaemic stroke", "Guillain-Barre syndrome", "Bacterial meningitis", "Status epilepticus"]),
    ("Medicine", "Endocrinology", ["Diabetic ketoacidosis", "Thyrotoxic crisis", "Adrenal crisis"]),
    ("Medicine", "Gastroenterology", ["Upper GI bleed"]),
    ("Medicine", "Nephrology", ["Acute kidney injury", "Hyperkalaemia"]),
    ("Medicine", "Infectious disease", ["Septic shock", "Severe malaria", "Dengue with warning signs"]),
    ("Surgery", "Gastrointestinal surgery", ["Acute pancreatitis", "Acute appendicitis"]),
    ("Obstetrics and Gynaecology", "Obstetrics", ["Severe pre-eclampsia", "Postpartum haemorrhage"]),
]
SUBJECT_ORDER = ["Medicine", "Surgery", "Obstetrics and Gynaecology", "Paediatrics"]
CATS = ["assess", "investigate", "treat", "procedure", "consult", "support", "dispose"]
LEADS = ["I", "II", "III", "aVR", "aVL", "aVF", "V1", "V2", "V3", "V4", "V5", "V6"]
MODS = ["lab", "imaging", "ecg", "other"]
FLAGS = ["N", "H", "L", "C"]
KINDS = ["critical", "helpful", "neutral", "unnecessary", "harmful"]
RHYTHMS = ["sinus", "st_elev", "af", "vt", "vf", "brady", "asystole", "sinus_tach"]
ORGANS = ["heart", "lungs", "brain", "kidney", "liver", "stomach", "intestine", "pancreas", "thyroid", "bone", "eye", "ear", "skin", "blood", "uterus", "whole"]
CAUTION = "Not yet reviewed by our faculty: confirm key facts, doses and numbers with your textbook."
SYSTEMS = ["heart", "lungs", "perfusion", "brain", "kidney", "metabolic"]
_VR = {"hr": (20, 220), "sbp": (40, 240), "dbp": (20, 140), "spo2": (50, 100), "rr": (4, 60), "temp": (33.0, 42.0), "gcs": (3, 15)}
_DR = {"hr": 60, "sbp": 60, "dbp": 40, "spo2": 15, "rr": 15, "temp": 3, "gcs": 6}


def subject_of(disease: str) -> tuple[str, str]:
    for sub, spec, ds in CATALOG:
        if disease in ds:
            return sub, spec
    return "Medicine", ""


# ------------------------------------------------------------------ schemas
_N = {"type": "number"}
_S = {"type": "string"}
_LIST = {"type": "array", "items": _S}
_BASE = {"type": "object", "properties": {**{k: _N for k in _VR}, "rhythm": {"type": "string", "enum": RHYTHMS}}, "required": list(_VR) + ["rhythm"]}
_EFF = {"type": "object", "properties": {**{k: _N for k in _VR}, "rhythm": {"type": "string", "enum": RHYTHMS + [""]}}}
SCHEMA_A = {"type": "object", "properties": {
    "title": _S, "triage": _S, "organ": {"type": "string", "enum": ORGANS},
    "patient": {"type": "object", "properties": {"name": _S, "age": {"type": "integer"}, "sex": _S, "occupation": _S, "setting": _S, "background": _S, "complaint": _S},
                "required": ["name", "age", "sex", "setting", "background", "complaint"]},
    "baseline": _BASE, "start_severity": {"type": "integer"}, "intro": _S,
    "systems": {"type": "object", "properties": {k: {"type": "integer"} for k in SYSTEMS}},
    "sections": {"type": "object", "properties": {k: _S for k in ("history", "examination", "investigations", "management", "pearls")},
                 "required": ["history", "examination", "investigations", "management", "pearls"]},
}, "required": ["title", "organ", "patient", "baseline", "intro", "sections"]}
_LAB = {"type": "object", "properties": {"test": _S, "value": _S, "unit": _S, "ref": _S, "flag": {"type": "string", "enum": FLAGS}}, "required": ["test", "value", "flag"]}
_ECG = {"type": "object", "properties": {"rate": {"type": "integer"}, "rhythm": _S, "st_elevation": _LIST, "st_depression": _LIST, "t_inversion": _LIST, "q_waves": _LIST, "note": _S}}
_RESP = {"type": "object", "properties": {"mechanism": _LIST, "onset": {"type": "integer"}, "systems": {"type": "object", "properties": {k: {"type": "integer"} for k in SYSTEMS}},
                                          "marker": _S, "note": _S}}
_ACT = {"type": "object", "properties": {
    "response": _RESP, "illustration": _S,
    "modality": {"type": "string", "enum": MODS + [""]}, "delay": {"type": "integer"}, "labs": {"type": "array", "items": _LAB}, "report": _S, "ecg": _ECG,
    "id": _S, "category": {"type": "string", "enum": CATS}, "label": _S, "detail": _S, "minutes": {"type": "integer"}, "result": _S,
    "kind": {"type": "string", "enum": KINDS}, "effect": _EFF, "severity": {"type": "integer"}, "why": _S, "better": _S, "dose": _S,
    "requires": _LIST, "blocked_if": _LIST}, "required": ["id", "category", "label", "minutes", "result", "kind", "effect", "severity", "why"]}
SCHEMA_B = {"type": "object", "properties": {"actions": {"type": "array", "items": _ACT}}, "required": ["actions"]}
SCHEMA_C = {"type": "object", "properties": {
    "events": {"type": "array", "items": {"type": "object", "properties": {
        "id": _S, "at_minute": {"type": "integer"}, "unless": _LIST, "narrative": _S, "effect": _EFF, "severity": {"type": "integer"},
        "needs_action": _LIST, "needs_within": {"type": "integer"}}, "required": ["id", "at_minute", "narrative", "effect", "severity"]}},
    "endings": {"type": "array", "items": {"type": "object", "properties": {"id": _S, "title": _S, "max_severity": {"type": "integer"}, "narrative": _S},
                                           "required": ["title", "max_severity", "narrative"]}},
    "ideal_path": {"type": "array", "items": {"type": "object", "properties": {"action": _S, "by_minute": {"type": "integer"}, "why": _S, "outcome_if_done": _S}, "required": ["action", "by_minute", "why"]}},
    "time_limit": {"type": "integer"}}, "required": ["events", "endings", "ideal_path"]}

# ------------------------------------------------------------------ prompts
_ROLE = ("You are a senior Indian clinician and medical educator writing a deep, realistic patient scenario for MBBS / NEET PG / FMGE students. "
         "Use standard Indian practice, correct drug names, exact doses, routes and frequencies, and textbook numbers. Respond with JSON only.\n")

P_A = _ROLE + """Disease: {disease}  (subject: {subject}{spec})
Write the patient and the starting situation. Do NOT name the disease in the title, intro or complaint.
- title: a short human headline for the case (e.g. 'Breathless after a long bus ride').
- organ: the main organ affected.
- patient: name = leave empty (patients are never named), age, sex (M/F), occupation, setting (where, e.g. 'Emergency department, district hospital'), background (2 sentences: comorbidities, habits, medicines), complaint (one short line with duration).
- baseline: the vitals at arrival (hr, sbp, dbp, spo2, rr, temp in Celsius, gcs 3-15, rhythm). They must be abnormal the way this disease makes them.
- systems: starting health 0-100 (100 normal) of heart, lungs, perfusion, brain, kidney, metabolic for THIS patient at arrival (e.g. perfusion 60 when shocked, lungs 90 when the chest is clear).
- start_severity: how sick the patient is now on 0 to 10 (a stable patient 2, a critical one 5 or 6).
- triage: 3 to 5 SHORT sentences, the triage nurse's handover at minute 0: who brought the patient, what happened, what the nurse sees. NO diagnosis and NO hints.
- intro: 2 to 3 sentences of scene-setting narrative with the time of day, who brought the patient and what the triage nurse says. Present tense, no diagnosis.
- sections: plain-text teaching notes, 3 to 5 sentences each: history (key questions and what they reveal), examination (key signs), investigations (what to order and expected findings), management (stepwise with exact drugs and doses), pearls (high-yield exam points)."""

P_B1 = _ROLE + """Disease: {disease}.
Patient: {pt}
Vitals now: {base}.
Write the ASSESSMENT and INVESTIGATION actions the student may choose in the first minutes of this case (the student is the treating doctor). Return {n} actions:
- category 'assess' (focused history questions, general and systemic examination, bedside monitoring, e.g. 'Ask about onset and radiation of pain', 'Examine the chest', 'Check capillary blood glucose') about 6 and category 'investigate' (ECG, blood tests, ABG, imaging, specific tests) about 8.
- label: short action name. detail: a short qualifier. minutes: realistic clock cost (history 2, examination 3, ECG 5, labs 15-45, CT 30).
- result: what the student finds, with realistic numbers and units, 1 or 2 sentences. Specific to this patient and disease.
- kind: critical (must-do for the diagnosis), helpful, neutral, unnecessary (a pointless or low-value test) or harmful (delays care or risks the patient). Include 3 or 4 critical, and 2 or 3 unnecessary or wasteful ones (e.g. a test that takes long and changes nothing).
- effect: change to vitals (deltas, mostly 0; rhythm only if it changes). severity: -3 to 3 (usually 0 for assessment; -1 for a critical diagnostic step; +1 for a wasteful step that burns time).
- why: one sentence on why this is right or wrong. better: one sentence on the ideal way to do it (timing, who reads it). 
- id: short lower_snake_case unique id. requires/blocked_if: usually empty arrays; for example a repeat ECG may require the first one.
Make the findings tell a story so a clever student reaches the diagnosis.
INVESTIGATIONS (category 'investigate') must be written like real reports, never hinting at the diagnosis in their wording:
- modality: lab, imaging, ecg or other. minutes: 1 (the time the order takes). delay: minutes until the result is available (ecg 5, point-of-care test 5, lab 25-60, x-ray 15-30, CT/MRI/echo 30-60).
- lab: labs array of 3 to 10 rows (test, value, unit, ref = reference range such as '13.0 - 17.0' or '< 0.04', flag N/H/L/C) with realistic numbers for this patient; C only for critical values. Leave result as a one-line summary.
- imaging / other: report in the form 'Technique: ... Findings: ... Impression: ...'.
- ecg: an ecg object with rate, rhythm (sinus or af), st_elevation, st_depression, t_inversion and q_waves as lists of leads from I II III aVR aVL aVF V1 V2 V3 V4 V5 V6, and a note."""

P_B2 = _ROLE + """Disease: {disease}.
Patient: {pt}
Vitals now: {base}.
Assessment and investigation actions already written (do not repeat them): {have}.
Write the MANAGEMENT actions the student may choose. Return {n} actions:
- category 'treat' (about 9: first-line drugs and fluids with the exact drug, dose, route, frequency in 'dose', plus 2 or 3 harmful or contraindicated drugs a careless doctor might give, and 1 unnecessary one), 'support' (about 4: oxygen with target, IV access, position, nil by mouth, monitoring, catheter, counselling), 'procedure' (about 3: a definitive or life-saving procedure, plus a risky one), 'consult' (about 3: specialist, ICU team, blood bank, referral), 'dispose' (exactly 3: admit to ICU, admit to ward, discharge or refer; each ends the case).
- label: short name. detail: a short qualifier. dose: the exact dose text for treat actions (e.g. 'Aspirin 300 mg chewed stat'). minutes: realistic clock cost (drug 2, procedure 20-60, consult 10).
- result: what happens after, 1 or 2 sentences, with vital-sign or clinical response. effect: deltas to vitals (good treatment improves them, a harmful drug worsens them, e.g. hypotension). severity: critical/helpful treat actions -1 to -3, harmful +2 or +3, neutral 0. 
- kind: critical (life-saving first-line step), helpful, neutral, unnecessary, or harmful. Include 4 or 5 critical.
- For any follow-up investigation use the same modality/delay/labs/report/ecg fields as above.
- why: one sentence of reasoning. better: when kind is not critical/helpful, say what to do instead; otherwise the ideal timing.
- requires: ids that must be done first (e.g. a drug that needs IV access requires 'iv_access'; thrombolysis requires the diagnosis test id; use ids from the list above or from this list). blocked_if: ids that make this action unsafe or pointless (e.g. a second definitive therapy).
- A drug or procedure is critical or helpful ONLY if it is correct for THIS patient's own vitals and findings. Anything contraindicated by this patient's findings (for example nitrates or beta-blockers with low blood pressure, a second definitive therapy, a drug the history makes unsafe) must be kind harmful with a clear why, and must not be recommended anywhere else.
- response (for every treat, procedure and support action): mechanism = 2 to 4 SHORT steps of the pharmacology or physiology in order (receptor/enzyme/cascade, e.g. 'Aspirin blocks COX-1 in platelets', 'Thromboxane A2 falls', 'Platelets stop clumping'), onset = minutes until the effect shows (0 to 180), systems = change in health of heart, lungs, perfusion, brain, kidney, metabolic once it acts (-30 to +30; negative when the action is harmful for THIS patient and its mechanism then shows the adverse pathway), marker = the lab or sign that tracks it (e.g. 'troponin', 'lactate', 'blood pressure'), note = one line.
- illustration: optional one word for the picture (pill, vial, syringe, ivbag, mask, neb, inhaler, defibrillator, pads, vent, laryngo, drain, foley, cannula, carm, ot, bloodbag).
- id: short lower_snake_case unique id. Dispose actions: result states where the patient goes and the state on arrival."""

P_C = _ROLE + """Disease: {disease}.
Patient: {pt}
Baseline vitals: {base}, starting severity {sev} of 10.
All actions the student can take (id | category | label | kind):
{acts}
Write the case logic.
- events: 4 to 6 happenings that the PATIENT'S CONDITION causes (not things the student does). Each has: at_minute (clock minute, 10 to 90), unless (array of action ids from the list that PREVENT this event; never empty), narrative, effect (vitals deltas), severity (1 to 3), and optional needs_action (ids of actions that rescue the situation) with needs_within (minutes).
  Include (a) a deterioration that hits if the critical diagnostic or treatment steps are not done in time (unless = those critical action ids, at_minute 20 to 40), (b) a dangerous complication partway (arrhythmia, arrest, bleeding, seizure, respiratory failure) with needs_action = the rescue action ids and needs_within 3 to 10, (c) a late event if definitive treatment is still missing (at_minute 60 or more), (d) a treatment side effect to be watched for (unless = the safe-practice action ids).
  Example of one event: {{"id": "ev_arrest", "at_minute": 25, "unless": ["start_antibiotics", "iv_fluids"], "narrative": "His pressure collapses to 60 systolic, he stops responding and the monitor alarms.", "effect": {{"sbp": -35, "hr": 25, "spo2": -8, "gcs": -5}}, "severity": 3, "needs_action": ["vasopressor"], "needs_within": 8}}
  Use only ids from the list above. Never write events that merely describe the student's own actions or tests.
- endings: exactly 4 in order: 'Full recovery' (max_severity 2), 'Recovers with complications' (5), 'Deteriorates' (8), 'Dies' (10). Each with a 2 to 3 sentence narrative of the outcome specific to this disease (what the patient is discharged on, complications, follow-up).
- ideal_path: 6 to 10 steps, the ideal textbook sequence using ids of critical or helpful actions from the list, with by_minute (clock minute by which it should be done), why (a sentence with the exact dose or target) and outcome_if_done (one sentence: what would have happened to this patient if the student had done this step in time).
- time_limit: minutes of case time, 90 to 180."""


# ------------------------------------------------------------------ repair
def _num(v, lo, hi, default):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def _s(v, n) -> str:
    return re.sub(r"\s+", " ", str(v or "")).strip()[:n]


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s or "").lower()).strip("_")[:28]


def _baseline(d) -> dict:
    d = d if isinstance(d, dict) else {}
    out = {k: _num(d.get(k), lo, hi, {"hr": 90, "sbp": 120, "dbp": 80, "spo2": 97, "rr": 18, "temp": 37.0, "gcs": 15}[k]) for k, (lo, hi) in _VR.items()}
    for k in ("hr", "sbp", "dbp", "spo2", "rr", "gcs"):
        out[k] = int(round(out[k]))
    out["temp"] = round(out["temp"], 1)
    if out["dbp"] >= out["sbp"]:
        out["dbp"] = max(20, out["sbp"] - 20)
    out["rhythm"] = d.get("rhythm") if d.get("rhythm") in RHYTHMS else "sinus"
    return out


def _effect(d) -> dict:
    d = d if isinstance(d, dict) else {}
    out = {}
    for k, lim in _DR.items():
        v = _num(d.get(k), -lim, lim, 0)
        out[k] = round(v, 1) if k == "temp" else int(round(v))
    if d.get("rhythm") in RHYTHMS:
        out["rhythm"] = d["rhythm"]
    return out


def _ids(v, known: set[str], me: str = "") -> list[str]:
    return [x for x in dict.fromkeys(_slug(i) for i in (v if isinstance(v, list) else [])) if x in known and x != me]


def _fix_actions(raw: list, taken: set[str] | None = None) -> list[dict]:
    out, seen = [], set(taken or ())
    for a in raw if isinstance(raw, list) else []:
        if not isinstance(a, dict) or not a.get("label") or not a.get("result"):
            continue
        cat = a.get("category") if a.get("category") in CATS else "assess"
        kind = a.get("kind") if a.get("kind") in KINDS else "neutral"
        i = _slug(a.get("id")) or _slug(a.get("label")) or f"a{len(seen)}"
        base, n = i, 2
        while i in seen:
            i, n = f"{base}_{n}", n + 1
        seen.add(i)
        sev = int(_num(a.get("severity"), -3, 3, 0))
        if kind == "harmful":
            sev = max(sev, 1)
        elif kind in ("critical", "helpful"):
            sev = min(sev, 0)
            if kind == "critical" and sev == 0 and cat not in ("assess", "investigate"):
                sev = -1
        elif kind == "unnecessary":
            sev = max(0, min(sev, 1))
        if cat in ("assess", "investigate") and sev < 0:
            sev = 0                          # finding things out does not treat the patient; the cost is time
        if kind == "helpful":
            sev = max(sev, -1)
        elif kind == "critical":
            sev = max(sev, -2)
        if cat == "dispose":
            sev = max(sev, -1)
        act = {"id": i, "category": cat, "label": _s(a["label"], 70), "detail": _s(a.get("detail"), 90),
               "minutes": int(_num(a.get("minutes"), 1, 90, 5)), "result": _s(a["result"], 420), "kind": kind,
               "effect": _effect(a.get("effect")), "severity": sev, "why": _s(a.get("why"), 300), "better": _s(a.get("better"), 300),
               "requires": a.get("requires") or [], "blocked_if": a.get("blocked_if") or [], "once": True}
        if _s(a.get("dose"), 120):
            act["dose"] = _s(a.get("dose"), 120)
        _v2(act, a)
        _response(act, a)
        if cat == "dispose":
            act["minutes"] = min(act["minutes"], 15)
        out.append(act)
    return out


def _v2(act: dict, a: dict) -> None:
    """Version 2 fields (SIMCASE_SCHEMA.md): modality, delay, labs, report, ecg. Clamped; investigations only."""
    if act["category"] != "investigate":
        return
    mod = a.get("modality") if a.get("modality") in MODS else ""
    labs = []
    for l in (a.get("labs") if isinstance(a.get("labs"), list) else [])[:24]:
        if isinstance(l, dict) and _s(l.get("test"), 60) and _s(l.get("value"), 24):
            labs.append({"test": _s(l["test"], 60), "value": _s(l["value"], 24), "unit": _s(l.get("unit"), 20), "ref": _s(l.get("ref"), 30),
                         "flag": l.get("flag") if l.get("flag") in FLAGS else "N"})
    ecg = a.get("ecg") if isinstance(a.get("ecg"), dict) else None
    if ecg:
        pick = lambda v: [x for x in dict.fromkeys(v if isinstance(v, list) else []) if x in LEADS]
        ecg = {"rate": int(_num(ecg.get("rate"), 25, 220, 80)), "rhythm": "af" if "af" in str(ecg.get("rhythm", "")).lower() else "sinus", "st_elevation": pick(ecg.get("st_elevation")),
               "st_depression": pick(ecg.get("st_depression")), "t_inversion": pick(ecg.get("t_inversion")), "q_waves": pick(ecg.get("q_waves")), "note": _s(ecg.get("note"), 160)}
        mod = mod or "ecg"
    if labs:
        mod = mod or "lab"
    report = _s(a.get("report"), 900)
    if report:
        mod = mod or "imaging"
    if not mod:
        return
    act["modality"] = mod
    act["minutes"] = min(act["minutes"], 3)
    default = {"ecg": 5, "lab": 25, "imaging": 30, "other": 20}[mod]
    act["delay"] = int(_num(a.get("delay"), 0, 240, default))
    if labs:
        act["labs"] = labs
    if report:
        act["report"] = report
    if ecg:
        act["ecg"] = ecg


def _systems(d) -> dict:
    """Case-level starting health of the six organ systems, 0-100. Missing or invalid -> {} (the student engine derives it)."""
    if not isinstance(d, dict):
        return {}
    return {k: int(round(_num(d.get(k), 0, 100, 100))) for k in SYSTEMS if isinstance(d.get(k), (int, float)) and not isinstance(d.get(k), bool)}


def _response(act: dict, a: dict) -> None:
    """Version 3 `response` for treat / procedure / support actions: 2-4 mechanism steps, onset 0-180, system deltas clamped -30..+30, marker. Tolerates anything."""
    ill = _slug(a.get("illustration"))
    if ill:
        act["illustration"] = ill[:20]
    if act["category"] not in ("treat", "procedure", "support"):
        return
    r = a.get("response")
    if not isinstance(r, dict):
        return
    steps = [_s(x, 110) for x in (r.get("mechanism") if isinstance(r.get("mechanism"), list) else []) if _s(x, 110)][:4]
    if len(steps) < 2:
        return                               # the student engine derives a sensible generic pathway from the label and dose
    sysd = {}
    for k in SYSTEMS:
        v = (r.get("systems") or {}).get(k) if isinstance(r.get("systems"), dict) else None
        if isinstance(v, (int, float)) and not isinstance(v, bool) and round(v):
            sysd[k] = int(round(_num(v, -30, 30, 0)))
    out = {"mechanism": steps, "onset": int(_num(r.get("onset"), 0, 180, 5)), "systems": sysd}
    if _s(r.get("marker"), 40):
        out["marker"] = _s(r.get("marker"), 40)
    if _s(r.get("note"), 200):
        out["note"] = _s(r.get("note"), 200)
    act["response"] = out


def _link(actions: list[dict]) -> None:
    known = {a["id"] for a in actions}
    for a in actions:
        a["requires"] = _ids(a["requires"], known, a["id"])
        a["blocked_if"] = _ids(a["blocked_if"], known, a["id"])
        a["blocked_if"] = [b for b in a["blocked_if"] if b not in a["requires"]]


_DISPOSE = [
    ("admit_icu", "Admit to ICU / critical care", "monitored bed, senior review", "helpful", -1, "He is shifted to the ICU with continuous monitoring and a specialist team.", "Unstable patients belong in a monitored bed.", "Shift to ICU once the first-line treatment has started."),
    ("admit_ward", "Admit to the ward", "routine monitoring", "neutral", 0, "He is shifted to a general ward bed with 4-hourly vitals.", "A ward bed is acceptable only when the patient is stable.", "Unstable patients need a monitored bed."),
    ("discharge_home", "Discharge home with advice", "review in a week", "harmful", 3, "He goes home. Within hours the relatives call: he is worse again.", "An acutely ill patient must not be discharged before stabilisation and observation.", "Admit and observe until stable."),
]


def _ensure_dispose(actions: list[dict]) -> None:
    have = {a["id"] for a in actions}
    if any(a["category"] == "dispose" for a in actions):
        return
    for i, lab, det, kind, sev, res, why, better in _DISPOSE:
        if i not in have:
            actions.append({"id": i, "category": "dispose", "label": lab, "detail": det, "minutes": 10, "result": res, "kind": kind, "effect": {}, "severity": sev,
                            "why": why, "better": better, "requires": [], "blocked_if": [], "once": True})


def _fix_events(raw, known: set[str], limit: int, crit: list[str]) -> list[dict]:
    out, seen = [], set()
    for e in raw if isinstance(raw, list) else []:
        if not isinstance(e, dict) or not e.get("narrative"):
            continue
        i = _slug(e.get("id")) or f"ev{len(out) + 1}"
        while i in seen:
            i += "x"
        seen.add(i)
        ev = {"id": i, "at_minute": int(_num(e.get("at_minute"), 8, max(10, limit - 5), 25)), "unless": _ids(e.get("unless"), known),
              "narrative": _s(e["narrative"], 400), "effect": _effect(e.get("effect")), "severity": int(_num(e.get("severity"), 0, 3, 1))}
        if not ev["unless"] and ev["severity"] < 1:
            continue                         # just narrates what the student did; not a real event
        na = _ids(e.get("needs_action"), known)
        if na:
            ev["needs_action"] = na
            ev["needs_within"] = int(_num(e.get("needs_within"), 1, 30, 5))
        out.append(ev)
    out.sort(key=lambda x: x["at_minute"])
    if not any(e["unless"] for e in out) and crit:
        out.append({"id": "ev_delay", "at_minute": 30, "unless": crit[:2], "severity": 2, "effect": {"hr": 15, "sbp": -20, "spo2": -4},
                    "narrative": "Time has passed without the key steps. The patient becomes drowsy and clammy, and the monitor alarms."})
    return out[:7]


def _fix_endings(raw) -> list[dict]:
    d = [("full", "Full recovery", 2, "The patient recovers fully and is discharged with follow-up."),
         ("comp", "Recovers with complications", 5, "The patient survives but has a complicated course and a longer stay."),
         ("bad", "Deteriorates", 8, "The patient deteriorates and needs prolonged intensive care."),
         ("death", "Dies", 10, "Despite efforts, the patient does not survive.")]
    got = [e for e in (raw if isinstance(raw, list) else []) if isinstance(e, dict) and e.get("narrative")]
    got.sort(key=lambda e: _num(e.get("max_severity"), 0, 10, 10))
    out = []
    for n, (i, t, m, nar) in enumerate(d):
        e = got[n] if n < len(got) and len(got) >= 4 else None
        out.append({"id": i, "title": _s(e.get("title"), 60) or t if e else t, "max_severity": m, "narrative": _s(e["narrative"], 600) if e else nar})
    return out


def _fix_ideal(raw, by_id: dict, limit: int) -> list[dict]:
    out, seen = [], set()
    for s in raw if isinstance(raw, list) else []:
        a = _slug(s.get("action")) if isinstance(s, dict) else ""
        if a in by_id and a not in seen:
            seen.add(a)
            if by_id[a]["kind"] not in ("critical", "helpful"):
                by_id[a]["kind"] = "critical"
                by_id[a]["severity"] = min(by_id[a]["severity"], -1)
            out.append({"action": a, "by_minute": int(_num(s.get("by_minute"), 1, limit, 30)), "why": _s(s.get("why"), 300), "outcome_if_done": _s(s.get("outcome_if_done"), 300)})
    if len(out) < 4:
        t = 10
        for a in by_id.values():
            if a["kind"] == "critical" and a["id"] not in seen:
                seen.add(a["id"])
                out.append({"action": a["id"], "by_minute": min(limit, t), "why": a.get("better") or a.get("why") or ""})
                t += 10
    t = 0
    for n, st in enumerate(out):                      # a realistic floor: the student also has to take a history and attach a monitor
        t = max(t + 3, st["by_minute"], 8 + 3 * n)
        st["by_minute"] = min(t, limit)
    return out


def _calibrate(actions: list[dict], ideal: list[dict], events: list[dict]) -> None:
    """Critical means 'on the ideal path or the rescue for an event'; any other 'critical' is only helpful."""
    keep = {s["action"] for s in ideal} | {a for e in events for a in e.get("needs_action", [])}
    for a in actions:
        if a["kind"] == "critical" and a["id"] not in keep:
            a["kind"] = "helpful"
            a["severity"] = max(a["severity"], -1)
        if a["id"] in keep and a["kind"] in ("neutral", "unnecessary", "harmful"):
            a["kind"] = "critical"
            a["severity"] = min(a["severity"], -1)


def _digest(actions: list[dict]) -> str:
    return "\n".join(f"{a['id']} | {a['category']} | {a['label']} | {a['kind']}" for a in actions)


def _chk(cond: bool, msg: str):
    if not cond:
        raise llm.LLMError(msg)


# ------------------------------------------------------------------ generation
async def _ask(prompt: str, schema: dict, tokens: int, check) -> dict:
    last = None
    for _ in range(2):
        try:
            raw = await llm.chat_json(prompt, schema, model=medboard.model(), temperature=0.2, max_tokens=tokens)
            return check(raw)
        except (llm.LLMError, KeyError, TypeError, ValueError, AttributeError) as e:
            last = e
    raise llm.LLMError(f"The patient could not be prepared just now ({last}). Please try again.")


async def _stage_c(disease, pt, bs, sev, actions, by_id):
    def chk_c(raw):
        _chk(isinstance(raw.get("ideal_path"), list) and raw["ideal_path"], "no ideal path")
        return raw
    c = await _ask(P_C.format(disease=disease, pt=pt, base=bs, sev=sev, acts=_digest(actions)), SCHEMA_C, 3600, chk_c)
    limit = int(_num(c.get("time_limit"), 60, 240, 120))
    ideal = _fix_ideal(c.get("ideal_path"), by_id, limit)
    crit = [x["id"] for x in actions if x["kind"] == "critical"]
    events = _fix_events(c.get("events"), set(by_id), limit, crit)
    if sum(1 for e in events if e["unless"]) < 3:     # the small model sometimes narrates instead of writing logic: ask once more, events only
        try:
            r = await llm.chat_json(P_C.format(disease=disease, pt=pt, base=bs, sev=sev, acts=_digest(actions)) + "\nReturn ONLY the events (4 to 6) and an empty endings and ideal_path array. Every event needs a non-empty unless.",
                                    SCHEMA_C, model=medboard.model(), temperature=0.3, max_tokens=2000)
            more = _fix_events(r.get("events"), set(by_id), limit, crit)
            events = sorted({e["narrative"]: e for e in events + more if e["unless"]}.values(), key=lambda e: e["at_minute"])[:7] or events
        except (llm.LLMError, KeyError, TypeError, AttributeError):
            pass
    keyids = [s["action"] for s in ideal]
    if sum(1 for e in events if e["unless"]) < 2 and keyids:        # last resort: generic, but still tied to the ideal path
        events += [{"id": "ev_slow", "at_minute": 30, "unless": keyids[:3], "severity": 2, "effect": {"hr": 15, "sbp": -15, "spo2": -4},
                    "narrative": "Precious time has gone without the key steps. The patient looks worse: more distressed, clammy, and the monitor alarms."},
                   {"id": "ev_late", "at_minute": 65, "unless": keyids[-2:], "severity": 2, "effect": {"hr": 12, "sbp": -15, "spo2": -4},
                    "narrative": "Definitive treatment is still missing. The patient's condition slips further."}]
    return c, events, ideal, limit


async def _generate(disease: str, subject: str, speciality: str) -> dict:
    await medboard.refresh()
    spec = f", speciality: {speciality}" if speciality else ""

    def chk_a(raw):
        _chk(isinstance(raw.get("patient"), dict) and raw["patient"].get("complaint") and raw.get("sections"), "patient missing")
        return raw
    a = await _ask(P_A.format(disease=disease, subject=subject or "Medicine", spec=spec), SCHEMA_A, 1800, chk_a)
    p = a["patient"]
    patient = {"name": _s(p.get("name"), 40) or "The patient", "age": int(_num(p.get("age"), 0, 110, 40)), "sex": _s(p.get("sex"), 8) or "M",
               "occupation": _s(p.get("occupation"), 50), "setting": _s(p.get("setting"), 90) or "Emergency department",
               "background": _s(p.get("background"), 320), "complaint": _s(p.get("complaint"), 160)}
    base = _baseline(a.get("baseline"))
    pt = f"{patient['name']}, {patient['age']} y {patient['sex']}, {patient['background']} Complaint: {patient['complaint']}"
    bs = ", ".join(f"{k} {v}" for k, v in base.items())

    def chk_b(raw):
        acts = _fix_actions(raw["actions"])
        _chk(len(acts) >= 6, "too few actions")
        return acts
    first = await _ask(P_B1.format(disease=disease, pt=pt, base=bs, n=14), SCHEMA_B, 4200, chk_b)
    taken = {x["id"] for x in first}
    have = "; ".join(f"{x['id']} ({x['label']})" for x in first)

    def chk_b2(raw):
        acts = _fix_actions(raw["actions"], taken)
        _chk(len(acts) >= 8, "too few management actions")
        return acts
    second = await _ask(P_B2.format(disease=disease, pt=pt, base=bs, have=have, n=22), SCHEMA_B, 6000, chk_b2)
    actions = first + second
    _ensure_dispose(actions)
    _link(actions)
    by_id = {x["id"]: x for x in actions}
    sev = int(_num(a.get("start_severity"), 0, 9, 5))
    crit = [x["id"] for x in actions if x["kind"] == "critical"]

    c, events, ideal, limit = await _stage_c(disease, pt, bs, sev, actions, by_id)
    _calibrate(actions, ideal, events)
    sections = {k: _s((a.get("sections") or {}).get(k), 1400) for k in ("history", "examination", "investigations", "management", "pearls")}
    return {"subject": subject or "Medicine", "speciality": speciality, "disease": disease, "title": _s(a.get("title"), 120) or disease,
            "organ": a.get("organ") if a.get("organ") in ORGANS else "whole", "patient": patient, "baseline": base,
            "systems": _systems(a.get("systems")), "start_severity": sev, "triage": _s(a.get("triage"), 600), "intro": _s(a.get("intro"), 700), "sections": sections, "images": [], "actions": actions, "events": events,
            "endings": _fix_endings(c.get("endings")), "ideal_path": ideal, "time_limit": limit, "verified": False, "caution": CAUTION}


_locks: dict[str, asyncio.Lock] = {}


def _key(disease: str, subject: str) -> str:
    return "sim2|" + " ".join(re.findall(r"[a-z0-9]+", disease.lower())) + "|" + " ".join(re.findall(r"[a-z0-9]+", (subject or "").lower()))


def cached(disease: str, subject: str = "") -> dict | None:
    r = store.q("SELECT body FROM sim_cache2 WHERE key=?", (_key(disease, subject),))
    return json.loads(r[0]["body"]) if r else None


def cached_diseases() -> set[str]:
    return {" ".join(re.findall(r"[a-z0-9]+", r["disease"].lower())) for r in store.q("SELECT disease FROM sim_cache2")}


async def generate_case(disease: str, subject: str = "", speciality: str = "") -> dict:
    """A deep case in the SIMCASE_SCHEMA format. Cached; the first call per disease takes a few minutes with the local model."""
    disease = disease.strip()
    if not subject or not speciality:
        s, sp = subject_of(disease)
        subject, speciality = subject or s, speciality or sp
    key = _key(disease, subject)
    async with _locks.setdefault(key, asyncio.Lock()):
        hit = cached(disease, subject)
        if hit:
            return hit
        case = await _generate(disease, subject, speciality)
        store.x("INSERT OR REPLACE INTO sim_cache2(key,disease,subject,body,created) VALUES(?,?,?,?,?)", (key, disease, subject, json.dumps(case), time.time()))
        return case
