"""The admin's AI control centre: which model does which job, how fast and how accurate each one is, the tuning settings,
the fine-tuning export, and one overview of everything that needs a person's attention.

Nothing here invents numbers: model sizes and "loaded" come from Ollama, accuracy comes from real exam questions in the bank,
counts come from the database. Changes to models and settings are written to brain.config.json and applied at once.
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json

import httpx
import random
import re
import time
from contextlib import redirect_stdout

from . import bank, learning, library, llm, modules, sources, validated
from .config import CFG, CONFIG_FILE, ROOT
from .memory import store

ROLES = [
    ("reason_model", "Reasoning", "Deep answers, decisions and drafting when no drafting model is set"),
    ("medical_model", "Medical", "Board answers, MCQ explanations and mnemonics"),
    ("answer_model", "Chat", "Everyday answers in the student chat"),
    ("fast_model", "Fast", "Background tagging and routing"),
    ("vision_model", "Vision", "Reading images students upload (must understand pictures)"),
    ("transform_model", "Drafting", "First drafts of modules from sources (empty = use Reasoning)"),
    ("embed_model", "Search", "Turns text into vectors for finding the right passage (fixed: changing it needs a full re-index)"),
]
FIXED = {"embed_model"}

store.x("""CREATE TABLE IF NOT EXISTS eval_runs(id INTEGER PRIMARY KEY, model TEXT, n INTEGER, done INTEGER DEFAULT 0, correct INTEGER DEFAULT 0,
  secs REAL DEFAULT 0, started REAL, finished REAL DEFAULT 0, error TEXT DEFAULT '')""")
for _c, _d in (("refs", "INTEGER DEFAULT 0"), ("detail", "TEXT DEFAULT ''"), ("mode", "TEXT DEFAULT ''"), ("subject", "TEXT DEFAULT ''"), ("per", "INTEGER DEFAULT 0"), ("skipped", "INTEGER DEFAULT 0")):
    if not any(r["name"] == _c for r in store.q("PRAGMA table_info(eval_runs)")):
        store.x(f"ALTER TABLE eval_runs ADD COLUMN {_c} {_d}")


def _save(patch: dict) -> None:
    cfg = json.loads(CONFIG_FILE.read_text()) if CONFIG_FILE.exists() else {}
    cfg.update(patch)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
    CFG.update(patch)


async def _tags() -> list[dict]:
    try:
        return (await llm._client.get("/api/tags", timeout=5)).json().get("models", [])
    except Exception:
        return []


async def _loaded() -> dict[str, dict]:
    try:
        return {m["name"]: m for m in (await llm._client.get("/api/ps", timeout=5)).json().get("models", [])}
    except Exception:
        return {}


def _has(name: str, tags: dict[str, dict]) -> dict | None:
    return tags.get(name) or (tags.get(name + ":latest") if ":" not in name else None)


async def models() -> dict:
    tags = {m["name"]: m for m in await _tags()}
    loaded = await _loaded()
    roles = []
    for key, label, what in ROLES:
        name = CFG.get(key) or ""
        t = _has(name, tags) if name else None
        roles.append({"key": key, "label": label, "what": what, "model": name, "installed": bool(t) or not name, "size": round((t or {}).get("size", 0) / 1e9, 1),
                      "loaded": bool(name) and any(k == name or k.split(":")[0] == name.split(":")[0] and ":" not in name for k in loaded), "fixed": key in FIXED})
    used = {r["model"] for r in roles if r["model"]}
    dets = {n: await details(n) for n in tags}
    installed = [{"name": n, "size": round(m.get("size", 0) / 1e9, 1), "used": n in used or n.split(":")[0] in {u.split(":")[0] for u in used if ":" not in u},
                  "loaded": n in loaded, "ram": round(loaded[n].get("size", 0) / 1e9, 1) if n in loaded else 0, **dets.get(n, {})} for n, m in sorted(tags.items())]
    return {"roles": roles, "installed": installed, "reachable": bool(tags), "disk_gb": round(sum(m["size"] for m in installed), 1)}


async def set_models(roles: dict) -> dict:
    tags = {m["name"]: m for m in await _tags()}
    patch = {}
    for key, val in roles.items():
        if key not in {r[0] for r in ROLES}:
            raise ValueError(f"Unknown role {key}.")
        if key in FIXED:
            raise ValueError("The search model cannot be changed here: every memory would have to be re-indexed first.")
        val = (val or "").strip()
        if val and not _has(val, tags):
            raise ValueError(f"{val} is not installed in Ollama. Install it first with: ollama pull {val}")
        patch[key] = val
    if patch.get("reason_model") == "" or patch.get("answer_model") == "" or patch.get("fast_model") == "":
        raise ValueError("Reasoning, Chat and Fast need a model.")
    _save(patch)
    return await models()


async def speed(model: str) -> dict:
    """One short generation: how long the model takes to start (load) and how fast it writes."""
    tags = {m["name"]: m for m in await _tags()}
    if not _has(model, tags):
        raise ValueError(f"{model} is not installed.")
    payload = {"model": model, "messages": [{"role": "user", "content": "Name three bones of the forearm and hand, one short line each."}], "stream": False,
               "options": {"num_predict": 60, "temperature": 0, "num_ctx": int(CFG["fast_ctx"])}, **({"think": False} if "qwen3" in model else {})}
    t0 = time.time()
    r = await llm._post("/api/chat", payload)
    wall = time.time() - t0
    ev, dur = r.get("eval_count", 0), max(1, r.get("eval_duration", 1))
    return {"model": model, "tokens_per_sec": round(ev / (dur / 1e9), 1), "load_sec": round(r.get("load_duration", 0) / 1e9, 1), "total_sec": round(wall, 1)}


# ---- accuracy: real exam questions, the same fixed sample every time so runs can be compared
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string", "enum": ["A", "B", "C", "D"]}}, "required": ["answer"]}
_running: dict[int, asyncio.Task] = {}


def runs(limit: int = 12) -> list[dict]:
    return [dict(r) for r in store.q("SELECT * FROM eval_runs ORDER BY id DESC LIMIT ?", (limit,))]


# How the question is put to the model. "strict" drops reference questions that are near-copies of the test question, so the score is for a NEW question.
MODES = {
    "direct": ("Alone", dict(refs=0, strict=False, votes=1, think=False)),
    "refs": ("With references", dict(refs=3, strict=False, votes=1, think=False)),
    "strict": ("References, new questions only", dict(refs=3, strict=True, votes=1, think=False)),
    "strict5": ("5 references, new questions only", dict(refs=5, strict=True, votes=1, think=False)),
    "vote": ("References + 5 votes, new questions only", dict(refs=3, strict=True, votes=5, think=False)),
    "app": ("What the app does for a new question", dict(refs=3, strict=False, votes=1, think=False, app=True)),
    "think": ("References + thinking, new questions only", dict(refs=3, strict=True, votes=1, think=True)),
    "thinkvote": ("References + thinking + 3 votes", dict(refs=3, strict=True, votes=3, think=True)),
}


async def start_eval(model: str, n: int, refs: bool = False, mode: str = "", subject: str = "", per: int = 0) -> dict:
    tags = {m["name"]: m for m in await _tags()}
    if not _has(model, tags):
        raise ValueError(f"{model} is not installed.")
    if any(not t.done() for t in _running.values()):
        raise ValueError("A test is already running. Wait for it to finish: two at once would slow the student chat.")
    mode = mode if mode in MODES else ("refs" if refs else "direct")
    n = max(10, min(int(n), 300))
    per = max(0, min(int(per), 100))
    if per:                                              # the same number of questions from every subject
        n = sum(min(per, c) for c in _subject_counts().values())
    rid = store.x("INSERT INTO eval_runs(model, n, started, refs, mode, subject, per) VALUES(?,?,?,?,?,?,?)", (model, n, time.time(), 1 if MODES[mode][1]["refs"] else 0, mode, subject, per)).lastrowid
    _running[rid] = asyncio.create_task(_eval(rid, model, n, mode, subject, per))
    return {"id": rid}


def stop_eval() -> dict:
    """Stop whatever accuracy test is running and keep the answers it has given so far."""
    stopped = 0
    for rid, t in list(_running.items()):
        if not t.done():
            t.cancel(); stopped += 1
            store.x("UPDATE eval_runs SET finished=?, error=? WHERE id=? AND finished=0", (time.time(), "stopped by you", rid))
    if not stopped:                                   # a test left behind by a restart
        store.x("UPDATE eval_runs SET finished=?, error='stopped' WHERE finished=0", (time.time(),))
    return {"stopped": stopped}


def _subject_counts() -> dict[str, int]:
    return {r["subject"]: r["n"] for r in store.q("SELECT subject, COUNT(*) n FROM questions WHERE source LIKE 'NEET PG exam%' AND quality='' AND length(explanation)>20 AND subject!='' GROUP BY subject")}


def _stem_of(ref_text: str) -> str:
    return ref_text.split("\nCorrect answer:")[0].removeprefix("Q: ")


def _near(a: str, b: str) -> bool:
    x, y = set(bank.tokens(a)), set(bank.tokens(b))
    return bool(x and y) and len(x & y) / len(x | y) >= 0.55


async def _answer(model: str, prompt: str, o: dict) -> str | None:
    """One answer, by the method in `o`: plain, several votes, or with the model's thinking switched on."""
    votes, tally = o["votes"], {}
    for i in range(votes):
        try:
            if o["think"]:
                r = await llm._post("/api/chat", {"model": model, "stream": False, "think": True, "messages": [{"role": "user", "content": prompt}], "format": SCHEMA,
                                                  "options": {"temperature": 0.5 if votes > 1 else 0, "num_ctx": int(CFG["reason_ctx"]), "num_predict": 3000}})
                a = json.loads(r["message"]["content"]).get("answer")
            else:
                a = (await llm.chat_json(prompt, SCHEMA, model=model, temperature=0.7 if votes > 1 else 0, max_tokens=20)).get("answer")
        except (llm.LLMError, ValueError, KeyError):
            a = None
        if a:
            tally[a] = tally.get(a, 0) + 1
    return max(tally, key=tally.get) if tally else None


