"""Turns the verified training data into instruction-following files for fine-tuning a language model.

    PYTHONPATH=. uv run python tools/make_finetune_data.py            # writes finetune/train.jsonl and finetune/valid.jsonl

Only verified material is used: published modules (explanations, exam questions with answer keys, labelled figures,
flowcharts and mind maps) and verified sources. Each record is one chat example in the format mlx-lm and most
fine-tuning tools read: {"messages": [system, user, assistant]}. See tools/FINETUNE.md for what to do next.
"""
import json
import random
from pathlib import Path

from brain import sources

SYSTEM = ("You are DocTutorials AI Tutor, a medical teacher for Indian MBBS, NEET PG and residency students. "
          "Answer only from established, verified medical content, simply and in the order a student should learn it.")


def example(user: str, assistant: str) -> dict:
    return {"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user.strip()}, {"role": "assistant", "content": assistant.strip()}]}


def convert(rec: dict):
    t = rec["type"]
    where = f"{rec.get('subject', '')} › {rec.get('topic', '')}".strip(" ›")
    if t == "explanation":
        yield example(rec["instruction"], rec["output"])
    elif t == "mcq":
        opts = "\n".join(f"{'ABCDEF'[i]}. {o}" for i, o in enumerate(rec["options"]))
        yield example(f"{rec['question']}\n{opts}", f"Answer: {rec['answer']}\n{rec.get('explanation', '')}")
    elif t == "short_answer" and rec.get("answer"):
        yield example(rec["question"], rec["answer"])
    elif t == "figure" and rec["structures"]:
        yield example(f"Label the structures in this figure: {rec['caption']} ({where}).", "\n".join(f"{i + 1}. {s['label']}" + (f": {s['note']}" if s["note"] else "") for i, s in enumerate(rec["structures"])))
    elif t == "diagram":
        kind = "mind map" if rec["diagram"] == "mind" else "flowchart"
        yield example(f"Make a {kind} of {rec.get('title') or rec.get('module')} ({where}).", rec["outline"])


def main():
    rows = []
    for line in sources.export_lines():
        rows += list(convert(json.loads(line)))
    random.Random(7).shuffle(rows)
    cut = max(1, len(rows) // 10) if len(rows) > 9 else 0
    out = Path("finetune")
    out.mkdir(exist_ok=True)
    for name, part in (("valid.jsonl", rows[:cut]), ("train.jsonl", rows[cut:])):
        (out / name).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in part))
    print(f"{len(rows)} examples: {len(rows) - cut} train, {cut} validation, written to {out}/")
    if len(rows) < 300:
        print("That is a small set. Fine-tuning needs at least a few hundred good examples, ideally thousands; publish more verified modules first.")


if __name__ == "__main__":
    main()
