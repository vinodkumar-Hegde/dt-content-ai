"""Exam practice: MCQ solving on the board (NEET PG, FMGE), a question bank, and model essays (MBBS).

The bank only holds what you import, or practice questions the model writes (marked as generated).
Nothing here pretends to be an official previous-year paper.
"""
from __future__ import annotations

import json
import re
import time
from typing import AsyncIterator

from . import solver, bank, llm
from .config import CFG
from .memory import store
from .mind import LANGUAGE, _to_hindi, attention, sessions

SUBJECTS = ["Anatomy", "Physiology", "Biochemistry", "Pathology", "Pharmacology", "Microbiology", "Forensic Medicine",
            "Community Medicine", "Medicine", "Surgery", "Obstetrics & Gynaecology", "Paediatrics", "Ophthalmology", "ENT",
            "Orthopaedics", "Dermatology", "Psychiatry", "Anaesthesia", "Radiology"]
EXAMS = ["NEET PG", "FMGE", "INI-CET", "MBBS"]

_ANSWER = re.compile(r"\n?\s*(?:ans(?:wer)?|correct(?: answer| option)?|key)\s*[:.\-–]?\s*\(?([A-Ea-e1-5])\)?\b.*$", re.I | re.S)
_NUMBER = re.compile(r"^\s*(?:Q(?:uestion)?\.?\s*)?\d{1,4}\s*[\).:\-]\s+", re.I)


def parse_mcq(text: str) -> dict | None:
    """Split 'stem A) .. B) .. C) .. D) ..' into parts. Returns None if it is not an MCQ."""
    text = text.replace("\r", "").strip()
    answer = ""
    m = _ANSWER.search(text)
    if m and m.start() > len(text) * 0.4:
        answer = m.group(1).upper()
        text = text[: m.start()].strip()
    text = _NUMBER.sub("", text)
    for letters in ("ABCDE", "abcde", "12345"):
        cuts, pos = [], 0
        for ch in letters:
            hit = re.compile(rf"(?:^|\s)\(?{re.escape(ch)}[\).:]\s+(?=\S)").search(text, pos)
            if not hit:
                break
            cuts.append((hit.start(), hit.end()))
            pos = hit.end()
        if len(cuts) >= 3:
            stem = text[: cuts[0][0]].strip()
            opts = [text[e : (cuts[i + 1][0] if i + 1 < len(cuts) else len(text))].strip().rstrip(";,") for i, (_, e) in enumerate(cuts)]
            if len(stem) < 8 or any(not o for o in opts):
                continue
            if answer.isdigit():
                answer = "ABCDE"[int(answer) - 1]
            return {"stem": re.sub(r"\s+", " ", stem), "options": [[("ABCDE")[i], re.sub(r"\s+", " ", o)[:200]] for i, o in enumerate(opts)],
                    "answer": answer}
    return None


def split_questions(text: str) -> list[str]:
    """Split a pasted paper into individual questions on their leading numbers."""
    lines, blocks, cur = text.replace("\r", "").split("\n"), [], []
    for ln in lines:
        if re.match(r"^\s*(?:Q(?:uestion)?\.?\s*)?\d{1,4}\s*[\).:]\s+\S", ln, re.I) and cur and len(" ".join(cur)) > 25:
            blocks.append("\n".join(cur))
            cur = []
        if ln.strip() or cur:
            cur.append(ln)
    if cur:
        blocks.append("\n".join(cur))
    return [b.strip() for b in blocks if len(b.strip()) > 12]


def import_questions(text: str, exam: str, subject: str, year: str, kind: str) -> dict:
    added, skipped = 0, 0
    for block in split_questions(text):
        if kind == "essay":
            for line in [l for l in block.split("\n") if len(l.strip()) > 12]:
                store.x("INSERT INTO questions(kind,exam,subject,year,stem,created) VALUES('essay',?,?,?,?,?)",
                        (exam, subject, year, _NUMBER.sub("", line).strip()[:600], time.time()))
                added += 1
            continue
        q = parse_mcq(block)
        if not q:
            skipped += 1
            continue
        store.x("INSERT INTO questions(kind,exam,subject,year,stem,options,answer,created) VALUES('mcq',?,?,?,?,?,?,?)",
                (exam, subject, year, q["stem"][:1500], json.dumps(q["options"]), q["answer"], time.time()))
        added += 1
    return {"added": added, "skipped": skipped}


def row(r) -> dict:
    d = dict(r)
    d.pop("quality", None)
    d["options"] = json.loads(d["options"] or "[]")
    return d