async def _eval(rid: int, model: str, n: int, mode: str = "direct", subject: str = "", per: int = 0) -> None:
    o = MODES[mode][1]
    try:
        rows = [bank.row(r) for r in store.q("SELECT * FROM questions WHERE source LIKE 'NEET PG exam%' AND quality='' AND length(explanation)>20 ORDER BY id")]
        random.Random(11).shuffle(rows)
        if subject:
            rows = [r for r in rows if r.get("subject") == subject]
        if per:
            taken: dict[str, int] = {}
            pick = []
            for r in rows:
                sub = r.get("subject") or ""
                if sub and taken.get(sub, 0) < per:
                    taken[sub] = taken.get(sub, 0) + 1; pick.append(r)
            rows = pick
        t0, by = time.time(), {}
        for q in rows[:n]:
            if o.get("app"):                       # exactly the function students' questions go through
                from . import solver
                for attempt in range(3):                     # a model that did not answer is not a wrong answer: retry, then set the question aside
                    d = await solver.decide(q["stem"], q["options"], q["id"], model)
                    if not d["failed"]:
                        break
                    await asyncio.sleep(4)
                if d["failed"]:
                    store.x("UPDATE eval_runs SET skipped=skipped+1 WHERE id=?", (rid,))
                    if store.q("SELECT skipped, done FROM eval_runs WHERE id=?", (rid,))[0]["skipped"] >= 8:
                        raise RuntimeError("Too many questions could not be answered. Is Ollama running, or was the computer asleep? The result so far is not reliable.")
                    continue
                got = d["answer"]
                ok = 1 if got == q["answer"] else 0
                sub = q.get("subject") or "Other"; row = by.setdefault(sub, [0, 0]); row[0] += 1; row[1] += ok
                store.x("UPDATE eval_runs SET done=done+1, correct=correct+?, secs=?, detail=? WHERE id=?", (ok, time.time() - t0, json.dumps(by), rid))
                continue
            ref = ""
            if o["refs"]:
                refs = bank.references(q["stem"] + " " + " ".join(t for _, t in q["options"]), n=o["refs"] + (6 if o["strict"] else 0), exclude=q["id"])
                if o["strict"]:
                    refs = [r for r in refs if not _near(q["stem"], _stem_of(r["text"]))]
                ref = bank.block(refs[:o["refs"]], "\nTrusted reference facts (solved questions with explanations). Use them if they apply:")
            prompt = ("Answer this medical entrance exam question. Choose the single best option.\n\n" + f"{q['stem']}\n" + "\n".join(f"{k}. {t}" for k, t in q["options"]) + ref)
            got = await _answer(model, prompt, o)
            ok = 1 if got == q["answer"] else 0
            sub = q.get("subject") or "Other"; row = by.setdefault(sub, [0, 0]); row[0] += 1; row[1] += ok
            store.x("UPDATE eval_runs SET done=done+1, correct=correct+?, secs=?, detail=? WHERE id=?", (ok, time.time() - t0, json.dumps(by), rid))
        store.x("UPDATE eval_runs SET finished=? WHERE id=?", (time.time(), rid))
    except Exception as e:
        store.x("UPDATE eval_runs SET error=?, finished=? WHERE id=?", (f"{e.__class__.__name__}: {e}"[:200], time.time(), rid))


