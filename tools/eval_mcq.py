"""Measure how often a model answers real NEET PG questions correctly, with and without the question bank as reference.

    .venv/bin/python tools/eval_mcq.py [model] [number of questions]

Questions are a fixed random sample of the real-exam split. In the "with references" run the question itself is
excluded from the references, so this is the case of a student pasting a question the bank does not contain.
"""
import asyncio, json, random, sys
sys.path.insert(0, ".")
from brain import bank, llm
from brain.config import CFG
from brain.memory import store

model = sys.argv[1] if len(sys.argv) > 1 else CFG["reason_model"]
n = int(sys.argv[2]) if len(sys.argv) > 2 else 100
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string", "enum": ["A", "B", "C", "D"]}}, "required": ["answer"]}


async def ask(q, refs):
    prompt = ("Answer this medical entrance exam question. Choose the single best option.\n\n"
              f"{q['stem']}\n" + "\n".join(f"{k}. {t}" for k, t in q["options"])
              + bank.block(refs, "\nTrusted reference facts (solved questions with explanations). Use them if they apply:"))
    try:
        return (await llm.chat_json(prompt, SCHEMA, model=model, temperature=0, max_tokens=20)).get("answer")
    except llm.LLMError:
        return None


async def main():
    rows = [bank.row(r) for r in store.q("SELECT * FROM questions WHERE source LIKE 'NEET PG exam%' ORDER BY id")]
    random.Random(7).shuffle(rows)
    rows = rows[:n]
    plain = grounded = with_refs = 0
    for i, q in enumerate(rows, 1):
        refs = bank.references(q["stem"] + " " + " ".join(t for _, t in q["options"]), n=3, exclude=q["id"])
        a, b = await ask(q, []), await ask(q, refs)
        plain += a == q["answer"]; grounded += b == q["answer"]; with_refs += bool(refs)
        if i % 10 == 0:
            print(f"{i:4d}  model alone {plain / i:.0%}   with references {grounded / i:.0%}   (references found for {with_refs / i:.0%})", flush=True)
    print(json.dumps({"model": model, "questions": n, "alone": plain / n, "with_references": grounded / n, "had_references": with_refs / n}))

asyncio.run(main())
