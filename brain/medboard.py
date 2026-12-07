"""Board explanations for exam practice: MCQ solutions, model essays and similar practice questions, written by the medical model.

Which model writes them is `medical_model` in brain.config.json. If that model is not installed in Ollama, the reasoning model is used.
Content that is already verified (the question bank's answer key and expert explanation, or a faculty-reviewed topic) is shown without
any caution; anything the model wrote from its own training carries a friendly caution.
"""
from __future__ import annotations

import random
import re
import time

from . import solver, bank, llm
from .config import CFG

EXAM = {
    "mbbs": "an Indian MBBS university theory and viva exam. Be thorough and well structured, the way a top-scoring student writes.",
    "neetpg": "NEET PG. Think in high-yield one-liners, clinical vignettes, current guideline numbers and what examiners love to ask.",
    "fmge": "the FMGE (the NBE screening test for foreign medical graduates). Cover NMC-curriculum fundamentals, direct recall and clinical application, with Indian context (national programmes, Indian guidelines).",
}
STYLE = {
    "long10": ("a 10-mark university long answer", "Start with a one-line definition. Then the headings that fit, in the conventional order (disease: Aetiology, Pathogenesis, Clinical features, Investigations, "
               "Differential diagnosis, Management, Complications, Prognosis; anatomy: Gross features, Relations, Blood supply, Nerve supply, Applied anatomy). 3 to 5 short points under each. "
               "Where a student would draw, add a line starting with '> Draw: ' saying what to draw.", 950),
    "short5": ("a 5-mark short note", "A one-line definition, then 3 or 4 headings with 2 to 3 short points each. Include one line starting with '> Draw: ' if a diagram earns marks.", 620),
    "pg": ("a NEET PG revision sheet", "Only crisp, exam-style one-liners: definitions, numbers, classifications, drugs of choice, signs and 'most common' facts, grouped under 4 to 6 headings.", 700),
}
CAUTIONS = [
    "Not yet reviewed by our faculty. A solid first look: confirm key facts, doses and numbers with your textbook before the exam.",
    "This topic isn't in the verified library yet. Use it to understand, then cross-check the details with your standard book.",
    "Pending faculty review: great for getting started, but double-check numbers and classifications in your textbook.",
]

_state = {"checked": 0.0, "name": ""}


def caution() -> str:
    return random.choice(CAUTIONS)


def exam_key(value: str) -> str:
    v = re.sub(r"[^a-z]", "", (value or "").lower())
    return v if v in EXAM else "neetpg"


async def refresh() -> str:
    """The model to use now: the medical model when installed, else the reasoning model. Checked at most once a minute."""
    if time.time() - _state["checked"] < 60 and _state["name"]:
        return _state["name"]
    want, name = CFG.get("medical_model") or "", CFG["reason_model"]
    if want:
        try:
            tags = (await llm._client.get("/api/tags")).json().get("models", [])
            have = {m.get("name") for m in tags} | {m.get("model") for m in tags}
            if want in have or (":" not in want and want + ":latest" in have):
                name = want
        except Exception:
            pass
    _state.update(checked=time.time(), name=name)
    return name


def model() -> str:
    """The last model chosen by refresh(), for code that is not async."""
    return _state["name"] or CFG["reason_model"]


async def _lines(prompt: str, name: str, max_tokens: int):
    buf = ""
    async for tok in llm.chat_stream(prompt, model=name, temperature=0.1, max_tokens=max_tokens):
        buf += tok
        while "\n" in buf:
            raw, buf = buf.split("\n", 1)
            if raw.strip() and not raw.strip().startswith("```"):
                yield raw.rstrip()
    if buf.strip() and not buf.strip().startswith("```"):
        yield buf.rstrip()


MCQ = """You are a senior medical teacher writing on a board for a student preparing for {exam}. Explain this MCQ.

QUESTION: {stem}
OPTIONS:
{options}
{key}
Write these board lines, nothing else:
{answer_line}## Why it is correct
- <2 to 4 short points, each at most 16 words>
## Why the others are wrong
- **<letter>**: <one short reason>      (one line for each wrong option, in order)
## Key concept
- <the idea this question tests: 1 or 2 points>
## High-yield
- <2 or 3 exam pearls or a mnemonic>
Put **double stars** around key terms. Use standard textbook facts only; if you are not certain of something, say so in a point."""


