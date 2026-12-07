"""Thin async client for the model server.

Two kinds of server are supported, chosen by "llm_backend" in the config:
  "ollama"  (default) Ollama's own API.
  "openai"  any server that speaks the OpenAI chat API: vLLM, llama.cpp server, LM Studio, or Ollama's own /v1.
Everything else in the app calls chat / chat_json / chat_stream / embed and does not know which one is behind them.
"""
from __future__ import annotations

import asyncio
import base64
import json
from typing import AsyncIterator

import httpx
import numpy as np

from .config import CFG

_client = httpx.AsyncClient(base_url=CFG["ollama_url"], timeout=httpx.Timeout(600, connect=5))

KEEP_ALIVE = "2h"
_oa_clients: dict[str, httpx.AsyncClient] = {}


def _oa() -> bool:
    return CFG.get("llm_backend") == "openai" and bool(CFG.get("openai_url"))


def _oa_client() -> httpx.AsyncClient:
    url = str(CFG["openai_url"]).rstrip("/")
    if url not in _oa_clients:
        key = CFG.get("openai_key") or ""
        _oa_clients[url] = httpx.AsyncClient(base_url=url, timeout=httpx.Timeout(600, connect=5), headers={"Authorization": f"Bearer {key}"} if key else {})
    return _oa_clients[url]


def _oa_messages(prompt, system, images, history) -> list[dict]:
    msgs: list[dict] = [{"role": "system", "content": system}] if system else []
    msgs.extend(history or [])
    if images:
        parts: list[dict] = [{"type": "text", "text": prompt}]
        parts += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(i).decode()}} for i in images]
        msgs.append({"role": "user", "content": parts})
    else:
        msgs.append({"role": "user", "content": prompt})
    return msgs


def _oa_payload(model, msgs, temperature, max_tokens, **extra) -> dict:
    name = model or CFG["reason_model"]
    p = {"model": name, "messages": msgs, "temperature": temperature, "max_tokens": max_tokens, **extra}
    if "qwen3" in name.lower():
        p["chat_template_kwargs"] = {"enable_thinking": False}      # vLLM's switch for the same "answer straight away" behaviour
    p.update(CFG.get("openai_extra") or {})                           # server-specific fields, e.g. {"reasoning_effort": "none"} for Ollama's /v1
    return p


async def _oa_post(path: str, payload: dict) -> dict:
    try:
        r = await _oa_client().post(path, json=payload)
    except httpx.HTTPError as e:
        raise LLMError(f"Cannot reach the model server at {CFG['openai_url']} ({e.__class__.__name__}). Is it running?")
    if r.status_code != 200:
        raise LLMError(f"Model server error {r.status_code}: {r.text[:300]}")
    return r.json()


class LLMError(RuntimeError):
    pass


def _ctx(model: str | None) -> int:
    # One fixed context size per model: Ollama reloads a model whenever num_ctx changes,
    # which costs many seconds, so callers do not get to vary it.
    return int(CFG["reason_ctx"] if (model or CFG["reason_model"]) == CFG["reason_model"] else CFG["fast_ctx"])


async def _post(path: str, payload: dict) -> dict:
    try:
        r = await _client.post(path, json=payload)
    except httpx.HTTPError as e:
        raise LLMError(f"Cannot reach Ollama at {CFG['ollama_url']} ({e.__class__.__name__}). Is it running?")
    if r.status_code != 200:
        raise LLMError(f"Ollama error {r.status_code}: {r.text[:300]}")
    return r.json()


async def warm_up() -> None:
    """Load the everyday models into RAM at startup so the first question is not slow."""
    try:
        await embed(["warm up"])
        await chat("Reply with: ok", model=CFG["answer_model"], max_tokens=2)
    except LLMError:
        pass


async def health() -> dict:
    if _oa():
        try:
            r = await _oa_client().get("/models", timeout=4)
            names = [m["id"] for m in r.json().get("data", [])]
        except Exception:
            return {"ok": False, "models": [], "missing": []}
        wanted = {CFG[k] for k in ("reason_model", "answer_model", "fast_model", "vision_model")}
        return {"ok": True, "models": names, "missing": sorted(m for m in wanted if m not in names)}
    try:
        r = await _client.get("/api/tags", timeout=4)
        names = [m["name"] for m in r.json().get("models", [])]
    except Exception:
        return {"ok": False, "models": [], "missing": []}
    def has(model: str) -> bool:
        return any(n == model or n.split(":")[0] == model for n in names)
    wanted = {CFG[k] for k in ("reason_model", "answer_model", "fast_model", "vision_model", "embed_model")}
    return {"ok": True, "models": names, "missing": sorted(m for m in wanted if not has(m))}


async def _embed_batch(batch: list[str]) -> dict:
    """Embeddings normally take well under a second. When memory is tight Ollama can leave the request waiting
    behind a large idle model that it will not evict; if that happens, unload the other models and try once more."""
    payload = {"model": CFG["embed_model"], "input": batch, "keep_alive": KEEP_ALIVE}
    try:
        return await asyncio.wait_for(_post("/api/embed", payload), 20)
    except asyncio.TimeoutError:
        pass
    try:
        loaded = [m["name"] for m in (await _client.get("/api/ps", timeout=4)).json().get("models", [])]
    except Exception:
        loaded = []
    for name in loaded:
        if name.split(":")[0] != CFG["embed_model"].split(":")[0]:
            try:
                await _client.post("/api/generate", json={"model": name, "keep_alive": 0}, timeout=30)
            except httpx.HTTPError:
                pass
    try:
        return await asyncio.wait_for(_post("/api/embed", payload), 90)
    except asyncio.TimeoutError:
        raise LLMError("The embedding model did not answer. Ollama may be out of memory; close other apps or restart Ollama.")


