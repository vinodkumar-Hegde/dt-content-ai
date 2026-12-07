"""Flowcharts and mind maps written as plain outlines, generated from the subject's sources or the module's own text.

The outline is the editable form a doctor works with; web/diagram.js draws it. Syntax:
  flowchart:  one box per line; `A -> B -> C` makes a chain; indent a line to branch from the box above;
              `? text` is a decision; `[Yes] text` labels the arrow into that box.
  mind map:   one idea per line; indent for sub-ideas.
"""
from __future__ import annotations

import re

from . import llm, sources
from .config import CFG


def _med() -> str:
    from . import medboard          # the medical model when it is installed
    return medboard.model()

SCHEMA = {"type": "object", "properties": {"title": {"type": "string"}, "outline": {"type": "string"}}, "required": ["title", "outline"]}

FLOW = """Create a clinical FLOWCHART (algorithm) about "{name}" for medical students, using ONLY the facts in the SOURCE.

Write it as an outline in exactly this syntax, nothing else:
- one box per line, short (2 to 8 words);
- "A -> B -> C" on one line makes a chain of boxes, each following the one before;
- a line indented by two spaces below a box is a branch from the end of that box's chain;
- start a decision with "? " (for example "? ST elevation on ECG") and give each of its branches a label in square brackets, such as "[Yes] Primary PCI".
Keep it to 8-16 boxes. Example:
Chest pain -> 12-lead ECG
? ST elevation
  [Yes] Primary PCI -> Antiplatelets -> Statin
  [No] Troponin
    ? Raised
      [Yes] NSTEMI pathway
      [No] Look for other causes

Return a short title and the outline.

SOURCE:
{source}"""

MIND = """Create a MIND MAP about "{name}" for medical students, using ONLY the facts in the SOURCE.

Write it as an indented outline in exactly this syntax, nothing else:
- the first line is the central idea (the topic name);
- every other line is one short idea (1 to 6 words);
- indent a line by two spaces to make it a sub-idea of the line above it, up to 3 levels deep.
Use 4 to 7 main branches and 2 to 5 sub-ideas under most of them. Example:
Shoulder joint
  Type
    Ball and socket
    Synovial
  Movements
    Flexion
    Abduction
  Rotator cuff
    Supraspinatus
    Infraspinatus

Return a short title and the outline.

SOURCE:
{source}"""


async def make(kind: str, subject: str, name: str, topic: str, context: str) -> dict:
    """Outline for a diagram. Source passages come first; the module's own text is the fallback."""
    hits = [h for h in await sources.search(subject, f"{name} {topic}", 6) if h["score"] >= sources.MIN_SIM]
    text = "\n\n".join(f"[{h['source']}] {h['text']}" for h in hits)
    used = sorted({h["source"] for h in hits})
    if len(text) < 300:
        text, used = context[:6000], ["this module's text"]
    if len(text) < 200:
        raise ValueError("There is nothing to draw from yet. Upload sources for this subject, or write the module's text first.")
    out = await llm.chat_json((MIND if kind == "mind" else FLOW).format(name=name, source=text[:7000]), SCHEMA, model=CFG["reason_model"], temperature=0.1, max_tokens=800)
    lines = []
    for l in str(out.get("outline", "")).splitlines():
        if not l.strip():
            continue
        body = re.sub(r"^(?:[-*\u2022]|\d+[.)])\s+", "", l.strip())          # the model likes to add bullets and numbers
        lines.append(" " * (len(l) - len(l.lstrip())) + body)
    outline = "\n".join(lines)
    if outline.count("\n") < 3:
        raise ValueError("The model could not make a usable diagram. Try again, or write the outline by hand.")
    return {"title": str(out.get("title") or name).strip()[:100], "text": outline, "from": used}