async def mcq(q: dict, exam: str):
    """Yields events for the board: start, line..., done. A question the bank has an answer key for is never guessed."""
    exam = exam_key(exam)
    name = await refresh()
    opts = q["options"]
    explanation = q.get("explanation") or ""
    if not q.get("answer"):
        hit = bank.match(q["stem"], opts)
        if hit:
            q = {**q, "answer": hit[1]}
            explanation = hit[0].get("explanation") or ""
    verified = bool(q.get("answer"))
    decided, refs = "", []
    if not verified:                                    # a new question: settle the answer first (model + related solved questions), then explain it
        d = await solver.decide(q["stem"], opts, q.get("id") or 0, name)
        decided, refs = d["answer"], d["refs"]
    yield {"type": "start", "basis": "key" if verified else "ai", "caution": "" if verified else caution(), "model": name}
    yield {"type": "line", "text": "# " + ("Question" if len(q["stem"]) > 60 else q["stem"])}
    if len(q["stem"]) > 60:
        yield {"type": "line", "text": q["stem"]}
    for k, t in opts:
        yield {"type": "line", "text": f"- **{k}.** {t}"}
    key, answer_line = "", "## Answer: **<letter>. <the option text>**\n"
    if verified:
        right = next((t for k, t in opts if k == q["answer"]), "")
        yield {"type": "line", "text": f"## Answer: **{q['answer']}. {right}**"}
        key = f"\nThe verified answer is {q['answer']}. Explain why it is correct and never disagree with it. Do not write an Answer heading: begin at '## Why it is correct'.\n"
        answer_line = ""
        if len(explanation) > 40:
            key += "EXPERT EXPLANATION (trusted: take your facts and reasons from it, in your own words):\n" + re.sub(r"\s+", " ", explanation)[:1400] + "\n"
    if decided:
        right = next((t for k, t in opts if k == decided), "")
        yield {"type": "line", "text": f"## Answer: **{decided}. {right}**"}
        key = f"\nThe answer has been settled as {decided}. Explain why it is correct and never disagree with it. Do not write an Answer heading: begin at '## Why it is correct'.\n" + bank.block(refs, "RELATED SOLVED QUESTIONS (trusted reference facts):")
        answer_line = ""
    prompt = MCQ.format(exam=EXAM[exam], stem=q["stem"], options="\n".join(f"{k}. {t}" for k, t in opts), key=key, answer_line=answer_line)
    async for line in _lines(prompt, name, 650):
        yield {"type": "line", "text": line}
    yield {"type": "done"}


ESSAY = """You are a senior medical teacher writing a model answer on a board, for a student preparing for {exam}. Write {style}.

QUESTION: {question}

{how}
Write only these board lines:
# <short title>
## <a heading>
- <a short point, at most 16 words>
  - <a sub-point, only when needed>
Put **double stars** around the key terms an examiner looks for. End with "## Revise in 2 minutes" and 3 points.
{source}"""


async def essay(question: str, style: str, exam: str, context: str):
    exam, style = exam_key(exam), style if style in STYLE else "long10"
    name = await refresh()
    verified = len(context) > 150
    yield {"type": "start", "basis": "validated" if verified else "ai", "caution": "" if verified else caution(), "model": name}
    label, how, budget = STYLE[style]
    src = ("SOURCE (verified: use ONLY these facts):\n" + context[:4000]) if verified else "No verified source exists: use standard textbook facts only, and leave out anything you are not sure of."
    async for line in _lines(ESSAY.format(exam=EXAM[exam], style=label, question=question, how=how, source=src), name, budget):
        yield {"type": "line", "text": line}
    yield {"type": "done"}


SIM_SCHEMA = {"type": "object", "properties": {"questions": {"type": "array", "items": {"type": "object", "properties": {
    "stem": {"type": "string"}, "options": {"type": "array", "items": {"type": "string"}}, "answer": {"type": "string"}, "why": {"type": "string"},
    "explain": {"type": "array", "items": {"type": "string"}}},
    "required": ["stem", "options", "answer", "why", "explain"]}}}, "required": ["questions"]}


async def similar(about: str, exam: str, n: int = 3) -> list[dict]:
    n = max(1, min(int(n), 8))
    """Practice MCQs on the same idea. Written by the model, so the client labels them as AI-made."""
    exam, name = exam_key(exam), await refresh()
    prompt = (f"Write {n} new single-best-answer MCQs for {EXAM[exam]}\nThey must test the same concept as this, but with different wording and a different clinical angle:\n{about[:700]}\n"
              "Each has a stem (a short clinical vignette where it fits), exactly 4 options (plain text, no letters), the answer as a single letter A to D, a one-sentence reason, and 'explain': exactly 4 short lines, one per option in order A to D, each saying why that option is right or wrong. Use standard textbook facts only; the answer must be unambiguous.")
    raw = await llm.chat_json(prompt, SIM_SCHEMA, model=name, temperature=0.3, max_tokens=400 + 330 * n)
    out = []
    for x in raw.get("questions", [])[:n]:
        opts = [str(o).strip() for o in x.get("options", [])][:4]
        ans = re.sub(r"[^A-Da-d]", "", str(x.get("answer", "")))[:1].upper()
        if len(opts) == 4 and ans and x.get("stem"):
            ex = [str(e).strip() for e in x.get("explain", [])][:4]
            out.append({"stem": str(x["stem"]).strip(), "options": opts, "answer": ans, "why": str(x.get("why", "")).strip(), "explain": ex if len(ex) == 4 else []})
    return out
