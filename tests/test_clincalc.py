"""Clinical calculations: the numbers, the range checks and the choice between options are done by code and must be exact.

    .venv/bin/python3 tests/test_clincalc.py

Each case is a question as a student would paste it. Nothing here calls a model or touches students' data.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from brain import clincalc  # noqa: E402

ok = bad = 0


def check(name, cond, got=""):
    global ok, bad
    ok += bool(cond); bad += not cond
    print(("PASS  " if cond else "FAIL  ") + name + (f"   {got}" if got != "" and not cond else ""))


def step(r, fid):
    return next((s for s in r["steps"] if s["id"] == fid), None)


OPTS = """
A. Pure high anion gap metabolic acidosis (HAGMA); start 0.9% NaCl + IV regular insulin bolus immediately, followed by potassium supplementation
B. Triple acid-base disorder (HAGMA + metabolic alkalosis + respiratory alkalosis); start 0.9% NaCl + IV potassium chloride first, holding insulin until K+ > 3.3 mEq/L
C. Mixed HAGMA and metabolic alkalosis with appropriate respiratory compensation; start 0.9% NaCl + IV potassium chloride first, holding insulin until K+ > 3.3 mEq/L
D. Mixed HAGMA and normal anion gap metabolic acidosis (NAGMA); start 0.9% NaCl + IV sodium bicarbonate + IV regular insulin infusion
"""
DKA = ("A 34-year-old man with Type 1 Diabetes Mellitus has vomited for 2 days. Kussmaul respiration, BP 88/54 mmHg.\n"
       "pH = 7.22\nPaCO2 = 24 mmHg\nHCO3- = 10 mEq/L\nNa+ = 130 mEq/L\nK+ = 3.1 mEq/L\nCl- = 86 mEq/L\nBlood Glucose = 540 mg/dL\nSerum Albumin = 2.0 g/dL (Normal: 4.0 g/dL)\nSerum Ketones = Strongly positive\n"
       "Which of the following best characterizes his acid-base status AND the mandatory immediate therapeutic sequence?")

# ---- 1. the question a student's test caught the app on: the app had answered B
r = clincalc.solve(DKA + OPTS)
check("values are read from the stem", r["values"] == {"ph": 7.22, "pco2": 24.0, "hco3": 10.0, "na": 130.0, "k": 3.1, "cl": 86.0, "glucose": 540.0, "albumin": 2.0, "ketones": True}, r["values"])
check("anion gap 34", "= 34" in step(r, "anion_gap")["working"])
check("albumin-corrected anion gap 39", "= 39" in step(r, "albumin_gap")["working"])
check("starting bicarbonate 37 shows the metabolic alkalosis", "= 37" in step(r, "delta")["working"] and "metabolic alkalosis" in step(r, "delta")["result"])
check("Winter's formula: 24 is inside 21 to 25, so no respiratory disorder", "INSIDE 21 to 25" in step(r, "winters")["result"])
check("corrected sodium 137", "137" in step(r, "corrected_na")["result"])
check("potassium 3.1: insulin is held", "HOLD insulin" in step(r, "dka_k")["result"])
check("pH 7.22: no bicarbonate", "do NOT give" in step(r, "dka_bicarb")["result"])
check("the answer is C", r["answer"] == "C", r["answer"])
why = {o["letter"]: " ".join(o["why"]) for o in r["options"]}
check("B is crossed out with the numbers, not with words", "21 to 25" in why["B"] and "24" in why["B"], why["B"])
check("A is crossed out for starting insulin and for 'pure'", "insulin" in why["A"] and "pure" in why["A"])
check("D is crossed out for bicarbonate", "bicarbonate" in why["D"])

# ---- 2. the same question pasted with LaTeX and markdown
tex = (r"> * $\text{pH} = 7.22$" "\n" r"> * $\text{PaCO}_2 = 24\text{ mmHg}$" "\n" r"> * $\text{HCO}_3^- = 10\text{ mEq/L}$" "\n" r"> * $\text{Na}^+ = 130\text{ mEq/L}$" "\n"
       r"> * $\text{K}^+ = 3.1\text{ mEq/L}$" "\n" r"> * $\text{Cl}^- = 86\text{ mEq/L}$" "\n" r"> * $\text{Blood Glucose} = 540\text{ mg/dL}$" "\n" r"> * $\text{Serum Albumin} = 2.0\text{ g/dL}$" "\n"
       r"> * $\text{Serum Ketones} = \text{Strongly positive}$" "\n> Which option?\n" + "\n".join("> * **" + l[0] + ".** " + l[3:] for l in OPTS.strip().splitlines()))
r2 = clincalc.solve(tex)
check("pasted with LaTeX and bold: same values, same answer", r2 and r2["values"] == r["values"] and r2["answer"] == "C", r2 and (r2["values"], r2["answer"]))

# ---- 3. change one number and the answer must change: PaCO2 16 is a real respiratory alkalosis, so B is right
r3 = clincalc.solve(DKA.replace("PaCO2 = 24", "PaCO2 = 16") + OPTS)
check("PaCO2 16 is below 21 to 25: an added respiratory alkalosis", "BELOW 21 to 25" in step(r3, "winters")["result"])
check("then the answer is B (a triple disorder)", r3["answer"] == "B", r3["answer"])

# ---- 4. potassium 4.5: insulin is not held, so the calculator must not cross an option out for starting insulin
r4 = clincalc.solve(DKA.replace("K+ = 3.1", "K+ = 4.5") + OPTS)
check("K 4.5: start insulin and add potassium", "start insulin" in step(r4, "dka_k")["result"])
check("no option is crossed out for starting insulin", not any("starts insulin" in w for o in r4["options"] for w in o["why"]))

# ---- 5. a pure disorder is called pure: no vomiting pattern in the numbers
pure = "pH 7.20, PaCO2 21 mmHg, HCO3 8 mEq/L, Na 140, Cl 108, K 4.8, glucose 110.\nA. Normal anion gap metabolic acidosis with appropriate compensation\nB. High anion gap metabolic acidosis\nC. Respiratory alkalosis\nD. Metabolic alkalosis"
r5 = clincalc.solve(pure)
check("anion gap 24 with HCO3 8: starting bicarbonate 20, an added normal anion gap acidosis", r5 and "= 20" in step(r5, "delta")["working"], r5 and step(r5, "delta"))
nag = "A child with diarrhoea. pH 7.28, PaCO2 28 mmHg, HCO3 13 mEq/L, Na 138, Cl 113.\nA. High anion gap metabolic acidosis\nB. Normal anion gap metabolic acidosis with appropriate respiratory compensation\nC. Metabolic acidosis with respiratory alkalosis\nD. Respiratory acidosis"
r6 = clincalc.solve(nag)
check("diarrhoea: anion gap 12 is not high", r6 and "not high" in step(r6, "anion_gap")["result"])
check("PaCO2 28 is inside 25.5 to 29.5", r6 and "INSIDE 25.5 to 29.5" in step(r6, "winters")["result"], r6 and step(r6, "winters"))
check("the answer is B", r6 and r6["answer"] == "B", r6 and r6["answer"])

# ---- 6. it stays out of questions it has nothing to calculate in
check("a question without laboratory values is left alone", clincalc.solve("What is the nerve supply of the serratus anterior?") is None)
check("a single value is not enough to calculate anything", clincalc.solve("A man has a potassium of 6.8 mEq/L and peaked T waves. What is the first drug?") is None)
check("values in the options are never read as the patient's", clincalc.solve("Which is true of diabetic ketoacidosis?\nA. pH = 7.10 and HCO3 = 8 and Na = 130 and Cl = 90\nB. It is rare\nC. It is mild\nD. None") is None)

# ---- 7. a formula that is switched off is not used (the setting is put back afterwards)
from brain.memory import store  # noqa: E402
before = store.kv_get("clincalc:albumin_gap")
store.kv_set("clincalc:albumin_gap", {"status": "off", "reviewer": ""})
try:
    r7 = clincalc.solve(DKA + OPTS)
    check("albumin correction switched off: the gap stays 34 and the answer is still reached", step(r7, "albumin_gap") is None and "= 32" in step(r7, "delta")["working"] and r7["answer"] == "C")
finally:
    if before is None:
        store.x("DELETE FROM kv WHERE key='clincalc:albumin_gap'")
    else:
        store.kv_set("clincalc:albumin_gap", before)
check("the setting was put back", store.kv_get("clincalc:albumin_gap") == before)
check("an unchecked formula is declared in the answer", "have not yet been checked by your faculty" in r["note"] or "was checked by your faculty" in r["note"])

print(f"\n{ok} of {ok + bad} checks passed")
sys.exit(1 if bad else 0)