# ---- tuning
TUNE = {
    "verified_only": ("bool", "Students are answered only from verified material", None),
    "ai_fallback": ("bool", "When verified material does not cover a board, drawing, essay or practice request: let the AI answer from general knowledge with a warning (off = say it is not covered and send it to the faculty)", None),
    "reason_ctx": ("int", "Reasoning context window (tokens)", (2048, 32768)),
    "fast_ctx": ("int", "Chat and vision context window (tokens)", (2048, 16384)),
    "auto_reflect_minutes": ("int", "Minutes idle before the tutor consolidates its memory (0 = never)", (0, 240)),
    "min_sim": ("float", "How closely a source must match a topic to be used for drafting (higher = stricter)", (0.3, 0.8)),
}
sources.MIN_SIM = float(CFG.get("min_sim", sources.MIN_SIM))


def tuning() -> dict:
    cur = {"verified_only": bool(CFG.get("verified_only", True)), "ai_fallback": bool(CFG.get("ai_fallback", True)), "reason_ctx": int(CFG["reason_ctx"]), "fast_ctx": int(CFG["fast_ctx"]),
           "auto_reflect_minutes": int(CFG["auto_reflect_minutes"]), "min_sim": float(sources.MIN_SIM)}
    return {"values": cur, "spec": {k: {"type": t, "label": l, "range": r} for k, (t, l, r) in TUNE.items()}, "finetune": finetune_stats()}


