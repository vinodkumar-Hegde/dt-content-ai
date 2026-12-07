"""Measure the knowledge engine against REAL exam questions with a known correct answer.

For each question: the engine answers from the loaded books only (no options shown to the answering step);
a separate judge then decides which option that answer supports. Outcomes: right / wrong / not answered.
The questions are never used for teaching, and the sample is fixed by a seed so two versions can be compared on the same questions.

    .venv/bin/python tools/kb_bankcheck.py Anatomy 30 [seed]
"""
import asyncio, json, random, sqlite3, sys, time
from pathlib import Path
import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from brain import llm  # noqa: E402
from brain.config import CFG  # noqa: E402

subject, n = sys.argv[1], int(sys.argv[2])
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 7
WITH_OPTS = len(sys.argv) > 4 and sys.argv[4] == "opts"
db = sqlite3.connect("file:" + str(Path(__file__).resolve().parent.parent / "memory/brain.db") + "?mode=ro", uri=True)
rows = db.execute("SELECT id, stem, options, answer FROM questions WHERE kind='mcq' AND subject=? AND exam='NEET PG' AND (quality IS NULL OR quality='') AND length(stem) BETWEEN 40 AND 400", (subject,)).fetchall()
random.Random(seed).shuffle(rows)
rows = rows[:n]

JUDGE = """A student's question has options. An ANSWER was written from textbooks (without seeing the options). Decide which option the ANSWER supports.
Choose a letter only if the ANSWER clearly states or directly implies that option. If it does not settle the question, choose "none".

QUESTION: {q}
OPTIONS:
{o}

ANSWER: {a}"""
SCHEMA = {"type": "object", "properties": {"choice": {"type": "string"}}, "required": ["choice"]}


async def one(c, r):
    qid, stem, opts, gold = r
    opts = json.loads(opts)
    try:
        a = (await c.post("http://localhost:7700/api/admin/kb/ask", json={"question": stem + ((" Options: " + "; ".join(v for _, v in opts)) if WITH_OPTS else ""), "subjects": [subject], "verified_only": False, "fresh": True}, timeout=600)).json()
    except Exception as e:
        return {"id": qid, "verdict": "error", "why": str(e)[:80]}
    if a.get("abstained") or not a.get("answer"):
        return {"id": qid, "verdict": "not answered", "q": stem}
    o = "\n".join(f"{k}. {v}" for k, v in opts)
    j = await llm.chat_json(JUDGE.format(q=stem, o=o, a=a["answer"]), SCHEMA, model=CFG["reason_model"], temperature=0, max_tokens=60)
    ch = (j.get("choice") or "").strip().upper()[:1]
    return {"id": qid, "verdict": "right" if ch == gold else ("not answered" if ch not in "ABCD" or not ch else "wrong"), "gold": gold, "chose": ch, "q": stem, "a": a["answer"][:300]}


async def main():
    t0 = time.time(); out = []
    async with httpx.AsyncClient() as c:
        for r in rows:
            out.append(await one(c, r))
            k = [x["verdict"] for x in out]
            print(f"{len(out)}/{len(rows)} right={k.count('right')} wrong={k.count('wrong')} none={k.count('not answered')}", flush=True)
    res = {"subject": subject, "n": len(out), "secs": round(time.time() - t0), "items": out}
    Path(f"/tmp/bankcheck_{subject}_{seed}{"_opts" if WITH_OPTS else ""}.json").write_text(json.dumps(res, indent=1))
    k = [x["verdict"] for x in out]
    ans = k.count("right") + k.count("wrong")
    print(f"DONE {subject}: right {k.count('right')}, wrong {k.count('wrong')}, not answered {k.count('not answered')}; precision when answered = {k.count('right') / max(1, ans):.0%}")

asyncio.run(main())