ONLY_LINES = "Return ONLY the outline lines: no title, no commentary, no numbering, no code fences."
STREAM_FLOW = FLOW.replace("Return a short title and the outline.", ONLY_LINES)
STREAM_MIND = MIND.replace("Return a short title and the outline.", ONLY_LINES)
TABLE = """Make a comparison TABLE about "{name}" for medical students, using ONLY the facts in the SOURCE.

Write it in exactly this syntax, nothing else:
- the first line holds the column headings, separated by " | " (first column is the feature being compared);
- every following line is one row, cells separated by " | ", cells of at most 8 words;
- 2 to 4 columns and 4 to 9 rows; leave a cell as "-" if the SOURCE does not say.
Example:
Feature | Type 1 diabetes | Type 2 diabetes
Cause | Autoimmune loss of beta cells | Insulin resistance
Onset | Usually young | Usually adult

Return ONLY the table lines: no commentary, no code fences.

SOURCE:
{source}"""


def _line(raw: str) -> str:
    body = raw.rstrip()
    if not body.strip() or body.strip().startswith("```"):
        return ""
    lead = len(body) - len(body.lstrip())
    return " " * lead + re.sub(r"^(?:[-*\u2022]|\d+[.)])\s+", "", body.strip())


async def stream(kind: str, name: str, context: str):
    """Yields the lines of a flowchart, mind map or table one by one, as the model writes them."""
    prompt = {"flow": STREAM_FLOW, "mind": STREAM_MIND, "table": TABLE}[kind].format(name=name, source=context[:7000] or GENERAL)
    buf = ""
    async for tok in llm.chat_stream(prompt, model=_med(), temperature=0.1, max_tokens=700):
        buf += tok
        while "\n" in buf:
            raw, buf = buf.split("\n", 1)
            if _line(raw):
                yield _line(raw)
    if _line(buf):
        yield _line(buf)


GENERAL = ("(No reviewed source exists for this topic yet. Use only well-established standard textbook medical facts, at the level of Gray's Anatomy, Guyton, "
           "Robbins and Harrison. Leave out drug doses, numbers and statistics unless you are certain of them.)")

SHEET = """You are a medical teacher writing on a board for students, like a neat handwritten answer sheet. The board is about "{topic}": write only about it. Use ONLY the facts in the SOURCE.

Write these lines, nothing else:
# <the topic as a short title>
## <a heading>      (3 to 5 headings, in the order a student should learn them)
- <a short point, at most 14 words>      (2 to 5 points under each heading)
  - <a sub-point>      (indent two spaces; at most 2 per point; only when needed)
Put **double stars** around the key terms an examiner looks for. End with "## High-yield" and 3 points.
{figure}
SOURCE:
{source}"""


def _sheet_line(raw: str) -> str:
    body = raw.rstrip()
    if not body.strip() or body.strip().startswith("```"):
        return ""
    return body


async def stream_sheet(topic: str, context: str, parts: list[str] | None = None):
    """Yields the lines of a handwritten answer sheet as the model writes them."""
    fig = ("\nA labelled figure is shown beside the sheet. Where it fits, name these parts in your points, in this order: " + ", ".join(parts) + ".\n") if parts else ""
    prompt = SHEET.format(topic=topic, figure=fig, source=context[:4000] or GENERAL)   # a shorter source starts the first line sooner
    buf = ""
    async for tok in llm.chat_stream(prompt, model=_med(), temperature=0.1, max_tokens=700):
        buf += tok
        while "\n" in buf:
            raw, buf = buf.split("\n", 1)
            if _sheet_line(raw):
                yield _sheet_line(raw)
    if _sheet_line(buf):
        yield _sheet_line(buf)


DRAW = """You are a medical teacher sketching a simple 2-D diagram of "{name}" on a board for students. {source_note}
Return JSON only. The board is 400 wide and 500 tall (x from 0 to 400, y from 0 to 500).
Sketch it from named parts, each one a simple shape:
 - kind "ellipse": x, y = centre; w, h = width and height.
 - kind "rect": x, y = top-left corner; w, h. A rounded box. Use a tall thin one for a tube (vessel, nerve, trachea), a wide flat one for a muscle or a layer.
 - kind "line": x, y = start; x2, y2 = end. For a nerve, duct, cord, ligament or boundary.
Give 6 to 11 parts. The first part is the whole region or organ outline: large, and the others lie inside or around it. Put each part where it really lies in a textbook
front view or cross-section: a part that lies inside another goes inside its box, paired structures are drawn on both sides, and a deeper structure is drawn nearer the centre.
Leave small gaps; do not stack two parts on the same spot. Each part has a short name. Draw only parts that belong to this topic."""


