"""Clinical calculations done by code, never by a language model.

Why this exists: a model that reads "pH 7.22, PaCO2 24, HCO3 10, vomiting, fast breathing" pattern-matches to "respiratory alkalosis"
without working out the expected PaCO2. It then picks the wrong option with a confident explanation. Arithmetic and range checks are
exactly what a program does reliably and a language model does not, so they are done here:

  1. extract()  reads the laboratory values out of the question (the stem only, never the answer options);
  2. work()     applies each formula in FORMULAS that has its inputs, shows the working, and compares the result with its range;
  3. options()  crosses out every answer option that contradicts a computed result, and says which result;
  4. solve()    puts it together as the worked answer the student sees.

The model is not asked for a number, a comparison or an option letter anywhere in this file.

Each formula is listed for the admin (Answer settings → Clinical calculations). Until a named doctor approves a formula, answers
that use it say so. A formula can be switched off; it is then not used at all.
To add one: add it to FORMULAS, compute it in work(), and add a case to tests/test_clincalc.py.
"""
from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .memory import store

FORMULAS: dict[str, dict] = {
    "primary": {"name": "Primary acid-base disorder", "formula": "pH below 7.35 is acidaemia, above 7.45 alkalaemia. With acidaemia, HCO3 below 22 is a metabolic acidosis and PaCO2 above 45 a respiratory acidosis. With alkalaemia, HCO3 above 26 is a metabolic alkalosis and PaCO2 below 35 a respiratory alkalosis.",
                "reference": "Standard reference ranges: pH 7.35–7.45, PaCO2 35–45 mmHg, HCO3 22–26 mEq/L."},
    "anion_gap": {"name": "Anion gap", "formula": "Anion gap = Na − (Cl + HCO3). Normal is about 12 mEq/L; above 12 is a high anion gap.", "reference": "Standard formula, without potassium."},
    "albumin_gap": {"name": "Anion gap corrected for albumin", "formula": "Corrected anion gap = anion gap + 2.5 × (4.0 − albumin in g/dL), when albumin is below 4.0.", "reference": "Figge and others, Critical Care Medicine 1998."},
    "delta": {"name": "Delta gap (a second metabolic disorder)", "formula": "Starting bicarbonate = measured HCO3 + (anion gap − 12). Above 26 there is also a metabolic alkalosis; below 22 there is also a normal anion gap metabolic acidosis.",
              "reference": "The delta-delta method; thresholds are the normal bicarbonate range 22–26 mEq/L."},
    "winters": {"name": "Winter's formula (breathing in metabolic acidosis)", "formula": "Expected PaCO2 = 1.5 × HCO3 + 8, give or take 2. A measured PaCO2 inside that range is normal compensation; lower is an added respiratory alkalosis; higher is an added respiratory acidosis.",
                "reference": "Albert, Dell and Winters, Annals of Internal Medicine 1967."},
    "alk_comp": {"name": "Expected PaCO2 in metabolic alkalosis", "formula": "Expected PaCO2 = 40 + 0.7 × (HCO3 − 24), give or take 5.", "reference": "Standard compensation rule for metabolic alkalosis."},
    "corrected_na": {"name": "Sodium corrected for glucose", "formula": "Corrected Na = measured Na + 1.6 × (glucose in mg/dL − 100) ÷ 100.", "reference": "Katz, New England Journal of Medicine 1973."},
    "osmolality": {"name": "Effective serum osmolality", "formula": "Effective osmolality = 2 × Na + glucose in mg/dL ÷ 18. Above 320 mOsm/kg is hyperosmolar.", "reference": "Standard formula; 320 mOsm/kg is the threshold used for the hyperosmolar state."},
    "corrected_ca": {"name": "Calcium corrected for albumin", "formula": "Corrected Ca = measured Ca + 0.8 × (4.0 − albumin in g/dL).", "reference": "Standard correction (Payne)."},
    "dka": {"name": "Diabetic ketoacidosis: criteria", "formula": "Glucose above 250 mg/dL, pH below 7.30, HCO3 18 or below, and ketones or a high anion gap.", "reference": "American Diabetes Association consensus statement, Diabetes Care 2009."},
    "dka_k": {"name": "Diabetic ketoacidosis: potassium before insulin", "formula": "K below 3.3 mEq/L: give fluids and potassium, and hold insulin until K is 3.3 or more. K 3.3 to 5.2: start insulin and add potassium to the fluids. K above 5.2: start insulin, give no potassium, recheck.",
              "reference": "American Diabetes Association consensus statement, Diabetes Care 2009."},
    "dka_bicarb": {"name": "Diabetic ketoacidosis: bicarbonate", "formula": "Sodium bicarbonate is considered only when pH is below 6.9.", "reference": "American Diabetes Association consensus statement, Diabetes Care 2009."},
}


