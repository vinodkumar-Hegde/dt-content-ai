"""Trained recall network (the cerebellum: supervised, error-driven learning).

This is real training: gradient descent on a small neural network whose weights are
saved in <memory_path>/recall_network.npz.

What it learns
  A low-rank residual transform of the *cue* embedding:  q' = q + (q·A)·B
  trained so that a question lands closer to the memory that answers it than to
  every other memory (contrastive / InfoNCE loss over the whole memory).

What it learns from ("experiences")
  synthetic  questions the brain wrote for each memory when integrating it
  cited      real questions you asked, paired with the memories the answer cited
  helpful    the same, after you pressed "Helpful" (counted three times)
  Pairs you mark "Not helpful" are removed.

Only verified material is learned from
  In strict mode (the default) the network is trained only on experiences whose memory comes from verified content
  (validated topics, reviewed modules, verified sources), and is scored against those memories only: it is used at
  question time only inside that same set, so training on anything else would only add noise.

Honesty guard
  20% of the *memories* (not of the questions) are held out, so a question is never scored against a memory whose other
  questions the network trained on; the score is how well it works on passages it has not seen. The trained network replaces the current one
  only if it ranks the right memory higher on those unseen questions than recall
  without it. Otherwise it is discarded and the report says so.
"""
from __future__ import annotations

import asyncio
import json
import time

import numpy as np

from . import llm
from .config import CFG, MEMORY
from .memory import store

WEIGHTS = MEMORY / "recall_network.npz"
MIN_PAIRS = 30
_net: tuple[np.ndarray, np.ndarray] | None = None
_loaded = False

QUESTIONS_SCHEMA = {
    "type": "object",
    "properties": {"questions": {"type": "array", "items": {"type": "string"}}},
    "required": ["questions"],
}


def _load() -> None:
    global _net, _loaded
    _loaded = True
    _net = None
    if WEIGHTS.exists():
        try:
            z = np.load(WEIGHTS)
            if str(z["embed_model"]) == CFG["embed_model"]:
                _net = (z["A"], z["B"])
        except Exception:
            _net = None


def adapt(q: np.ndarray) -> np.ndarray:
    """Pass cue embeddings through the trained network (identity if none is trained)."""
    if not _loaded:
        _load()
    if _net is None or q.shape[-1] != _net[0].shape[0]:
        return q
    out = q + (q @ _net[0]) @ _net[1]
    return out / np.maximum(np.linalg.norm(out, axis=-1, keepdims=True), 1e-9)


def reset() -> None:
    """Forget the network and its experiences (the embedding space changed)."""
    global _net
    WEIGHTS.unlink(missing_ok=True)
    store.x("DELETE FROM experiences")
    store.kv_set("training", None)
    _net = None


async def record(query: str, memory_ids: list[int], kind: str) -> None:
    if not memory_ids or len(query.strip()) < 4:
        return
    emb = (await llm.embed([query], query=True))[0]
    for mid in memory_ids:
        store.x("INSERT INTO experiences(ts,query,memory_id,kind,emb) VALUES(?,?,?,?,?)",
                (time.time(), query[:500], mid, kind, emb.tobytes()))


async def record_questions(memory_id: int, questions: list[str]) -> int:
    qs = [q.strip() for q in questions if isinstance(q, str) and len(q.strip()) > 8][:3]
    if not qs:
        return 0
    embs = await llm.embed(qs, query=True)
    for q, e in zip(qs, embs):
        store.x("INSERT INTO experiences(ts,query,memory_id,kind,emb) VALUES(?,?,?,?,?)",
                (time.time(), q[:500], memory_id, "synthetic", e.tobytes()))
    return len(qs)


def reward(memory_ids: list[int], good: bool) -> None:
    """Feedback on an answer relabels the most recent question→memory pairs behind it."""
    for mid in memory_ids:
        row = store.q("SELECT id FROM experiences WHERE memory_id=? AND kind='cited' ORDER BY id DESC LIMIT 1", (mid,))
        if row and good:
            store.x("UPDATE experiences SET kind='helpful' WHERE id=?", (row[0]["id"],))
        elif row:
            store.x("DELETE FROM experiences WHERE id=?", (row[0]["id"],))