def list_questions(exam: str = "", subject: str = "", kind: str = "", q: str = "", limit: int = 60) -> list[dict]:
    if q.strip() and kind != "essay":
        return bank.search(q, limit, subject=subject)
    sql, args = "SELECT * FROM questions WHERE quality=''", []
    for col, val in (("exam", exam), ("subject", subject), ("kind", kind)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    # your own imports first, then real exam questions, then test-series questions
    sql += " ORDER BY (source NOT LIKE '%MedMCQA%') DESC, (source LIKE 'NEET PG exam%') DESC, id DESC LIMIT ?"
    return [row(r) for r in store.q(sql, (*args, limit))]


GEN_SCHEMA = {"type": "object", "properties": {
    "stem": {"type": "string"}, "A": {"type": "string"}, "B": {"type": "string"}, "C": {"type": "string"}, "D": {"type": "string"},
    "answer": {"type": "string", "enum": ["A", "B", "C", "D"]}}, "required": ["stem", "A", "B", "C", "D", "answer"]}


async def generate(exam: str, subject: str, topic: str, kind: str) -> dict:
    """Write one practice question in the style of the exam. Stored as 'generated', never presented as a real PYQ."""
    with attention():
        if kind == "essay":
            stem = await llm.chat(
                f"Write one long-answer question as it would appear in an Indian MBBS university theory paper in {subject}"
                + (f", on {topic}" if topic else "") + ". Typical form: 'Describe the aetiology, clinical features and management of ...' "
                "or 'Discuss ...'. Output only the question, one sentence.", temperature=0.8, max_tokens=80)
            stem = stem.strip().strip('"').split("\n")[0]
            cur = store.x("INSERT INTO questions(kind,exam,subject,stem,source,created) VALUES('essay',?,?,?,'generated',?)",
                          (exam, subject, stem[:600], time.time()))
        else:
            # MCQs are never written by the model (its options and keys are unreliable): they come from the real bank.
            q = bank.random_question(subject, topic)
            if not q:
                raise ValueError("The question bank has no question for that subject and topic yet.")
            return q
        return row(store.q("SELECT * FROM questions WHERE id=?", (cur.lastrowid,))[0])


SOLVE_PROMPT = """You are a medical educator solving an exam MCQ{exam} at the whiteboard for a student. Work like a topper: find the deciding clues, weigh every option, then commit.

QUESTION: {stem}
{options}
{key}
Write the solution script, one instruction per line, exactly in this format and nothing else:

CLUE: <a key phrase copied from the question, at most 6 words> | <what you say aloud: 2 full sentences on what this clue means and where it points>
(2 or 3 CLUE lines: only the findings that decide the answer)
OPTION: <letter> | <RIGHT or WRONG> | <the reason in at most 8 words> | <what you say aloud: 2 full sentences. For a wrong option, teach when that option WOULD be the answer (what it is actually associated with), so the student learns from every option>
(one OPTION line for every option, in order)
ANSWER: <letter> | <what you say aloud: name the answer and give the reasoning that settles it, 2 full sentences>
POINT: <the high-yield fact to remember from this question, one specific sentence>

Rules: exactly one option is RIGHT. Reason from standard textbooks (Harrison, Robbins, Bailey, Park, KD Tripathi and so on). If two options are genuinely close, say which detail separates them. If you are not sure of the answer, say so plainly in the ANSWER line instead of sounding certain. Do not use the character | inside a field.{language}"""

_SLINE = re.compile(r"^\W*(CLUE|OPTION|ANSWER|POINT)\s*\d*\s*[:\-]\s*(.*)$", re.I)


async def solve(q: dict, lang: str = "en", session: str = "default") -> AsyncIterator[dict]:
    """Solve an MCQ step by step. Option verdicts are held back until the final answer is known, so the board never contradicts itself."""
    with attention():
        opts = q["options"]
        letters = [o[0] for o in opts]
        title = " · ".join(x for x in (q.get("exam"), q.get("subject"), q.get("year")) if x) or "MCQ"
        yield {"type": "header", "kind": "mcq", "title": title, "question": q["stem"], "options": opts,
               "count": 0, "columns": [], "axes": [], "figure": ""}
        store.emit("prefrontal", "reason", f"solving: {q['stem'][:80]}")
        # Ground the solution: the same question in the bank (key + expert explanation), else related solved questions.
        basis, explanation = ("key" if q.get("answer") else "none"), (q.get("explanation") or "")
        if not q.get("answer"):
            hit = bank.match(q["stem"], opts)
            if hit:
                q = {**q, "answer": hit[1], "id": hit[0]["id"]}
                explanation, basis = hit[0].get("explanation") or "", "bank"
        decided = ""
        if q.get("answer"):
            refs = bank.references(q["stem"] + " " + " ".join(t for _, t in opts), n=3, exclude=q.get("id") or 0)
        else:                                           # a new question: settle the answer first (model + related solved questions), then explain it
            d = await solver.decide(q["stem"], opts, q.get("id") or 0)
            refs, decided = d["refs"], d["answer"]
            basis = "references" if refs else "model"
        key = f"\nThe answer key gives {q['answer']}. Explain why that is correct; do not disagree with the key.\n" if q.get("answer") else ""
        if decided:
            key = f"\nThe answer has been settled as {decided}. Explain why it is correct; do not disagree with it.\n"
        if len(explanation) > 40:
            key += ("\nEXPERT EXPLANATION FROM THE QUESTION BANK (trusted: take your facts and reasons from it, in your own words):\n"
                    + re.sub(r"\s+", " ", explanation)[:1400] + "\n")
        key += bank.block(refs, "RELATED SOLVED QUESTIONS (trusted reference facts: prefer them over your own recall and never contradict them):")
        if basis == "none" and not decided:
            key += ("\nYou have no answer key and no reference for this one. Be careful, and if you are not certain say so in the ANSWER line.\n")
        language = "\n\nThe question may be in any language; write the script in English." if lang == "hi" else LANGUAGE.get(lang, "")
        prompt = SOLVE_PROMPT.format(exam=f" ({q['exam']})" if q.get("exam") else "", stem=q["stem"],
                                     options="\n".join(f"{k}. {t}" for k, t in opts), key=key, language=language)
        held: list[dict] = []
        answer, point, said, buf, clues = "", "", [], "", 0

        async def say(text: str) -> str:
            return (await _to_hindi([text]))[0] if lang == "hi" else text

        async def handle(line: str) -> list[dict]:
            nonlocal answer, point, clues
            m = _SLINE.match(line.strip().replace("**", ""))
            if not m:
                return []
            kind, f = m.group(1).upper(), [x.strip() for x in m.group(2).split("|")]
            if kind == "CLUE" and len(f) >= 2 and clues < 3:
                clues += 1
                said.append(f[-1])
                return [{"type": "step", "fields": ["clue", f[0][:60]], "say": await say(f[-1])}]
            if kind == "OPTION" and len(f) >= 4 and f[0][:1].upper() in letters:
                held.append({"letter": f[0][:1].upper(), "claim": "RIGHT" in f[1].upper() and "WRONG" not in f[1].upper(),
                             "reason": f[2][:70], "say": f[-1]})
            elif kind == "ANSWER" and f and not answer:
                letter = re.sub(r"[^A-Ea-e]", "", f[0])[:1].upper()
                answer = q.get("answer") or decided or (letter if letter in letters else "")
                out = []
                if not answer:
                    rights = [h["letter"] for h in held if h["claim"]]
                    answer = rights[0] if len(rights) == 1 else ""
                for h in held:      # the verdict on the board follows the final answer, whatever the line said
                    said.append(h["say"])
                    out.append({"type": "step", "fields": ["option", h["letter"], "RIGHT" if h["letter"] == answer else "WRONG", h["reason"]],
                                "say": await say(h["say"])})
                held.clear()
                if answer:
                    said.append(f[-1])
                    out.append({"type": "step", "fields": ["answer", answer], "say": await say(f[-1])})
                return out
            elif kind == "POINT" and f[0]:
                point = f[0]
            return []

        async for tok in llm.chat_stream(prompt, model=CFG["reason_model"], temperature=0.1, max_tokens=1100):
            buf += tok
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                for ev in await handle(line):
                    yield ev
        for ev in await handle(buf):
            yield ev
        if not answer:
            raise llm.LLMError("I could not settle on an answer for this question.")
        if point:
            yield {"type": "step", "fields": ["point", point[:160]], "say": await say("Remember this. " + point)}
        history = sessions.setdefault(session, [])
        history.extend([{"role": "user", "content": f"(MCQ) {q['stem'][:300]}"},
                        {"role": "assistant", "content": f"(Solved on the board. Answer {answer}.) " + " ".join(said)[:700]}])
        del history[:-12]
        store.emit("prefrontal", "decide", f"answer {answer}: {dict(opts).get(answer, '')[:80]}")
        yield {"type": "done", "takeaway": "", "cited": [], "title": title, "answer": answer, "keyed": bool(q.get("answer")),
               "basis": basis, "refs": len(refs)}


ESSAY_PROMPT = """Write a model answer to this Indian MBBS university theory question, the way a top-scoring student writes it in the exam.

QUESTION: {question}

Format: Markdown. Start with a one-line definition or introduction. Then use the headings that apply to this question, in the conventional order (for a disease: Aetiology / Risk factors, Pathogenesis, Clinical features, Investigations, Differential diagnosis, Management, Complications, Prognosis; for anatomy: Introduction, Gross features, Relations, Blood supply, Nerve supply, Applied anatomy; adapt for other subjects). Under each heading write short bullet points, not paragraphs. Where a student would draw a diagram or flowchart to gain marks, add a line like "[Diagram: ...]" saying what to draw. End with a one-line conclusion. About 350 to 500 words. Use standard textbook facts only; leave out anything you are not sure of. No preamble and no closing remarks outside the answer."""


async def essay(question: str) -> AsyncIterator[dict]:
    with attention():
        store.emit("prefrontal", "plan", f"writing a model answer: {question[:80]}")
        text = ""
        async for tok in llm.chat_stream(ESSAY_PROMPT.format(question=question), model=CFG["reason_model"],
                                         temperature=0.2, max_tokens=1400):
            text += tok
            yield {"type": "token", "text": tok}
        yield {"type": "done", "text": text}
