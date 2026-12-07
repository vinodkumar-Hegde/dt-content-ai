"""Answer real exam questions with an MLX model (optionally with a LoRA adapter) and report accuracy.

Runs in the training Python, never touches the database: the server writes the questions to a file first.
    python tools/mlx_eval.py --model <base> [--adapter <dir>] --data questions.json

Prints {"progress": n} lines while it works and a final {"result": {...}} line the server stores.
"""
import argparse
import json
import re
import time

ap = argparse.ArgumentParser()
ap.add_argument("--model", required=True)
ap.add_argument("--adapter", default="")
ap.add_argument("--data", required=True)
a = ap.parse_args()

from mlx_lm import generate, load  # noqa: E402

model, tok = load(a.model, adapter_path=a.adapter or None)
qs = json.load(open(a.data))
SYSTEM = "You are a medical teacher. Answer the exam question."
t0, ok, by = time.time(), 0, {}
for i, q in enumerate(qs, 1):
    user = ("Answer this medical entrance exam question. Choose the single best option. Reply in the form 'Answer: X'.\n\n" + q["stem"] + "\n"
            + "\n".join(f"{k}. {t}" for k, t in q["options"]))
    prompt = tok.apply_chat_template([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], add_generation_prompt=True, tokenize=False)
    out = generate(model, tok, prompt=prompt, max_tokens=14, verbose=False)
    m = re.search(r"Answer\s*[:\-]?\s*\(?([A-D])\b", out) or re.search(r"\b([A-D])\b", out)
    got = m.group(1) if m else None
    hit = 1 if got == q["answer"] else 0
    ok += hit
    row = by.setdefault(q.get("subject", "Other"), [0, 0]); row[0] += 1; row[1] += hit
    if i % 5 == 0 or i == len(qs):
        print(json.dumps({"progress": i}), flush=True)
print('{"result":' + json.dumps({"n": len(qs), "correct": ok, "accuracy": round(ok / max(1, len(qs)) * 100, 1), "secs": round(time.time() - t0, 1), "by_subject": by}) + "}", flush=True)