async def draw(name: str, context: str) -> dict | None:
    """A board sketch made of named simple shapes; the client draws them by hand-like strokes and labels each one."""
    schema = {"type": "object", "properties": {"parts": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "kind": {"type": "string", "enum": ["ellipse", "rect", "line"]},
        "x": {"type": "number"}, "y": {"type": "number"}, "w": {"type": "number"}, "h": {"type": "number"}, "x2": {"type": "number"}, "y2": {"type": "number"}},
        "required": ["name", "kind", "x", "y"]}}}, "required": ["parts"]}
    note = "Base it on this reviewed material:\n" + context[:3000] if context else "No reviewed source exists: sketch standard textbook anatomy or physiology only."
    try:
        raw = await llm.chat_json(DRAW.format(name=name, source_note=note), schema, model=CFG["reason_model"], temperature=0.2, max_tokens=1100)
    except llm.LLMError:
        return None
    parts = []
    for p in raw.get("parts", [])[:12]:
        try:
            kind, nm = p["kind"], str(p.get("name", "")).strip()[:40]
            x, y = max(0.0, min(400.0, float(p["x"]))), max(0.0, min(500.0, float(p["y"])))
            if not nm:
                continue
            if kind == "line":
                x2, y2 = max(0.0, min(400.0, float(p.get("x2", x)))), max(0.0, min(500.0, float(p.get("y2", y))))
                if abs(x2 - x) + abs(y2 - y) < 12:
                    continue
                parts.append({"name": nm, "kind": "line", "x": x, "y": y, "x2": x2, "y2": y2})
            else:
                w, h = max(10.0, min(400.0, float(p.get("w", 0)))), max(10.0, min(500.0, float(p.get("h", 0))))
                parts.append({"name": nm, "kind": kind, "x": x, "y": y, "w": w, "h": h})
        except (KeyError, TypeError, ValueError):
            continue
    return {"parts": parts} if len(parts) >= 3 else None


EXPLAIN = """You are the teacher at the board in a classroom of medical students (Indian MBBS / NEET PG). The board topic is "{topic}".
What is on the board now:
{board}

THE STUDENT'S REQUEST
{marked}{question}
Answer exactly what the student asks, as a good faculty would: simply, correctly, the simplest idea first, from standard textbook knowledge and what is on the board.
If the student only marked lines, explain those lines in more depth. If the student asks a question, answer that question first and use the marked lines as the context.
If the student is wrong, correct them kindly and plainly. Answer in the language the student used.
Write it as handwriting on the board, nothing else:
## <a short heading that names what you are explaining>
- <a point, at most 16 words>      (3 to 6 points)
> <one line: a memory hook or clinical pearl, only if there is a good one>"""


async def stream_explain(topic: str, board: str, marked: list[str], question: str):
    mk = ("The student has marked these parts of the board and wants them explained:\n" + "\n".join(f"- {m}" for m in marked[:8]) + "\n") if marked else ""
    qs = f'The student asks: "{question.strip()[:400]}"\n' if question.strip() else ""
    if not mk and not qs:
        qs = "The student asks you to explain the board again, more simply.\n"
    prompt = EXPLAIN.format(topic=topic, board=board[:3500], marked=mk, question=qs)
    buf = ""
    async for tok in llm.chat_stream(prompt, model=_med(), temperature=0.2, max_tokens=520):
        buf += tok
        while "\n" in buf:
            raw, buf = buf.split("\n", 1)
            if _sheet_line(raw):
                yield _sheet_line(raw)
    if _sheet_line(buf):
        yield _sheet_line(buf)
