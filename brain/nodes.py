"""Short explanation of one box of a mind map or flowchart, shown when the student clicks it."""
from __future__ import annotations

from . import llm, medboard

_cache: dict[str, str] = {}
_EXAM = {"mbbs": "an MBBS university exam", "neetpg": "NEET PG", "fmge": "the FMGE / NExT screening exam"}


async def explain(topic: str, node: str, path: list[str], exam: str) -> str:
    exam = exam if exam in _EXAM else "mbbs"
    topic, node = (topic or "").strip()[:160], (node or "").strip()[:200]
    path = [str(p).strip()[:120] for p in (path or []) if str(p).strip()][-6:]
    key = f"{topic}|{node}|{exam}".lower()
    if key in _cache:
        return _cache[key]
    await medboard.refresh()
    where = " > ".join(path + [node]) if path else node
    prompt = (
        f"You are a senior medical teacher. A student studying '{topic}' for {_EXAM[exam]} tapped this box on a diagram: "
        f"\"{node}\" (position in the diagram: {where}).\n"
        "Explain what this box means in the context of the topic, in 2 to 4 short lines, plain text, one fact per line. "
        "Give standard textbook facts only that matter for the exam. No preamble, no heading, no bullets or markdown, "
        "and never mention being an AI."
    )
    text = (await llm.chat(prompt, model=medboard.model(), temperature=0.1, max_tokens=260)).strip()
    text = "\n".join(l.strip().lstrip("-*• ").replace("**", "") for l in text.splitlines() if l.strip())
    if text:
        _cache[key] = text
    return text
