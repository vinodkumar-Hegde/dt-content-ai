"""The reasoning engine's checks: an answer letter is given only when every check passes.

    .venv/bin/python3 tests/test_reasoner.py

The model and the book search are replaced by scripted stand-ins here, so each check can be made to fail on purpose.
Nothing calls a real model or touches students' data. How well the real model reasons is measured separately, on real
exam questions with known keys (see ARCHITECTURE.md, 12g).
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from brain import clincalc, kb, llm, reasoner  # noqa: E402

ok = bad = 0


def check(name, cond, got=""):
    global ok, bad
    ok += bool(cond); bad += not cond
    print(("PASS  " if cond else "FAIL  ") + name + (f"   {got}" if got != "" and not cond else ""))


Q = ("A 30-year-old woman presents with weakness of abduction of the arm beyond 15 degrees after a fall on the shoulder. Which nerve is injured?\n"
     "A. Axillary nerve\nB. Radial nerve\nC. Musculocutaneous nerve\nD. Long thoracic nerve")
HITS = [{"id": i + 1, "text": t, "img": "", "doc_id": 1, "doc": "Test book", "kind": "pdf", "loc": f"p.{i + 1}", "subject": "Anatomy", "verified": True} for i, t in enumerate([
    "The deltoid abducts the arm from 15 to 90 degrees and is supplied by the axillary nerve.", "The radial nerve supplies the extensors of the elbow and wrist.",
    "The musculocutaneous nerve supplies the flexors of the elbow.", "The long thoracic nerve supplies the serratus anterior; its injury causes winging of the scapula."])]
script = {}


async def fake_retrieve(question, subjects=None, verified_only=False, k=8, graph_on=True):
    return [] if script.get("no_books") else HITS


def relabel_for(prompt, g):
    """A model that knows what the options say: when they are shown in another order, it gives the same option under its new letter."""
    import re as _re
    text_of = {l: t for l, t in [(m.group(1), m.group(2)) for m in _re.finditer(r"(?m)^([A-Z])\. (.+)$", Q)]}
    now = {t: l for l, t in [(m.group(1), m.group(2)) for m in _re.finditer(r"(?m)^([A-Z])\. (.+)$", prompt.split("OPTIONS:")[1].split("EVIDENCE:")[0])]}
    back = {l: now.get(text_of.get(l, ""), l) for l in text_of}
    out = {**g, "answer": back.get(g.get("answer", ""), g.get("answer", "")), "options": [{**o, "letter": back.get(o["letter"], o["letter"])} for o in g.get("options", [])]}
    return out


async def fake_chat(prompt, schema, **kw):
    if schema is reasoner.SCHEMA:
        script["think_prompt"] = prompt
        if script.get("model_down"):
            raise llm.LLMError("timeout")
        script.setdefault("asks", 0); script["asks"] += 1
        if script["asks"] > 1 and "second" in script:
            return script["second"]
        return relabel_for(prompt, script["think"]) if script["asks"] > 1 else script["think"]
    if schema is reasoner.AGAIN_SCHEMA:
        script["again_asked"] = True
        return {"why": "", "answer": script.get("again", "")}
    if schema is reasoner.JUDGE_SCHEMA:
        claim = prompt.split("CLAIM: ", 1)[1].split("\n", 1)[0]
        ok = not (script.get("judge_deny") and script["judge_deny"].lower() in claim.lower())
        return {"supported": ok, "ref": 1 if ok else 0}
    return {"lookups": ["axillary nerve injury"]}


kb.retrieve, llm.chat_json = fake_retrieve, fake_chat
reasoner._named = lambda option, subjects, verified_only, seen, take=2: [] if script.get("no_books") else []
GOOD = {"steps": [{"text": "Abduction beyond 15 degrees is done by the deltoid.", "refs": [1]}, {"text": "The deltoid is supplied by the axillary nerve.", "refs": [1]}],
        "options": [{"letter": "A", "verdict": "fits", "why": "The axillary nerve supplies the deltoid.", "refs": [1]}, {"letter": "B", "verdict": "ruled_out", "why": "The radial nerve supplies extensors.", "refs": [2]},
                    {"letter": "C", "verdict": "ruled_out", "why": "It supplies elbow flexors.", "refs": [3]}, {"letter": "D", "verdict": "ruled_out", "why": "It supplies serratus anterior.", "refs": [4]}],
        "answer": "A", "missing": []}
run = lambda q=Q: asyncio.run(reasoner.solve(q, None, True, "test"))


def reset(**kw):
    script.clear(); script.update({"think": GOOD, **kw})       # options are turned by one place, so the original A is asked again as D


# ---- when it applies
check("a question with options is reasoned", reasoner.applies(Q))
check("a clinical case without options is reasoned", reasoner.applies("A 45-year-old man presents with crushing chest pain for two hours, sweating and breathlessness. He has a history of diabetes and smokes. What is the most likely diagnosis and the next step?"))
check("a plain question of fact is not", not reasoner.applies("What is the nerve supply of the deltoid?"))

# ---- everything passes
reset(); r = run()
check("all checks pass: the answer is given", r["decided"] and r["answer"] == "A", (r["decided"], r["answer"], r["reason"]))
check("every option has a verdict", [o["verdict"] for o in r["options"]] == ["fits", "ruled_out", "ruled_out", "ruled_out"])
check("the steps carry their page", r["steps"] and all("[" in s["mark"] for s in r["steps"]) and r["cites"][0]["loc"] == "p.1")
check("it was asked again with the options in another order", script.get("asks", 0) >= 2 and any("another order" in c for c in r["checks"]), script.get("asks"))
check("the options are not shown to the book search prompt as answers", "OPTIONS:" in script["think_prompt"] and "EVIDENCE:" in script["think_prompt"])
t = reasoner.text(r, clincalc.split(Q)[1])
check("the student reads the answer, the reason for it, and why each other option is out", "Answer: A. Axillary nerve" in t and "B is ruled out" in t and "D is ruled out" in t)

# ---- each check, made to fail
reset(second={**GOOD, "answer": "B"}); r = run()
check("a different option wins when asked again: no answer is given", not r["decided"] and r["answer"] == "" and "another order" in r["reason"], r["reason"])
t = reasoner.text(r, clincalc.split(Q)[1])
check("the student is told plainly that no answer is given", "No option is given as the answer" in t and "Answer: " not in t)

reset(judge_deny="axillary nerve supplies"); r = run()             # the judge rejects the claim that option A is right
check("the reason for the chosen option fails its check: no answer is given", not r["decided"] and "did not hold up" in r["reason"], r["reason"])

reset(think={**GOOD, "options": [GOOD["options"][0], {**GOOD["options"][1], "verdict": "fits"}] + GOOD["options"][2:]}); r = run()
check("two options left standing: no answer is given", not r["decided"] and "More than one option" in r["reason"], r["reason"])

reset(think={**GOOD, "options": [{**GOOD["options"][0], "refs": []}] + GOOD["options"][1:]}); r = run()
check("a verdict that names no evidence does not count", not r["decided"], r["reason"])

reset(think={**GOOD, "answer": ""}); r = run()
check("the model gives no answer: none is invented", not r["decided"] and r["answer"] == "")

reset(think={**GOOD, "steps": [{"text": "A step that cites evidence which does not exist.", "refs": [99]}] + GOOD["steps"]}); r = run()
check("a step citing evidence that does not exist is dropped", r["decided"] and len(r["steps"]) == 2)

reset(model_down=True); r = run()
check("the model does not answer: reported, not raised", not r["decided"] and "did not answer" in r["reason"])

reset(no_books=True); r = run()
check("nothing in the books: said so, and the model is not asked", not r["decided"] and "nothing on this" in r["reason"] and "think_prompt" not in script)

# ---- calculation overrules the model
DKA = ("A 34-year-old man with Type 1 Diabetes Mellitus has vomited for 2 days.\npH = 7.22\nPaCO2 = 24 mmHg\nHCO3- = 10 mEq/L\nNa+ = 130 mEq/L\nK+ = 4.5 mEq/L\nCl- = 86 mEq/L\nBlood Glucose = 540 mg/dL\nSerum Albumin = 2.0 g/dL\nSerum Ketones = Strongly positive\nWhich is correct?\n"
       "A. Pure high anion gap metabolic acidosis\nB. High anion gap metabolic acidosis with metabolic alkalosis and respiratory alkalosis\nC. High anion gap metabolic acidosis with metabolic alkalosis, appropriately compensated\nD. High anion gap metabolic acidosis with metabolic alkalosis; give sodium bicarbonate")
calc = clincalc.solve(DKA)
check("the calculation alone decides this one", calc["answer"] == "C", calc["answer"])
reset(); r = run(DKA)
check("so the model is not asked at all", r["decided"] and r["answer"] == "C" and "think_prompt" not in script)

TWO = DKA.replace("D. High anion gap metabolic acidosis with metabolic alkalosis; give sodium bicarbonate", "D. Mixed high anion gap metabolic acidosis and metabolic alkalosis with normal respiratory compensation; start fluids")
calc2 = clincalc.solve(TWO)
check("two options survive the calculation, so the model must reason", calc2["answer"] == "" and sorted(o["letter"] for o in calc2["options"] if o["ok"]) == ["C", "D"])
pick_b = {"steps": [{"text": "The patient breathes fast, so there is a respiratory alkalosis.", "refs": [1]}], "answer": "B", "missing": [],
          "options": [{"letter": l, "verdict": "fits" if l == "B" else "ruled_out", "why": "x", "refs": [1]} for l in "ABCD"]}
reset(think=pick_b); r = run(TWO)
check("the model chooses an option the calculation crossed out: refused", not r["decided"] and "calculation rules out" in r["reason"], r["reason"])
check("the calculated results were given to the model as certain", "[CALCULATED]" in script["think_prompt"] and "INSIDE 21 to 25" in script["think_prompt"])
check("the crossed-out options are shown as ruled out by calculation", [o["by"] for o in r["options"] if o["letter"] in "AB"] == ["calculation", "calculation"])

print(f"\n{ok} of {ok + bad} checks passed")
sys.exit(1 if bad else 0)