async def embed(texts: list[str], query: bool = False) -> np.ndarray:
    """Return unit-length embeddings, one row per text."""
    # nomic-embed-text is trained with task prefixes; they noticeably improve recall.
    prefix = ""
    if "nomic" in CFG["embed_model"]:
        prefix = "search_query: " if query else "search_document: "
    out: list[list[float]] = []
    for i in range(0, len(texts), 32):
        batch = [prefix + t[:6000] for t in texts[i : i + 32]]
        if _oa() and CFG.get("openai_embed"):            # only when the other server also serves the embedding model; otherwise embeddings stay on Ollama
            data = await _oa_post("/embeddings", {"model": CFG["embed_model"], "input": batch})
            out.extend(d["embedding"] for d in sorted(data["data"], key=lambda d: d.get("index", 0)))
            continue
        data = await _embed_batch(batch)
        out.extend(data["embeddings"])
    m = np.asarray(out, dtype=np.float32)
    norms = np.linalg.norm(m, axis=1, keepdims=True)
    return m / np.maximum(norms, 1e-9)


def _messages(prompt: str, system: str | None, images: list[bytes] | None, history: list[dict] | None):
    msgs: list[dict] = []
    if system:
        msgs.append({"role": "system", "content": system})
    msgs.extend(history or [])
    user: dict = {"role": "user", "content": prompt}
    if images:
        user["images"] = [base64.b64encode(i).decode() for i in images]
    msgs.append(user)
    return msgs


async def chat(prompt: str, *, system: str | None = None, model: str | None = None,
               images: list[bytes] | None = None, history: list[dict] | None = None,
               temperature: float = 0.3, max_tokens: int = 1500) -> str:
    if _oa():
        data = await _oa_post("/chat/completions", _oa_payload(model, _oa_messages(prompt, system, images, history), temperature, max_tokens))
        return (data["choices"][0]["message"].get("content") or "").strip()
    data = await _post("/api/chat", {
        "model": model or CFG["reason_model"],
        "messages": _messages(prompt, system, images, history),
        "stream": False,
        **({"think": False} if "qwen3" in (model or "") else {}),
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": temperature, "num_ctx": _ctx(model), "num_predict": max_tokens},
    })
    return data["message"]["content"].strip()


async def chat_json(prompt: str, schema: dict, *, system: str | None = None, model: str | None = None,
                    images: list[bytes] | None = None, temperature: float = 0.1, max_tokens: int = 2000) -> dict:
    """Chat constrained to a JSON schema (structured outputs)."""
    if _oa():
        data = await _oa_post("/chat/completions", _oa_payload(model, _oa_messages(prompt, system, images, None), temperature, max_tokens,
                                                               response_format={"type": "json_schema", "json_schema": {"name": "reply", "schema": schema}}))
        text = data["choices"][0]["message"].get("content") or ""
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            raise LLMError(f"Model returned malformed JSON (likely cut off): {text[:200]}")
    data = await _post("/api/chat", {
        "model": model or CFG["reason_model"],
        "messages": _messages(prompt, system, images, None),
        "stream": False,
        **({"think": False} if "qwen3" in (model or "") else {}),
        "format": schema,
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": temperature, "num_ctx": _ctx(model), "num_predict": max_tokens},
    })
    text = data["message"]["content"]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise LLMError(f"Model returned malformed JSON (likely cut off): {text[:200]}")


async def chat_stream(prompt: str, *, system: str | None = None, model: str | None = None,
                      history: list[dict] | None = None, temperature: float = 0.4, max_tokens: int = 2000) -> AsyncIterator[str]:
    if _oa():
        try:
            async with _oa_client().stream("POST", "/chat/completions", json=_oa_payload(model, _oa_messages(prompt, system, None, history), temperature, max_tokens, stream=True)) as r:
                if r.status_code != 200:
                    body = (await r.aread()).decode(errors="replace")
                    raise LLMError(f"Model server error {r.status_code}: {body[:300]}")
                async for line in r.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    chunk = line[5:].strip()
                    if chunk == "[DONE]":
                        break
                    choices = json.loads(chunk).get("choices") or []
                    tok = (choices[0].get("delta") or {}).get("content") if choices else ""
                    if tok:
                        yield tok
        except httpx.HTTPError as e:
            raise LLMError(f"Lost connection to the model server ({e.__class__.__name__}).")
        return
    payload = {
        "model": model or CFG["reason_model"],
        "messages": _messages(prompt, system, None, history),
        "stream": True,
        **({"think": False} if "qwen3" in (model or "") else {}),      # answer straight away; do not spend minutes thinking before the first line
        "keep_alive": KEEP_ALIVE,
        "options": {"temperature": temperature, "num_ctx": _ctx(model), "num_predict": max_tokens},
    }
    try:
        async with _client.stream("POST", "/api/chat", json=payload) as r:
            if r.status_code != 200:
                body = (await r.aread()).decode(errors="replace")
                raise LLMError(f"Ollama error {r.status_code}: {body[:300]}")
            async for line in r.aiter_lines():
                if not line:
                    continue
                part = json.loads(line)
                tok = part.get("message", {}).get("content", "")
                if tok:
                    yield tok
    except httpx.HTTPError as e:
        raise LLMError(f"Lost connection to Ollama ({e.__class__.__name__}).")
