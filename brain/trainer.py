"""The training engine: build a training set, fine-tune a model on this Mac, measure it, and turn it into an Ollama model.

The loop is  data -> train -> evaluate -> deploy.

- data:     examples from verified course content and from the audited question bank. The real NEET PG exam questions are NEVER used for
            training; they are the test set. Any practice question that is the same question as an exam question is dropped too.
- train:    a LoRA fine-tune with Apple's MLX (a small adapter on top of a base model), run as a background process that never touches
            the database. Ollama's models are unloaded first so the training has the memory.
- evaluate: the base model and the tuned model answer the same real exam questions; you see both numbers.
- deploy:   the adapter is fused into the base model and imported into Ollama as a new model you can assign to a job.

Fine-tuning changes how the model writes and answers. Facts stay in retrieval, where a doctor can correct them.
"""
from __future__ import annotations

import asyncio
import json
import random
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from . import aiengine, bank, llm, sources
from .config import CFG, ROOT
from .memory import store

DIR = ROOT / "finetune"
SYSTEM = ("You are DocTutorials AI Tutor, a medical teacher for Indian MBBS, NEET PG and residency students. "
          "Answer only from established medical content, simply and in the order a student should learn it.")
BASES = [
    ("mlx-community/Llama-3.2-1B-Instruct-4bit", "1B, 0.7 GB: a quick test run (about a minute)"),
    ("mlx-community/Llama-3.2-3B-Instruct-4bit", "3B, 1.8 GB: recommended; imports into Ollama"),
    ("mlx-community/Qwen2.5-3B-Instruct-4bit", "3B, 1.8 GB: good at medicine for its size"),
    ("mlx-community/Qwen2.5-7B-Instruct-4bit", "7B, 4.3 GB: best quality that fits; slower, needs the other models unloaded"),
]

store.x("""CREATE TABLE IF NOT EXISTS train_runs(id INTEGER PRIMARY KEY, kind TEXT, name TEXT, base TEXT, dataset TEXT, params TEXT DEFAULT '{}', status TEXT DEFAULT 'running',
  step TEXT DEFAULT '', started REAL, finished REAL DEFAULT 0, loss TEXT DEFAULT '[]', result TEXT DEFAULT '{}', error TEXT DEFAULT '', parent INTEGER DEFAULT 0)""")
procs: dict[int, asyncio.subprocess.Process] = {}
_env: dict = {}


# ---- environment: which Python has MLX
def _candidates() -> list[Path]:
    out = []
    if CFG.get("trainer_python"):
        out.append(Path(CFG["trainer_python"]).expanduser())
    out += [ROOT / ".venv" / "bin" / "python", Path.home() / ".venv-vllm-metal" / "bin" / "python"]
    return out