def set_tuning(vals: dict) -> dict:
    patch = {}
    for k, v in vals.items():
        if k not in TUNE:
            raise ValueError(f"Unknown setting {k}.")
        t, _, rng = TUNE[k]
        v = bool(v) if t == "bool" else int(v) if t == "int" else float(v)
        if rng and not rng[0] <= v <= rng[1]:
            raise ValueError(f"{k} must be between {rng[0]} and {rng[1]}.")
        patch[k] = v
    _save(patch)
    from . import mind
    if "verified_only" in patch:
        mind.STRICT = patch["verified_only"]
    if "min_sim" in patch:
        sources.MIN_SIM = patch["min_sim"]
    return tuning()


# ---- fine-tuning data (style, not facts: see tools/FINETUNE.md)
def finetune_stats() -> dict:
    r = sources.review()
    out = ROOT / "finetune"
    have = {n: sum(1 for _ in open(out / n)) for n in ("train.jsonl", "valid.jsonl") if (out / n).exists()}
    return {"examples": r["finetune_examples"], "by_type": r["export"], "bank_examples": r["bank_examples"], "files": have,
            "exported": max([(out / n).stat().st_mtime for n in have], default=0), "ready": r["finetune_examples"] >= 300}


def export_finetune() -> dict:
    spec = importlib.util.spec_from_file_location("make_finetune_data", ROOT / "tools" / "make_finetune_data.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    buf = io.StringIO()
    with redirect_stdout(buf):
        mod.main()
    return {"message": buf.getvalue().strip(), **finetune_stats()}


# ---- the overview
def overview() -> dict:
    mods = modules.listing(published_only=False)
    pub = [m for m in mods if m["status"] == "published"]
    drafts = [m for m in mods if m["status"] != "published" and m.get("n")]
    rv = sources.review()
    src = store.q("SELECT COUNT(*) n, SUM(verified) v, SUM(trained) t FROM sources")[0]
    mn = store.q("SELECT status, COUNT(*) n FROM mnemonics GROUP BY status")
    q = bank.counts()
    dem = validated.demand(8)
    return {
        "kpi": {"published": len(pub), "reviewed": rv["reviewed_modules"], "drafts": len(drafts), "sources": src["n"] or 0, "sources_verified": int(src["v"] or 0),
                "pyq_ready": q.get("total", 0), "pyq_exam": q.get("exam", 0), "mnemonics": sum(r["n"] for r in mn if r["status"] == "published"),
                "mnemonic_drafts": sum(r["n"] for r in mn if r["status"] != "published"), "images": library.summary()["total"], "memories": rv["memories"], "verified_memories": rv["verified_memories"]},
        "attention": {"unreviewed_published": len(pub) - rv["reviewed_modules"], "drafts": len(drafts), "unverified_sources": (src["n"] or 0) - int(src["v"] or 0),
                      "unmet_searches": len(dem.get("unmet", []))},
        "demand": dem.get("unmet", [])[:8],
        "recall": learning.status(),
        "finetune": finetune_stats(),
        "evals": runs(3),
    }


# ---- model hub: details, install, remove
_details: dict[str, dict] = {}


async def details(name: str) -> dict:
    if name in _details:
        return _details[name]
    try:
        r = await llm._post("/api/show", {"model": name})
    except llm.LLMError:
        return {}
    d, info = r.get("details", {}), r.get("model_info", {})
    out = {"family": d.get("family", ""), "params": d.get("parameter_size", ""), "quant": d.get("quantization_level", ""),
           "context": next((v for k, v in info.items() if k.endswith(".context_length")), 0), "vision": "clip" in (d.get("families") or []) or any("vision" in k for k in info)}
    _details[name] = out
    return out


pulls: dict[str, dict] = {}
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/\-]{1,100}$")