def _state(fid: str) -> dict:
    return store.kv_get(f"clincalc:{fid}") or {"status": "draft", "reviewer": ""}


def _on(fid: str) -> bool:
    return _state(fid)["status"] != "off"


# ---------------------------------------------------------------- 1. read the values
_SEP = r"\s*(?:level|value|concentration)?\s*(?:=|:|is|of|was|-)?\s*"
_NUM = r"(\d{1,4}(?:\.\d{1,2})?)"
PATTERNS = {                                           # name: (pattern, lowest believable, highest believable)
    "ph": (r"\bpH" + _SEP + r"(\d\.\d{1,2})", 6.5, 7.9),
    "pco2": (r"\bPa?CO2" + _SEP + _NUM, 8, 130),
    "hco3": (r"\b(?:HCO3|bicarbonate|bicarb)" + _SEP + _NUM, 1, 60),
    "na": (r"\b(?:Na|sodium)" + _SEP + _NUM, 95, 190),
    "k": (r"\b(?:K|potassium)" + _SEP + _NUM, 1, 10),
    "cl": (r"\b(?:Cl|chloride)" + _SEP + _NUM, 55, 140),
    "glucose": (r"\b(?:glucose|blood sugar|RBS|GRBS)" + _SEP + _NUM, 20, 2500),
    "albumin": (r"\balbumin" + _SEP + _NUM, 0.5, 6.5),
    "ca": (r"\b(?:calcium|Ca)" + _SEP + _NUM, 3, 20),
}
_OPT = re.compile(r"(?m)^\s*(?:[*\-•>]\s*)*\(?([A-Ea-e])[.):]\s+(\S.*)$")