def env(refresh: bool = False) -> dict:
    if _env and not refresh and time.time() - _env["t"] < 60:
        return _env["v"]
    found = {"ready": False, "python": "", "mlx_lm": "", "metal": False}
    for py in _candidates():
        if not py.exists():
            continue
        try:
            r = subprocess.run([str(py), "-c", "import mlx_lm, mlx.core as m; print(mlx_lm.__version__, m.metal.is_available())"], capture_output=True, text=True, timeout=40)
        except Exception:
            continue
        if r.returncode == 0:
            ver, metal = r.stdout.split()[:2]
            found = {"ready": metal == "True", "python": str(py), "mlx_lm": ver, "metal": metal == "True"}
            break
    try:
        mem = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True).stdout.strip()) / 2**30
        chip = subprocess.run(["sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip()
    except Exception:
        mem, chip = 0, ""
    v = {**found, "ram_gb": round(mem), "chip": chip, "bases": [{"name": n, "note": d} for n, d in BASES], "running": any(p.returncode is None for p in procs.values())}
    _env.update(t=time.time(), v=v)
    return v


# ---- data
def _clean_expl(t: str) -> str:
    t = re.sub(r"\s+", " ", t or "").strip()
    t = re.sub(r"^(?:ans(?:wer)?\.?\s*(?:is|[-–:.])?\s*)?\(?[a-dA-D]\)?[.):]?\s+", "", t, count=1) if re.match(r"^\s*ans", t, re.I) else t
    if len(t) > 700:
        cut = t[:700]
        t = cut[:max(cut.rfind(". "), 400) + 1] if ". " in cut[400:] else cut.rstrip() + "…"
    return t.strip()


def _norm(s: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", (s or "").lower()))


def _make_converter():
    import importlib.util
    spec = importlib.util.spec_from_file_location("make_finetune_data", ROOT / "tools" / "make_finetune_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def datasets() -> list[dict]:
    out = []
    for d in sorted((DIR / "datasets").glob("*/manifest.json"), key=lambda p: -p.stat().st_mtime) if (DIR / "datasets").exists() else []:
        try:
            out.append(json.loads(d.read_text()))
        except ValueError:
            pass
    return out


def build_dataset(name: str, use_course: bool = True, use_bank: bool = True, bank_n: int = 3000, subjects: list[str] | None = None) -> dict:
    name = re.sub(r"[^a-z0-9._-]+", "-", name.strip().lower()).strip("-")[:40]
    if not name:
        raise ValueError("Give the dataset a name.")
    bank_n = max(0, min(int(bank_n), 20000))
    rng = random.Random(7)
    ex, counts, notes = [], {"course": 0, "bank": 0}, []

    def add(user, assistant):
        ex.append({"messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user.strip()}, {"role": "assistant", "content": assistant.strip()}]})

    if use_course:
        conv = _make_converter()
        for line in sources.export_lines():
            for e in conv.convert(json.loads(line)):
                ex.append(e); counts["course"] += 1
    if use_bank and bank_n:
        exam_stems = {_norm(r["stem"]) for r in store.q("SELECT stem FROM questions WHERE source LIKE 'NEET PG exam%'")}
        subs = subjects or [r["subject"] for r in store.q("SELECT DISTINCT subject FROM questions WHERE kind='mcq' AND quality='' AND subject!=''")]
        per = max(1, bank_n // max(1, len(subs))); dropped = 0; seen = set()
        for sub in subs:
            rows = store.q("SELECT stem, options, answer, explanation FROM questions WHERE kind='mcq' AND quality='' AND source NOT LIKE 'NEET PG exam%' AND subject=? AND length(explanation)>=40 "
                           "ORDER BY RANDOM() LIMIT ?", (sub, per * 2))
            taken = 0
            for r in rows:
                key = _norm(r["stem"])
                if key in exam_stems:
                    dropped += 1; continue
                if key in seen or taken >= per:
                    continue
                opts = json.loads(r["options"] or "[]"); d = dict(opts)
                expl = _clean_expl(r["explanation"])
                if len(expl) < 30 or r["answer"] not in d:
                    continue
                seen.add(key); taken += 1
                add(f"{r['stem'].strip()}\n" + "\n".join(f"{k}. {t}" for k, t in opts), f"Answer: {r['answer']}. {d[r['answer']]}\n{expl}")
                counts["bank"] += 1
        if dropped:
            notes.append(f"{dropped} practice questions were dropped because they are the same as real exam questions.")
    if len(ex) < 20:
        raise ValueError("Fewer than 20 examples: turn on the question bank, or publish more verified content first.")
    rng.shuffle(ex)
    cut = max(5, len(ex) // 20)
    out = DIR / "datasets" / name
    out.mkdir(parents=True, exist_ok=True)
    (out / "valid.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ex[:cut]))
    (out / "train.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in ex[cut:]))
    chars = sum(len(m["content"]) for e in ex for m in e["messages"])
    man = {"name": name, "created": time.time(), "train": len(ex) - cut, "valid": cut, "from_course": counts["course"], "from_bank": counts["bank"], "tokens_est": chars // 4,
           "rule": "Real NEET PG exam questions are never used for training; they are the test set.", "notes": notes, "path": str(out),
           "samples": [{"user": e["messages"][1]["content"][:300], "assistant": e["messages"][2]["content"][:300]} for e in ex[:3]]}
    (out / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1))
    return man


# ---- runs
def runs(limit: int = 20) -> list[dict]:
    out = []
    for r in store.q("SELECT * FROM train_runs ORDER BY id DESC LIMIT ?", (limit,)):
        d = dict(r); d["params"] = json.loads(d["params"] or "{}"); d["loss"] = json.loads(d["loss"] or "[]"); d["result"] = json.loads(d["result"] or "{}")
        out.append(d)
    return out


def get_run(rid: int) -> dict | None:
    r = next((x for x in runs(200) if x["id"] == rid), None)
    if r:
        log = DIR / "runs" / str(rid) / "log.txt"
        r["log"] = log.read_text(errors="replace")[-3000:] if log.exists() else ""
    return r


async def free_memory() -> None:
    """Unload every Ollama model so the trainer has the whole of the memory."""
    try:
        for name in list((await aiengine._loaded()).keys()):
            await llm._client.post("/api/generate", json={"model": name, "keep_alive": 0}, timeout=20)
    except Exception:
        pass


def _busy() -> bool:
    return any(p.returncode is None for p in procs.values())


async def _exec(rid: int, steps: list[tuple[str, list[str]]], total: int = 0) -> None:
    """Run commands one after another, writing the output to a log, parsing training loss, and recording how it ended."""
    out = DIR / "runs" / str(rid); out.mkdir(parents=True, exist_ok=True)
    log = (out / "log.txt").open("a")
    losses: list = []
    try:
        for label, cmd in steps:
            store.x("UPDATE train_runs SET step=? WHERE id=?", (label, rid))
            log.write(f"\n=== {label}\n$ {' '.join(cmd)}\n"); log.flush()
            p = procs[rid] = await asyncio.create_subprocess_exec(*cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT, cwd=str(ROOT))
            tail = []
            async for raw in p.stdout:
                line = re.sub(r"\x1b\[[0-9;]*[A-Za-z]", "", raw.decode(errors="replace")).rstrip()
                log.write(line + "\n"); log.flush(); tail = (tail + [line])[-6:]
                m = re.search(r"Iter (\d+): Train loss ([\d.]+)", line) or re.match(r"^\s*(\d+)\s+([\d.]+)\s*[▲▼▬]?\s+\d+\s+[\d.]+k?\s*$", line)
                if m:
                    losses.append([int(m.group(1)), float(m.group(2)), None]); store.x("UPDATE train_runs SET loss=?, step=? WHERE id=?", (json.dumps(losses[-400:]), f"{label}: step {m.group(1)}" + (f" of {total}" if total else ""), rid))
                m = re.search(r"Iter (\d+): Val loss ([\d.]+)", line) or re.match(r"^\s*(\d+)\s+val\s+([\d.]+)", line)
                if m:
                    losses.append([int(m.group(1)), None, float(m.group(2))]); store.x("UPDATE train_runs SET loss=? WHERE id=?", (json.dumps(losses[-400:]), rid))
                m = re.match(r'^\{"result":(.*)\}$', line)
                if m:
                    store.x("UPDATE train_runs SET result=? WHERE id=?", (json.dumps(json.loads("{" + '"result":' + m.group(1) + "}")["result"]), rid))
                m = re.match(r'^\{"progress": (\d+)', line)
                if m:
                    store.x("UPDATE train_runs SET step=? WHERE id=?", (f"{label}: {m.group(1)} questions", rid))
            code = await p.wait()
            if code != 0:
                status = "stopped" if code in (-15, -9) else "failed"
                store.x("UPDATE train_runs SET status=?, finished=?, error=? WHERE id=?", (status, time.time(), "" if status == "stopped" else " | ".join(t for t in tail if t)[-300:], rid))
                return
        store.x("UPDATE train_runs SET status='done', finished=?, step='finished' WHERE id=?", (time.time(), rid))
    except Exception as e:
        store.x("UPDATE train_runs SET status='failed', finished=?, error=? WHERE id=?", (time.time(), f"{e.__class__.__name__}: {e}"[:300], rid))
    finally:
        log.close()


def _new_run(kind, name, base, dataset, params, parent=0) -> int:
    return store.x("INSERT INTO train_runs(kind, name, base, dataset, params, started, parent, step) VALUES(?,?,?,?,?,?,?,?)", (kind, name, base, dataset, json.dumps(params), time.time(), parent, "starting")).lastrowid


async def start_train(name: str, base: str, dataset: str, iters: int, batch: int, layers: int, lr: float) -> dict:
    e = env(True)
    if not e["ready"]:
        raise ValueError("MLX is not available. It needs an Apple Silicon Mac with the mlx-lm package.")
    if _busy():
        raise ValueError("Something is already running. Wait for it to finish.")
    ds = DIR / "datasets" / dataset
    if not (ds / "train.jsonl").exists():
        raise ValueError("Choose a dataset first (step 1).")
    if not re.match(r"^[A-Za-z0-9._/-]{3,120}$", base):
        raise ValueError("That base model name is not valid.")
    iters, batch, layers = max(10, min(int(iters), 3000)), max(1, min(int(batch), 8)), max(2, min(int(layers), 32)); lr = max(1e-6, min(float(lr), 1e-3))
    name = re.sub(r"[^a-z0-9._-]+", "-", name.strip().lower()).strip("-")[:40] or "run"
    rid = _new_run("train", name, base, dataset, {"iters": iters, "batch": batch, "layers": layers, "lr": lr})
    adapter = DIR / "runs" / str(rid) / "adapter"
    cmd = [e["python"], "-m", "mlx_lm", "lora", "--model", base, "--train", "--data", str(ds), "--iters", str(iters), "--batch-size", str(batch), "--num-layers", str(layers),
           "--learning-rate", str(lr), "--adapter-path", str(adapter), "--save-every", str(max(25, iters // 4)), "--steps-per-eval", str(max(25, iters // 6)), "--val-batches", "8",
           "--max-seq-length", "1024", "--mask-prompt", "--grad-checkpoint"]
    await free_memory()
    asyncio.create_task(_exec(rid, [("Training", cmd)], iters))
    return {"id": rid}


def stop(rid: int) -> dict:
    p = procs.get(rid)
    if not p or p.returncode is not None:
        raise ValueError("That run is not running.")
    p.terminate()
    return {"ok": True}


def eval_questions(n: int) -> list[dict]:
    """The fixed test set: real NEET PG exam questions, in the same order every time."""
    rows = [bank.row(r) for r in store.q("SELECT * FROM questions WHERE source LIKE 'NEET PG exam%' AND quality='' AND length(explanation)>20 ORDER BY id")]
    random.Random(11).shuffle(rows)
    return [{"stem": q["stem"], "options": q["options"], "answer": q["answer"], "subject": q.get("subject") or "Other"} for q in rows[:n]]


async def start_eval(run_id: int, base: str, n: int) -> dict:
    """Score a model on the real exam questions. run_id 0 = the base model alone; otherwise the base plus that run's adapter."""
    e = env(True)
    if not e["ready"]:
        raise ValueError("MLX is not available.")
    if _busy():
        raise ValueError("Something is already running. Wait for it to finish.")
    n = max(10, min(int(n), 200))
    adapter = ""
    if run_id:
        src = get_run(run_id)
        if not src or src["kind"] != "train" or src["status"] != "done":
            raise ValueError("Pick a finished training run.")
        base, adapter = src["base"], str(DIR / "runs" / str(run_id) / "adapter")
    rid = _new_run("eval", f"eval of {'run ' + str(run_id) if run_id else 'base'}", base, "", {"n": n, "adapter": bool(adapter)}, parent=run_id)
    out = DIR / "runs" / str(rid); out.mkdir(parents=True, exist_ok=True)
    (out / "questions.json").write_text(json.dumps(eval_questions(n)))
    cmd = [e["python"], str(ROOT / "tools" / "mlx_eval.py"), "--model", base, "--data", str(out / "questions.json")] + (["--adapter", adapter] if adapter else [])
    await free_memory()
    asyncio.create_task(_exec(rid, [("Answering real exam questions", cmd)], n))
    return {"id": rid}


async def start_deploy(run_id: int, name: str) -> dict:
    e = env(True)
    src = get_run(run_id)
    if not src or src["kind"] != "train" or src["status"] != "done":
        raise ValueError("Pick a finished training run.")
    if _busy():
        raise ValueError("Something is already running. Wait for it to finish.")
    name = re.sub(r"[^a-z0-9._-]+", "-", name.strip().lower()).strip("-")[:40]
    if not name:
        raise ValueError("Name the new model.")
    if not shutil.which("ollama"):
        raise ValueError("The ollama command was not found.")
    fused = DIR / "fused" / name
    if fused.exists():
        shutil.rmtree(fused)
    fused.parent.mkdir(parents=True, exist_ok=True)
    rid = _new_run("deploy", name, src["base"], src["dataset"], {"from_run": run_id}, parent=run_id)
    mf = DIR / "runs" / str(rid) / "Modelfile"; mf.parent.mkdir(parents=True, exist_ok=True)
    mf.write_text(f'FROM {fused}\nSYSTEM """{aiengine.TUTOR_SYSTEM}"""\nPARAMETER temperature 0.3\nPARAMETER num_ctx {int(CFG["fast_ctx"])}\n')
    steps = [("Combining the adapter with the base model", [e["python"], "-m", "mlx_lm", "fuse", "--model", src["base"], "--adapter-path", str(DIR / "runs" / str(run_id) / "adapter"), "--save-path", str(fused), "--dequantize"]),
             ("Importing into Ollama", ["ollama", "create", name, "-f", str(mf), "--quantize", "int4"])]
    await free_memory()
    asyncio.create_task(_exec(rid, steps))
    return {"id": rid, "name": name}


def delete_run(rid: int) -> dict:
    """Forget a run and delete its files (adapter, log, and for a deployment the fused model). The Ollama model is removed separately in AI engine."""
    r = get_run(rid)
    if not r:
        raise ValueError("No such run.")
    if r["status"] == "running":
        raise ValueError("Stop it first.")
    freed = 0
    for d in [DIR / "runs" / str(rid)] + ([DIR / "fused" / r["name"]] if r["kind"] == "deploy" else []):
        if d.exists() and d.resolve().is_relative_to(DIR.resolve()):
            freed += sum(f.stat().st_size for f in d.rglob("*") if f.is_file())
            shutil.rmtree(d)
    store.x("DELETE FROM train_runs WHERE id=?", (rid,))
    return {"freed_mb": round(freed / 1e6)}


def delete_dataset(name: str) -> dict:
    d = DIR / "datasets" / re.sub(r"[^a-z0-9._-]", "", name)
    if not d.exists() or not d.resolve().is_relative_to((DIR / "datasets").resolve()):
        raise ValueError("No such dataset.")
    shutil.rmtree(d)
    return {"ok": True}
