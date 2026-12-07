"""Decide the answer to a multiple-choice question BEFORE explaining it.

Measured on 200 real NEET PG exam questions the model has never seen (tools: AI engine > Evaluation):
    model alone                                 74.5%
    + 3 related solved questions                81.5%   <- this module (one careful answer, no voting: voting scored 78.0%)
The reference questions come from the audited question bank. A question that is itself in the bank never reaches this: it has its own answer key.
"""
from __future__ import annotations

from . import bank, llm
from .config import CFG

SCHEMA = {"type": "object", "properties": {"answer": {"type": "string", "enum": ["A", "B", "C", "D", "E"]}}, "required": ["answer"]}


def build_prompt(stem: str, options: list, refs: list[dict]) -> str:
    return ("Answer this medical entrance exam question. Choose the single best option.\n\n" + f"{stem}\n" + "\n".join(f"{k}. {t}" for k, t in options)
            + bank.block(refs, "\nTrusted reference facts (solved questions with explanations). Use them if they apply:"))


async def decide(stem: str, options: list, exclude_id: int = 0, model: str | None = None) -> dict:
    """{"answer": letter or "", "refs": [reference dicts]}. Never raises for a model hiccup: an empty answer means "could not decide"."""
    letters = {k for k, _ in options}
    refs = bank.references(stem + " " + " ".join(t for _, t in options), n=3, exclude=exclude_id)
    failed = False
    try:
        out = await llm.chat_json(build_prompt(stem, options, refs), SCHEMA, model=model or CFG["reason_model"], temperature=0, max_tokens=20)
        a = (out.get("answer") or "").upper()
    except llm.LLMError:
        a, failed = "", True
    return {"answer": a if a in letters else "", "refs": refs, "failed": failed}