async def start_pull(name: str) -> dict:
    name = name.strip()
    if not _NAME.match(name):
        raise ValueError("That is not a valid model name. Examples: qwen3:8b, llama3.2:3b, hf.co/user/repo:Q4_K_M")
    if _has(name, {m["name"]: m for m in await _tags()}):
        raise ValueError(f"{name} is already installed.")
    if any(not p.get("done") for p in pulls.values()):
        raise ValueError("One download is already running. Wait for it to finish.")
    pulls[name] = {"status": "starting", "total": 0, "completed": 0, "done": False, "error": ""}
    asyncio.create_task(_pull(name))
    return {"name": name}


async def _pull(name: str) -> None:
    p = pulls[name]
    try:
        async with llm._client.stream("POST", "/api/pull", json={"model": name, "stream": True}, timeout=None) as r:
            if r.status_code != 200:
                raise RuntimeError((await r.aread()).decode(errors="replace")[:200])
            async for line in r.aiter_lines():
                if not line:
                    continue
                j = json.loads(line)
                if j.get("error"):
                    raise RuntimeError(j["error"])
                p.update(status=j.get("status", ""), total=j.get("total", p["total"]) or p["total"], completed=j.get("completed", 0) if j.get("total") else p["completed"])
        p.update(status="installed", done=True)
    except Exception as e:
        p.update(error=f"{e.__class__.__name__}: {e}"[:220], done=True)


async def remove(name: str) -> dict:
    tags = {m["name"]: m for m in await _tags()}
    real = name if name in tags else name + ":latest" if name + ":latest" in tags else ""
    if not real:
        raise ValueError(f"{name} is not installed.")
    used = [lbl for key, lbl, _ in ROLES if (CFG.get(key) or "") and (CFG.get(key) == real or CFG.get(key) + ":latest" == real)]
    if used:
        raise ValueError(f"{real} is in use for {', '.join(used)}. Give those jobs another model first.")
    r = await llm._client.request("DELETE", "/api/delete", json={"model": real}, timeout=30)
    if r.status_code != 200:
        raise ValueError(f"Ollama could not remove it: {r.text[:160]}")
    _details.pop(real, None)
    return await models()


# ---- playground: one prompt to a model, streamed, with its speed
async def play(model: str, system: str, prompt: str, temperature: float, max_tokens: int):
    payload = {"model": model, "messages": ([{"role": "system", "content": system}] if system.strip() else []) + [{"role": "user", "content": prompt}], "stream": True,
               **({"think": False} if "qwen3" in model else {}), "options": {"temperature": clampf(temperature, 0, 1.5), "num_ctx": int(CFG["fast_ctx"]), "num_predict": max(16, min(int(max_tokens), 1500))}}
    t0 = time.time()
    try:
        async with llm._client.stream("POST", "/api/chat", json=payload, timeout=None) as r:
            if r.status_code != 200:
                raise llm.LLMError(f"Ollama error {r.status_code}: {(await r.aread()).decode(errors='replace')[:200]}")
            async for line in r.aiter_lines():
                if not line:
                    continue
                part = json.loads(line)
                tok = part.get("message", {}).get("content", "")
                if tok:
                    yield {"type": "token", "text": tok}
                if part.get("done"):
                    ev, dur = part.get("eval_count", 0), max(1, part.get("eval_duration", 1))
                    yield {"type": "done", "tokens": ev, "tps": round(ev / (dur / 1e9), 1), "secs": round(time.time() - t0, 1), "load": round(part.get("load_duration", 0) / 1e9, 1)}
    except Exception as e:
        if isinstance(e, llm.LLMError):
            raise
        raise llm.LLMError(f"{e.__class__.__name__}: {e}")