def _plain(text: str) -> str:
    """Laboratory values as they are typed or pasted (LaTeX, sub- and superscripts, bold) made into plain words."""
    t = text.translate(str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")).replace("⁺", "").replace("⁻", "").replace("−", "-")
    t = re.sub(r"\\text\{([^}]*)\}", r"\1", t)
    t = re.sub(r"[_^]\{?([0-9+\-]*)\}?", lambda m: m.group(1).strip("+-"), t)
    t = re.sub(r"[$*`\\]", "", t)
    t = re.sub(r"\b(Na|K|Cl|HCO3)[+\-]", r"\1", t)
    return re.sub(r"[ \t]+", " ", t)


def split(text: str) -> tuple[str, list[tuple[str, str]]]:
    """The stem, and the answer options if the question has them."""
    t = _plain(text)
    opts = [(m.group(1).upper(), m.group(2).strip()) for m in _OPT.finditer(t)]
    letters = [o[0] for o in opts]
    if len(opts) < 3 or letters != sorted(set(letters)):
        return t, []
    first = _OPT.search(t)
    return t[:first.start()], opts


def extract(stem: str) -> dict:
    out: dict = {}
    for name, (pat, lo, hi) in PATTERNS.items():
        for m in re.finditer(pat, stem, re.I if name != "ph" else 0):
            v = float(m.group(1))
            if lo <= v <= hi:
                out[name] = v
                break
    if re.search(r"ketone\w*\s*(?:=|:|are|is|were|-)?\s*(?:strongly\s+|markedly\s+)?(?:positive|present|\+)|ketonuria|ketona?emia", stem, re.I):
        out["ketones"] = True
    return out


# ---------------------------------------------------------------- 2. work it out
def _n(x: float) -> str:
    return f"{x:.2f}".rstrip("0").rstrip(".") if abs(x - round(x)) > 1e-9 else str(int(round(x)))


def work(v: dict) -> dict:
    steps: list[dict] = []
    tags: set[str] = set()
    say: dict[str, str] = {}                              # tag → the computed reason, used when an option is crossed out
    used: list[str] = []

    def step(fid: str, working: str, result: str):
        steps.append({"id": fid, "name": FORMULAS[fid]["name"], "formula": FORMULAS[fid]["formula"], "working": working, "result": result})
        used.append(fid)

    ph, pco2, hco3, na, k, cl, glu, alb, ca = (v.get(x) for x in ("ph", "pco2", "hco3", "na", "k", "cl", "glucose", "albumin", "ca"))
    acid = alk = False
    if ph is not None and hco3 is not None and _on("primary"):
        if ph < 7.35:
            if hco3 < 22:
                acid = True
                step("primary", f"pH {_n(ph)} is below 7.35 and HCO3 {_n(hco3)} is below 22.", "Acidaemia from a metabolic acidosis.")
                tags.add("met_acid")
            elif pco2 is not None and pco2 > 45:
                step("primary", f"pH {_n(ph)} is below 7.35, HCO3 {_n(hco3)} is not low and PaCO2 {_n(pco2)} is above 45.", "Acidaemia from a respiratory acidosis.")
                tags.add("resp_acid")
        elif ph > 7.45:
            if hco3 > 26:
                alk = True
                step("primary", f"pH {_n(ph)} is above 7.45 and HCO3 {_n(hco3)} is above 26.", "Alkalaemia from a metabolic alkalosis.")
                tags.add("met_alk")
            elif pco2 is not None and pco2 < 35:
                step("primary", f"pH {_n(ph)} is above 7.45, HCO3 {_n(hco3)} is not high and PaCO2 {_n(pco2)} is below 35.", "Alkalaemia from a respiratory alkalosis.")
                tags.add("resp_alk")
        elif hco3 < 22:
            acid = True                                   # a normal pH with a low bicarbonate: still worked through, the gap decides
    gap = None
    if na is not None and cl is not None and hco3 is not None and _on("anion_gap"):
        gap = na - (cl + hco3)
        step("anion_gap", f"{_n(na)} − ({_n(cl)} + {_n(hco3)}) = {_n(gap)}", f"Anion gap {_n(gap)} mEq/L ({'high' if gap > 12 else 'not high'}; normal is about 12).")
        if alb is not None and alb < 4.0 and _on("albumin_gap"):
            raw = gap
            gap = raw + 2.5 * (4.0 - alb)
            step("albumin_gap", f"{_n(raw)} + 2.5 × (4.0 − {_n(alb)}) = {_n(gap)}", f"Corrected anion gap {_n(gap)} mEq/L, because albumin is low at {_n(alb)} g/dL.")
        if gap > 12:
            tags.add("hagma")
            say["hagma"] = f"the anion gap is {_n(gap)}, which is high"
        elif acid:
            tags.add("nagma")
            say["nagma"] = f"the anion gap is {_n(gap)}, which is not high"
    delta_done = False
    if "hagma" in tags and _on("delta"):
        start = hco3 + (gap - 12)
        delta_done = True
        if start > 26:
            tags.add("met_alk")
            res = f"A starting bicarbonate of {_n(start)} is above 26, so there is ALSO a metabolic alkalosis."
            say["met_alk"] = f"the starting bicarbonate works out at {_n(start)}, above 26"
        elif start < 22:
            tags.add("nagma")
            res = f"A starting bicarbonate of {_n(start)} is below 22, so there is ALSO a normal anion gap metabolic acidosis."
            say["nagma"] = f"the starting bicarbonate works out at {_n(start)}, below 22"
        else:
            res = f"A starting bicarbonate of {_n(start)} is inside 22 to 26, so there is no second metabolic disorder."
        say["delta"] = f"the starting bicarbonate works out at {_n(start)}"
        step("delta", f"{_n(hco3)} + ({_n(gap)} − 12) = {_n(start)}", res)
    comp_done = False
    if acid and pco2 is not None and _on("winters"):
        exp = 1.5 * hco3 + 8
        lo, hi = exp - 2, exp + 2
        comp_done = True
        rng = f"expected PaCO2 is {_n(lo)} to {_n(hi)} and the measured PaCO2 is {_n(pco2)}"
        if pco2 < lo:
            tags.add("resp_alk")
            res = f"Measured PaCO2 {_n(pco2)} is BELOW {_n(lo)} to {_n(hi)}: there is an added respiratory alkalosis."
        elif pco2 > hi:
            tags.add("resp_acid")
            res = f"Measured PaCO2 {_n(pco2)} is ABOVE {_n(lo)} to {_n(hi)}: there is an added respiratory acidosis."
        else:
            tags.add("comp_ok")
            res = f"Measured PaCO2 {_n(pco2)} is INSIDE {_n(lo)} to {_n(hi)}: the fast breathing is normal compensation. There is no respiratory disorder."
        say["comp"] = rng
        step("winters", f"1.5 × {_n(hco3)} + 8 = {_n(exp)}, give or take 2", res)
    elif alk and pco2 is not None and _on("alk_comp"):
        exp = 40 + 0.7 * (hco3 - 24)
        lo, hi = exp - 5, exp + 5
        comp_done = True
        say["comp"] = f"expected PaCO2 is {_n(lo)} to {_n(hi)} and the measured PaCO2 is {_n(pco2)}"
        if pco2 < lo:
            tags.add("resp_alk"); res = f"Measured PaCO2 {_n(pco2)} is BELOW {_n(lo)} to {_n(hi)}: there is an added respiratory alkalosis."
        elif pco2 > hi:
            tags.add("resp_acid"); res = f"Measured PaCO2 {_n(pco2)} is ABOVE {_n(lo)} to {_n(hi)}: there is an added respiratory acidosis."
        else:
            tags.add("comp_ok"); res = f"Measured PaCO2 {_n(pco2)} is INSIDE {_n(lo)} to {_n(hi)}: normal compensation."
        step("alk_comp", f"40 + 0.7 × ({_n(hco3)} − 24) = {_n(exp)}, give or take 5", res)
    if na is not None and glu is not None and glu >= 200 and _on("corrected_na"):
        cna = na + 1.6 * (glu - 100) / 100
        step("corrected_na", f"{_n(na)} + 1.6 × ({_n(glu)} − 100) ÷ 100 = {_n(round(cna, 1))}",
             f"Corrected sodium {_n(round(cna))} mEq/L: {'true hyponatraemia' if cna < 135 else 'hypernatraemia' if cna > 145 else 'normal. The low measured sodium is an effect of the high glucose, not true hyponatraemia'}.")
        if _on("osmolality"):
            osm = 2 * na + glu / 18
            step("osmolality", f"2 × {_n(na)} + {_n(glu)} ÷ 18 = {_n(round(osm))}", f"Effective osmolality {_n(round(osm))} mOsm/kg ({'hyperosmolar' if osm > 320 else 'not hyperosmolar'}).")
    if ca is not None and alb is not None and alb < 4.0 and _on("corrected_ca"):
        cca = ca + 0.8 * (4.0 - alb)
        step("corrected_ca", f"{_n(ca)} + 0.8 × (4.0 − {_n(alb)}) = {_n(round(cca, 1))}", f"Corrected calcium {_n(round(cca, 1))} mg/dL.")
    if glu is not None and glu > 250 and ph is not None and ph < 7.30 and hco3 is not None and hco3 <= 18 and (v.get("ketones") or "hagma" in tags) and _on("dka"):
        tags.add("dka")
        step("dka", f"Glucose {_n(glu)}, pH {_n(ph)}, HCO3 {_n(hco3)}, {'ketones positive' if v.get('ketones') else 'high anion gap'}.", "The values meet the criteria for diabetic ketoacidosis.")
        if k is not None and _on("dka_k"):
            if k < 3.3:
                tags.add("hold_insulin")
                say["hold_insulin"] = f"K is {_n(k)}, below 3.3, so insulin must wait until potassium has been given"
                res = f"K {_n(k)} is BELOW 3.3: give 0.9% saline and potassium first. HOLD insulin until K is 3.3 or more, because insulin moves potassium into cells and can cause a fatal arrhythmia."
            elif k <= 5.2:
                res = f"K {_n(k)} is between 3.3 and 5.2: start insulin, and add potassium to the fluids."
            else:
                res = f"K {_n(k)} is above 5.2: start insulin, give no potassium yet, and recheck."
            step("dka_k", f"K = {_n(k)} mEq/L", res)
        if _on("dka_bicarb"):
            if ph >= 6.9:
                tags.add("no_bicarb")
                say["no_bicarb"] = f"pH is {_n(ph)}, which is not below 6.9, so sodium bicarbonate is not given"
            step("dka_bicarb", f"pH = {_n(ph)}", "pH is not below 6.9: do NOT give sodium bicarbonate." if ph >= 6.9 else "pH is below 6.9: sodium bicarbonate may be considered.")
    return {"steps": steps, "tags": tags, "say": say, "used": used, "delta_done": delta_done, "comp_done": comp_done}


def _conclusion(w: dict) -> str:
    t = w["tags"]
    names = [n for k, n in (("hagma", "a high anion gap metabolic acidosis"), ("nagma", "a normal anion gap metabolic acidosis"), ("met_alk", "a metabolic alkalosis"),
                            ("resp_alk", "a respiratory alkalosis"), ("resp_acid", "a respiratory acidosis")) if k in t]
    if not names and "met_acid" in t:
        names = ["a metabolic acidosis"]
    if not names:
        return ""
    out = ("Acid-base status: " + (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1])
           + (" (a mixed disorder)" if len(names) == 2 else " (a triple disorder)" if len(names) == 3 else "")
           + (", with appropriate respiratory compensation." if "comp_ok" in t else "."))
    if "hold_insulin" in t:
        out += " Treatment order: 0.9% saline and potassium first; insulin only when K is 3.3 or more" + ("; no sodium bicarbonate." if "no_bicarb" in t else ".")
    return out