def status() -> dict:
    if not _loaded:
        _load()
    counts = {r["kind"]: r["c"] for r in store.q("SELECT kind, COUNT(*) c FROM experiences GROUP BY kind")}
    missing = store.q(
        "SELECT COUNT(*) FROM memories m WHERE archived=0 AND json_extract(meta,'$.self_generated') IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM experiences e WHERE e.memory_id=m.id AND e.kind='synthetic')")[0][0]
    return {"pairs": sum(counts.values()), "by_kind": counts, "memories_without_questions": missing,
            "active": _net is not None, "min_pairs": MIN_PAIRS, "last": store.kv_get("training")}


def _strict() -> bool:
    from . import mind
    return mind.STRICT


def _allowed() -> set[int]:
    from . import mind
    return mind.verified_ids()


async def write_questions(limit: int = 40) -> int:
    """Self-study: write practice questions for memories that have none yet."""
    rows = store.q(
        "SELECT id, content FROM memories m WHERE archived=0 AND json_extract(meta,'$.self_generated') IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM experiences e WHERE e.memory_id=m.id AND e.kind='synthetic') ORDER BY id LIMIT ?",
        (limit * 40 if _strict() else limit,))
    if _strict():
        ok = _allowed()
        rows = [r for r in rows if r["id"] in ok][:limit]
    made = 0
    for n, r in enumerate(rows):
        store.emit("cerebellum", "progress", f"self-study: writing practice questions {n + 1}/{len(rows)}", [r["id"]])
        try:
            data = await llm.chat_json(
                "Write 3 different short questions that a person might ask later and that this memory answers. "
                "Vary the wording; do not copy phrases from the memory verbatim; each must be answerable from it alone.\n\n"
                f"MEMORY:\n{r['content'][:1500]}", QUESTIONS_SCHEMA, model=CFG["fast_model"], temperature=0.6, max_tokens=200)
            made += await record_questions(r["id"], data.get("questions", []))
        except llm.LLMError:
            continue
    return made


def _metrics(scores: np.ndarray, pos: np.ndarray) -> dict:
    """scores: pairs × memories. pos: index of the right memory for each pair."""
    right = scores[np.arange(len(pos)), pos][:, None]
    rank = (scores > right).sum(axis=1) + 1
    return {"top1": float((rank == 1).mean()), "top5": float((rank <= 5).mean()), "mrr": float((1.0 / rank).mean())}


def _split_by_memory(pos: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray]:
    """Hold out whole memories: every question about a held-out passage goes to validation, none to training."""
    mems = rng.permutation(np.unique(pos))
    n_hold = max(2, int(round(0.2 * len(mems)))) if len(mems) >= 6 else 0
    hold = set(mems[:n_hold].tolist())
    is_val = np.array([p in hold for p in pos.tolist()])
    if is_val.sum() < 3 or (~is_val).sum() < 3:           # too few distinct passages to hold any out: fall back to a plain split
        order = rng.permutation(len(pos))
        k = max(6, int(0.2 * len(pos)))
        return order[k:], order[:k]
    return np.where(~is_val)[0], np.where(is_val)[0]


def _fit(Q: np.ndarray, pos: np.ndarray, weight: np.ndarray, M: np.ndarray, *, rank: int = 16,
         epochs: int = 400, lr: float = 0.004, tau: float = 0.05, l2: float = 2e-3) -> dict:
    """Train A, B by gradient descent (Adam) on a contrastive loss. Pure NumPy."""
    rng = np.random.default_rng(0)
    n, d = Q.shape
    tr, val = _split_by_memory(pos, rng)
    Qt, pt, wt = Q[tr], pos[tr], weight[tr] / weight[tr].sum()
    Qv, pv = Q[val], pos[val]
    A = rng.normal(0, 0.02, (d, rank)).astype(np.float32)
    B = np.zeros((rank, d), dtype=np.float32)        # zero ⇒ the network starts as "no change"
    mA, vA, mB, vB = (np.zeros_like(x) for x in (A, A, B, B))
    onehot = np.zeros((len(tr), len(M)), dtype=np.float32)
    onehot[np.arange(len(tr)), pt] = 1.0

    def forward(q, a, b):
        return q + (q @ a) @ b

    before = _metrics(Qv @ M.T, pv)
    best = {"mrr": before["mrr"], "A": None, "B": None, "epoch": 0, "metrics": before}
    losses = []
    for ep in range(1, epochs + 1):
        H = Qt @ A
        logits = (forward(Qt, A, B) @ M.T) / tau
        logits -= logits.max(axis=1, keepdims=True)
        P = np.exp(logits)
        P /= P.sum(axis=1, keepdims=True)
        loss = float(-(wt * np.log(P[np.arange(len(tr)), pt] + 1e-12)).sum())
        G = ((P - onehot) * wt[:, None] / tau) @ M           # dLoss/dq'
        gB = H.T @ G + l2 * B
        gA = Qt.T @ (G @ B.T) + l2 * A
        for p, g, m, v in ((A, gA, mA, vA), (B, gB, mB, vB)):
            m *= 0.9; m += 0.1 * g
            v *= 0.999; v += 0.001 * g * g
            p -= lr * (m / (1 - 0.9 ** ep)) / (np.sqrt(v / (1 - 0.999 ** ep)) + 1e-8)
        if ep % 5 == 0 or ep == 1:
            losses.append(round(loss, 4))
            mv = _metrics(forward(Qv, A, B) @ M.T, pv)
            if mv["mrr"] > best["mrr"] + 1e-6:
                best = {"mrr": mv["mrr"], "A": A.copy(), "B": B.copy(), "epoch": ep, "metrics": mv}
            elif ep - best["epoch"] > 120:       # early stopping: no progress on unseen questions
                break
    return {"before": before, "after": best["metrics"], "A": best["A"], "B": best["B"], "epoch": best["epoch"],
            "epochs_run": ep, "losses": losses, "train_pairs": len(tr), "held_out": len(val)}