def clampf(v, lo, hi):
    return max(lo, min(hi, float(v)))


# ---- the tutor's own model: a base model plus our teaching instructions and settings, built in Ollama
TUTOR_SYSTEM = (
    "You are DocTutorials AI Tutor, a senior medical teacher for Indian MBBS, NEET PG and residency students.\n"
    "Teach simply and in the order a student should learn. Start with the answer in one line, then the key points as short bullets, then one exam tip.\n"
    "Use standard textbook terminology and keep medical terms in English. Give doses, values and criteria only when you are sure of them; "
    "otherwise say you are not sure and name the standard reference to check. Never invent a fact, a drug, a dose or a citation.\n"
    "If the question is not medical education, say so briefly. Never name or describe a real patient; refer to patients by gender and age only."
)


async def create_tutor(name: str, base: str, system: str, temperature: float, top_p: float, ctx: int) -> dict:
    name = name.strip().lower()
    if not re.match(r"^[a-z0-9][a-z0-9._-]{1,40}$", name):
        raise ValueError("Use a short lowercase name such as doctutorials-tutor.")
    if not _has(base, {m["name"]: m for m in await _tags()}):
        raise ValueError(f"The base model {base} is not installed.")
    if not system.strip():
        raise ValueError("Write the teaching instructions.")
    await llm._post("/api/create", {"model": name, "from": base, "system": system.strip(), "stream": False,
                                    "parameters": {"temperature": clampf(temperature, 0, 1.2), "top_p": clampf(top_p, 0.1, 1), "num_ctx": max(2048, min(int(ctx), 32768))}})
    _details.pop(name, None)
    return {"name": name, "models": await models()}


# ---------------------------------------------------------------- which server runs the models (Ollama here, or any OpenAI-style server such as vLLM)
def server() -> dict:
    return {"backend": CFG.get("llm_backend") or "ollama", "url": CFG.get("openai_url") or "", "has_key": bool(CFG.get("openai_key")),
            "embed": bool(CFG.get("openai_embed")), "ollama_url": CFG["ollama_url"],
            "jobs": {k: CFG.get(k) for k in ("reason_model", "answer_model", "medical_model", "fast_model", "vision_model")}}


async def set_server(backend: str, url: str, key: str | None, embed: bool) -> dict:
    """Switch servers only after the new one has answered, so a typing mistake cannot take the tutor down."""
    if backend not in ("ollama", "openai"):
        raise ValueError("Unknown kind of server.")
    if backend == "ollama":
        _save({"llm_backend": "ollama"})
        return {**server(), "models": [], "note": "Using Ollama on this computer."}
    url = (url or "").strip().rstrip("/")
    if not re.match(r"^https?://[^\s/]+", url):
        raise ValueError("Give the server's address, for example http://192.168.1.20:8000/v1")
    key = CFG.get("openai_key", "") if key is None else key.strip()
    try:
        async with httpx.AsyncClient(timeout=8, headers={"Authorization": f"Bearer {key}"} if key else {}) as c:
            r = await c.get(url + "/models")
        r.raise_for_status()
        names = [m["id"] for m in r.json().get("data", [])]
    except Exception as e:
        raise ValueError(f"That server did not answer at {url}/models ({e.__class__.__name__}). Nothing was changed.")
    _save({"llm_backend": "openai", "openai_url": url, "openai_key": key, "openai_embed": bool(embed)})
    missing = sorted({v for v in server()["jobs"].values() if v and v not in names})
    return {**server(), "models": names, "note": ("Connected. " + (f"This server does not serve: {', '.join(missing)}. Give those jobs a model it does serve, in the Models tab." if missing else "Every job's model is served there."))}