# ---------------------------------------------------------------- 3. cross out the options that contradict a computed result
_NEG = r"(?:no|not|without|rules? out|ruling out|absence of|absent|avoid\w*|withh?old\w*)\s+(?:\w+\s+){0,3}?"


def _has(text: str, phrase: str) -> bool:
    """The option asserts the phrase (it is there, and not as "no ..." or "without ...")."""
    return any(not re.search(_NEG + r"$", text[:m.start()]) for m in re.finditer(phrase, text))


def options(opts: list[tuple[str, str]], w: dict) -> list[dict]:
    t, say, out = w["tags"], w["say"], []
    disorders = len(t & {"hagma", "nagma", "met_alk", "resp_alk", "resp_acid"})
    for letter, text in opts:
        o, why = text.lower(), []
        if w["comp_done"]:
            if _has(o, r"respiratory alkalosis") and "resp_alk" not in t:
                why.append(f"says respiratory alkalosis, but {say['comp']}, which is normal compensation" if "comp_ok" in t else f"says respiratory alkalosis, but {say['comp']}")
            if _has(o, r"respiratory acidosis") and "resp_acid" not in t:
                why.append(f"says respiratory acidosis, but {say['comp']}")
            if re.search(r"(appropriate|adequate|normal|expected)\s+(respiratory\s+)?compensation|fully compensated|appropriately compensated", o) and "comp_ok" not in t:
                why.append(f"says the compensation is appropriate, but {say['comp']}")
        if w["delta_done"] or "nagma" in t or "hagma" in t:
            if _has(o, r"metabolic alkalosis") and "met_alk" not in t and w["delta_done"]:
                why.append(f"says metabolic alkalosis, but {say['delta']}, which is not above 26")
            if _has(o, r"normal anion gap|non[- ]anion gap|nagma|hyperchlora?emic") and "nagma" not in t:
                why.append("says normal anion gap metabolic acidosis, but " + (say.get("delta", say.get("hagma", "")) + (", which is not below 22" if w["delta_done"] else "")))
            if _has(o, r"high anion gap|hagma|raised anion gap|wide anion gap") and "hagma" not in t:
                why.append("says high anion gap, but " + say.get("nagma", "the anion gap is not high"))
        if disorders >= 2 and re.search(r"\b(pure|isolated|simple|only)\b", o):
            why.append("says the disorder is pure, but " + (say.get("met_alk") or say.get("nagma") or say.get("comp", "more than one disorder was found")) + ", so a second disorder is present")
        if disorders and re.search(r"\btriple\b", o) and disorders != 3:
            why.append(f"says triple disorder, but the calculation finds {disorders}")
        if "hold_insulin" in t and "insulin" in o and not re.search(r"hold\w*|withh?old\w*|delay\w*|defer\w*|until k|after potassium|before insulin|no insulin", o):
            why.append(f"starts insulin at once, but {say['hold_insulin']}")
        if "no_bicarb" in t and _has(o, r"sodium bicarbonate|nahco3|iv bicarbonate|bicarbonate (?:therapy|infusion|bolus)"):
            why.append(f"gives sodium bicarbonate, but {say['no_bicarb']}")
        out.append({"letter": letter, "text": text, "ok": not why, "why": why})
    return out


