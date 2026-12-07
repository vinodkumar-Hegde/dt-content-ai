"""Previous-year university papers (PYQs): read the PDF text and split each paper into its questions.

A paper has three parts, as printed by the university: multiple choice (with options a-d), long answer (with marks in brackets)
and short answer (with marks). The answer keys are NOT printed in these papers, so a question read from a paper has no
answer until a faculty member gives one or the answer is taken from the verified books and checked.
"""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "pyqs"
_HEAD = re.compile(r"PAPER CODE:\s*(\S+)")
_EXAM = re.compile(r"(MBBS[^\n]*?EXAMINATIONS?:\s*[A-Z]+\s*,?\s*\d{4})")
_SUBJ = re.compile(r"\n\s*([A-Z][A-Z &]{3,}?)\s*\n\s*PAPER\s*[–-]?\s*(I{1,3}|1|2)", re.I)
_MCQ = re.compile(r"^\s*(\d{1,2})\.\s+(.+?)(?=^\s*\d{1,2}\.\s|\Z)", re.M | re.S)
_OPT = re.compile(r"\b([a-d])\)\s+(.+?)(?=\s+[a-d]\)\s|\Z)", re.S)
_DESC = re.compile(r"^\s*(\d{1,2})\.\s*(.+?)\s*\(?([\d+ ]+=?\s*\d+|\d+\s*marks?)\)?\s*$", re.M | re.S)


def text_of(path: Path) -> str:
    return subprocess.run(["pdftotext", "-layout", str(path), "-"], capture_output=True, text=True, timeout=120).stdout


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def split(text: str) -> dict:
    """The paper's parts: multiple choice questions with their options, and the descriptive questions with their marks."""
    t = text.replace("–", "-").replace("—", "-")
    mc_start = re.search(r"Multiple Choice Questions", t, re.I)
    de_start = re.search(r"(Essay|Long Answer|Short Answer)[^\n]*Questions", t, re.I)
    mcq_block = t[mc_start.end(): de_start.start() if de_start else len(t)] if mc_start else ""
    mcqs = []
    for m in _MCQ.finditer(mcq_block):
        body = m.group(2)
        opts = {k: _clean(v) for k, v in _OPT.findall(body)}
        stem = _clean(body.split("a)")[0]) if "a)" in body else _clean(body)
        if len(opts) == 4 and stem:
            mcqs.append({"no": int(m.group(1)), "stem": stem, "options": [[k.upper(), opts[k]] for k in "abcd"]})
    desc_block = t[de_start.start():] if de_start else ""
    descriptive = []
    cur = None
    for line in desc_block.splitlines():
        m = re.match(r"^\s*(\d{1,2})\.\s*(.*)$", line)
        if m and int(m.group(1)) > 10:
            if cur:
                descriptive.append(cur)
            cur = {"no": int(m.group(1)), "text": m.group(2).strip()}
        elif cur and line.strip():
            if re.match(r"^\s*(Essay|Long|Short)\b", line):
                continue
            cur["text"] += " " + line.strip()
    if cur:
        descriptive.append(cur)
    for d in descriptive:
        marks = re.search(r"\(\s*((?:\d+\s*\+\s*)*\d+)\s*\)\s*$", d["text"]) or re.search(r"(\d+)\s*marks?", d["text"], re.I)
        d["marks"] = marks.group(1) if marks else ""
        d["text"] = _clean(re.sub(r"\(\s*(?:\d+\s*\+\s*)*\d+\s*\)\s*$", "", d["text"]))
        d["kind"] = "long" if (d["marks"] and int(re.findall(r"\d+", d["marks"])[0] or 0) >= 10) else "short"
    return {"mcq": mcqs, "descriptive": descriptive}


def paper(path: Path) -> dict:
    t = text_of(path)
    head = _HEAD.search(t)
    exam = _EXAM.search(t)
    subj = _SUBJ.search(t)
    parts = split(t)
    return {"file": path.name, "code": head.group(1) if head else "", "exam": _clean(exam.group(1)) if exam else "",
            "subject": _clean(subj.group(1)).title() if subj else "", "mcq": parts["mcq"], "descriptive": parts["descriptive"]}


def all_papers() -> list[dict]:
    return [paper(p) for p in sorted(DIR.glob("*.pdf"))]