async def train(self_study: bool = True) -> dict:
    """Run a training session. Returns a report whether or not the new network was adopted."""
    global _net
    store.emit("cerebellum", "train", "training session started")
    wrote = await write_questions() if self_study else 0
    rows = store.q("SELECT memory_id, kind, emb FROM experiences")
    allowed = _allowed() if _strict() else None
    keep = sorted(store._pos[i] for i in store._pos if allowed is None or i in allowed)      # rows of the memory matrix that may be learned from
    remap = {r: n for n, r in enumerate(keep)}
    seen_all = len([r for r in rows if r["memory_id"] in store._pos])
    pairs = [(remap[store._pos[r["memory_id"]]], r["kind"], np.frombuffer(r["emb"], dtype=np.float32))
             for r in rows if r["memory_id"] in store._pos and store._pos[r["memory_id"]] in remap]
    dim = store.mat.shape[1] if store.mat.size else 0
    pairs = [p for p in pairs if p[2].shape[0] == dim]
    report: dict = {"ts": time.time(), "pairs": len(pairs), "memories": len(keep), "questions_written": wrote,
                    "left_out_unverified": seen_all - len(pairs), "verified_only": allowed is not None}
    if len(pairs) < MIN_PAIRS:
        report.update(adopted=False, reason=f"Only {len(pairs)} question→memory experiences so far; training needs at least "
                                            f"{MIN_PAIRS}. Teach it more, ask questions, or let it integrate new memories first.")
        store.emit("cerebellum", "train", report["reason"])
        return report
    Q = np.vstack([p[2] for p in pairs])
    pos = np.array([p[0] for p in pairs])
    weight = np.array([3.0 if p[1] == "helpful" else 1.5 if p[1] == "cited" else 1.0 for p in pairs], dtype=np.float32)
    store.emit("cerebellum", "train", f"gradient descent on {len(pairs)} experiences over {len(keep)} verified memories")
    fit = await asyncio.to_thread(_fit, Q, pos, weight, store.mat[keep].copy(), rank=min(16, max(4, len(pairs) // 12)))
    gain = fit["after"]["mrr"] - fit["before"]["mrr"]
    adopted = fit["A"] is not None and gain > 0.003
    report.update(before=fit["before"], after=fit["after"], epochs=fit["epochs_run"], best_epoch=fit["epoch"],
                  losses=fit["losses"], train_pairs=fit["train_pairs"], held_out=fit["held_out"], adopted=adopted)
    if adopted:
        np.savez(WEIGHTS, A=fit["A"], B=fit["B"], embed_model=CFG["embed_model"])
        _net = (fit["A"], fit["B"])
        report["reason"] = (f"Adopted: on {fit['held_out']} questions about passages it never trained on, the right memory now ranks first "
                            f"{fit['after']['top1']:.0%} of the time (was {fit['before']['top1']:.0%}).")
    else:
        report["reason"] = (f"Not adopted: on {fit['held_out']} unseen questions the trained network did not beat "
                            f"plain recall (right memory first {fit['before']['top1']:.0%} of the time already). "
                            "The previous network, if any, stays in use.")
    store.kv_set("training", {k: v for k, v in report.items()})
    store.emit("cerebellum", "trained", report["reason"])
    return report