# ---------------------------------------------------------------- 4. the worked answer
def solve(question: str) -> dict | None:
    """The worked answer for a question that carries laboratory values, or None when there is nothing here to calculate."""
    stem, opts = split(question)
    v = extract(stem)
    w = work(v)
    if len([s for s in w["steps"] if s["id"] != "primary"]) < 1:
        return None
    verdicts = options(opts, w) if opts else []
    left = [o for o in verdicts if o["ok"]]
    answer = left[0]["letter"] if len(left) == 1 else ""
    drafts = [FORMULAS[f]["name"] for f in dict.fromkeys(w["used"]) if _state(f)["status"] != "approved"]
    concl = _conclusion(w)
    lines = ["Worked out step by step (calculated by the app, not estimated):"]
    lines += [f"{i}. {s['name']}: {s['working']}. {s['result']}" if not s["working"].endswith(".") else f"{i}. {s['name']}: {s['working']} {s['result']}" for i, s in enumerate(w["steps"], 1)]
    if concl:
        lines.append(concl)
    if verdicts:
        if answer:
            lines.append(f"Answer: {answer}. {left[0]['text']}")
        elif left:
            lines.append("The calculation leaves more than one option standing: " + ", ".join(o["letter"] for o in left) + ". It cannot choose between them.")
        else:
            lines.append("Every option contradicts a calculated result. Check that the values in the question were typed correctly.")
        lines += [f"{o['letter']} is wrong: it {'; and it '.join(o['why'])}." for o in verdicts if not o["ok"]]
    lookup = ("management of diabetic ketoacidosis: fluids, potassium replacement, when to start insulin, bicarbonate" if "dka" in w["tags"]
              else "mixed acid-base disorders: anion gap, respiratory compensation" if w["tags"] & {"hagma", "nagma", "met_alk", "met_acid"} else "")
    return {"values": {k: x for k, x in v.items()}, "steps": w["steps"], "conclusion": concl, "options": verdicts, "answer": answer, "text": "\n".join(lines), "lookup": lookup,
            "unreviewed": drafts, "note": ("These formulas were written into the app and have not yet been checked by your faculty: " + ", ".join(drafts) + ".") if drafts else "Every formula used here was checked by your faculty."}


# ---------------------------------------------------------------- admin
def admin_list() -> list[dict]:
    return [{"id": k, **f, **_state(k)} for k, f in FORMULAS.items()]


router = APIRouter()


class SetIn(BaseModel):
    status: str
    reviewer: str = ""


class TryIn(BaseModel):
    question: str


@router.get("/api/admin/clincalc")
def r_list():
    return {"formulas": admin_list()}


class WorkIn(BaseModel):
    text: str


@router.post("/api/mcq/worked")
def r_worked(body: WorkIn):
    """The calculation for a question, at once and without a model. The student sees it while the books are being read."""
    return {"worked": solve(body.text[:4000])}


@router.post("/api/admin/clincalc/try")
def r_try(body: TryIn):
    return {"result": solve(body.question)}


@router.post("/api/admin/clincalc/{fid}")
def r_set(fid: str, body: SetIn):
    if fid not in FORMULAS:
        raise HTTPException(404, "That formula was not found.")
    if body.status not in ("draft", "approved", "off"):
        raise HTTPException(400, "Choose approve, switch off, or back to unchecked.")
    if body.status == "approved" and len(body.reviewer.strip()) < 2:
        raise HTTPException(400, "Give the name of the doctor who checked this formula.")
    store.kv_set(f"clincalc:{fid}", {"status": body.status, "reviewer": body.reviewer.strip()[:60] if body.status == "approved" else ""})
    store.x("DELETE FROM kb_answers")                       # answers worked out with the old setting must not be served again
    return {"ok": True}
