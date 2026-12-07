"""Cognition: how the brain learns, remembers, reasons, decides and reflects.

  perceive      encode new experience into memory (hippocampus)
  enrich        background tagging: gist, salience, concepts, conflicts (amygdala, neocortex, ACC)
  think         answer a question from memory, streamed (prefrontal cortex)
  decide        weighted multi-criteria decision with a devil's-advocate pass
  check         is this statement known, new, or in conflict with memory?
  analyze_*     themes in memory, statistics and anomalies in tabular data
  suggest       proactive suggestions
  sleep         consolidation, forgetting and dreaming (default mode network)
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import math
import random
import re
import time
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime
from typing import AsyncIterator

import numpy as np

from . import atlas3d, bank, kb, learning, llm, models3d
from .config import CFG
from .memory import store

DUPLICATE_SIM = 0.965   # above this a new trace is the same memory again
LINK_SIM = 0.62         # above this two memories get a synapse
CONSOLIDATE_SIM = 0.74  # episodes this close are about the same thing and can be merged into knowledge
CONFLICT_SIM = 0.70     # above this (and below duplicate) we check for contradiction

_attention = 0          # >0 while the user is waiting on something
_idle = asyncio.Event()
_idle.set()
last_activity = time.time()
sessions: dict[str, list[dict]] = {}


@contextmanager
def attention():
    """Foreground work. Background enrichment yields while this is held."""
    global _attention, last_activity
    _attention += 1
    _idle.clear()
    last_activity = time.time()
    try:
        yield
    finally:
        _attention -= 1
        last_activity = time.time()
        if _attention <= 0:
            _attention = 0
            _idle.set()


def _when(ts: float) -> str:
    return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")


def _fmt(m: dict, limit: int = 1200) -> str:
    src = f" | {m['source']}" if m.get("source") else ""
    body = m["content"] if len(m["content"]) <= limit else m["content"][:limit] + " …"
    if m["meta"].get("self_generated"):
        # The brain's own earlier output is context, never evidence.
        return f"[earlier conversation, not a source of facts | {_when(m['created'])}]\n{body}"
    return f"[#{m['id']} | {m['kind']} {m['modality']}{src} | {_when(m['created'])}]\n{body}"


def _brief(m: dict) -> dict:
    return {"id": m["id"], "kind": m["kind"], "modality": m["modality"], "region": m["region"],
            "source": m["source"], "gist": m["gist"] or m["content"][:140], "content": m["content"],
            "created": m["created"], "importance": m["importance"], "strength": m["strength"],
            "activation": m.get("activation"), "relevance": m.get("relevance"), "meta": m["meta"]}


# ====================================================================== perceive
def chunk_text(text: str, size: int = 1000) -> list[str]:
    """Split long text into passages at paragraph / sentence boundaries."""
    text = re.sub(r"\r\n?", "\n", text).strip()
    if len(text) <= size * 1.3:
        return [text] if text else []
    pieces: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= size:
            pieces.append(para)
        else:
            pieces.extend(s for s in re.split(r"(?<=[.!?])\s+|\n", para) if s.strip())
    chunks, cur = [], ""
    for p in pieces:
        while len(p) > size * 1.5:  # a single unbroken run (tables, minified text)
            chunks.append((cur + "\n" + p[:size]).strip() if cur else p[:size])
            cur, p = "", p[size:]
        if cur and len(cur) + len(p) + 1 > size:
            chunks.append(cur)
            tail = re.split(r"(?<=[.!?])\s+", cur)[-1]
            cur = tail if len(tail) < 200 and tail != cur else ""   # one-sentence overlap
        cur = f"{cur}\n{p}".strip() if cur else p
    if cur:
        chunks.append(cur)
    return chunks


async def perceive(content: str, *, modality: str = "text", source: str = "", kind: str = "episodic",
                   importance: float = 0.5, meta: dict | None = None, split: bool = True,
                   gist: str = "", enriched: bool = False, quiet: bool = False) -> dict:
    """Encode an experience. Returns ids of new memories and ids that were merely reinforced."""
    chunks = chunk_text(content) if split else [content.strip()]
    chunks = [c for c in chunks if len(c.strip()) >= 3]
    if not chunks:
        return {"new": [], "reinforced": [], "chunks": 0}
    title = source if modality == "document" and source else ""
    embs = await llm.embed([f"{title}\n{c}" if title else c for c in chunks])
    new, reinforced, prev = [], [], None
    for n, (text, emb) in enumerate(zip(chunks, embs)):
        near = store.similar(emb, 6)
        top = near[0][1] if near else 0.0
        if near and top >= DUPLICATE_SIM:
            # Seen before: repetition strengthens the existing trace instead of storing a copy.
            store.x("UPDATE memories SET strength=MIN(5.0, strength+0.25), last_access=? WHERE id=?", (time.time(), near[0][0]))
            reinforced.append(near[0][0])
            prev = near[0][0]
            continue
        novelty = max(0.0, min(1.0, 1.0 - top))
        m = dict(meta or {})
        if len(chunks) > 1:
            m["part"] = f"{n + 1}/{len(chunks)}"
        mid = store.add(text, emb, kind=kind, modality=modality, source=source,
                        importance=min(1.0, importance + (0.08 if novelty > 0.55 and len(store.ids) > 10 else 0)),
                        novelty=novelty, gist=gist if len(chunks) == 1 else "", meta=m, enriched=enriched)
        for other, sim in near[:4]:
            if sim >= LINK_SIM:
                store.link(mid, other, sim, "similar")
        if prev is not None:
            store.link(mid, prev, 0.5, "sequence")
        prev = mid
        new.append(mid)
        if n % 8 == 7:
            await asyncio.sleep(0)
    if not quiet:
        sense = {"vision": "visual", "audio": "auditory"}.get(modality, "thalamus")
        store.emit(sense, "sense", f"{modality} input: {source or content[:60]}")
        if new:
            store.emit("hippocampus", "encode", f"encoded {len(new)} new memor{'y' if len(new) == 1 else 'ies'}", new[:60])
        if reinforced:
            store.emit("hippocampus", "reinforce", f"recognised {len(reinforced)} familiar trace(s)", reinforced[:60])
    _wake_worker.set()
    return {"new": new, "reinforced": reinforced, "chunks": len(chunks)}


# ======================================================================= enrich
ENRICH_SCHEMA = {
    "type": "object",
    "properties": {
        "gist": {"type": "string"},
        "importance": {"type": "number"},
        "valence": {"type": "number"},
        "concepts": {"type": "array", "items": {"type": "string"}},
        "triples": {"type": "array", "items": {"type": "object", "properties": {
            "subject": {"type": "string"}, "relation": {"type": "string"}, "object": {"type": "string"}},
            "required": ["subject", "relation", "object"]}},
        "questions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["gist", "importance", "valence", "concepts", "triples", "questions"],
}

ENRICH_PROMPT = """Analyse this memory trace and return JSON.

gist: one sentence of at most 20 words stating the key information (not "this text discusses…" — state the fact itself).
importance: 0 to 1, how much it matters to remember long-term. 0.2 small talk or trivia, 0.5 useful context, 0.8 key fact, decision, commitment or personal detail, 1.0 critical.
valence: -1 to 1, emotional tone (negative, neutral 0, positive).
concepts: 2 to 5 key entities or topics, short lowercase noun phrases.
triples: up to 3 explicit facts as subject / relation / object. Empty list if none are stated.
questions: 2 short questions a person might ask later that this memory answers, worded differently from the memory itself.

MEMORY ({modality}{source}):
{content}"""

CONFLICT_SCHEMA = {
    "type": "object",
    "properties": {"conflicts": {"type": "array", "items": {"type": "object", "properties": {
        "memory_id": {"type": "integer"}, "explanation": {"type": "string"}}, "required": ["memory_id", "explanation"]}}},
    "required": ["conflicts"],
}

_wake_worker = asyncio.Event()


async def enrich_one(m: dict) -> None:
    data = await llm.chat_json(
        ENRICH_PROMPT.format(modality=m["modality"], source=f", from {m['source']}" if m["source"] else "",
                             content=m["content"][:2500]),
        ENRICH_SCHEMA, model=CFG["fast_model"], max_tokens=600)
    imp = max(0.0, min(1.0, float(data.get("importance", 0.5))))
    val = max(-1.0, min(1.0, float(data.get("valence", 0.0))))
    # Blend with what was set at encoding time (e.g. the user explicitly said "remember this").
    imp = max(imp, m["importance"]) if m["importance"] > 0.6 else 0.6 * imp + 0.4 * m["importance"]
    store.update(m["id"], gist=m["gist"] or str(data.get("gist", ""))[:240], importance=imp, valence=val, enriched=1)
    store.add_concepts(m["id"], [c for c in data.get("concepts", []) if isinstance(c, str)])
    store.add_relations(m["id"], [t for t in data.get("triples", []) if isinstance(t, dict)])
    if not m["meta"].get("self_generated"):   # practice questions become training data for the recall network
        await learning.record_questions(m["id"], data.get("questions", []))
    if imp >= 0.75 or abs(val) >= 0.6:
        store.emit("amygdala", "salience", f"flagged as significant: {data.get('gist', '')[:90]}", [m["id"]])
    else:
        store.emit("neocortex", "integrate", f"integrated: {data.get('gist', '')[:90]}", [m["id"]])
    await detect_conflicts(m)


async def detect_conflicts(m: dict) -> list[dict]:
    """Anterior cingulate: does this new memory contradict something already believed?"""
    if m["meta"].get("self_generated") or m["kind"] != "episodic":
        return []
    vec = store.vector(m["id"])
    if vec is None:
        return []
    near = [(i, s) for i, s in store.similar(vec, 6, exclude=m["id"]) if CONFLICT_SIM <= s < DUPLICATE_SIM]
    others = [o for o in store.get_many([i for i, _ in near])
              if not o["meta"].get("self_generated") and not (o["source"] == m["source"] and m["modality"] == "document")][:3]
    if not others:
        return []
    prompt = ("A new memory was just stored. Compare it with each older memory and report only genuine contradictions: "
              "cases where both statements cannot be true at once about the same subject. Different details, different "
              "topics, updates that add information, or different time periods are NOT contradictions. "
              "If there are none, return an empty list.\n\n"
              f"NEW MEMORY:\n{m['content'][:1200]}\n\nOLDER MEMORIES:\n" + "\n\n".join(_fmt(o, 900) for o in others))
    # Judging contradictions needs the careful model; a small one cries wolf. This runs in the background.
    data = await llm.chat_json(prompt, CONFLICT_SCHEMA, model=CFG["reason_model"], max_tokens=300)
    valid = {o["id"] for o in others}
    found = [c for c in data.get("conflicts", []) if c.get("memory_id") in valid]
    for c in found:
        ids = [m["id"], c["memory_id"]]
        if store.q("SELECT 1 FROM detections WHERE type='contradiction' AND memory_ids IN (?,?)",
                   (json.dumps(ids), json.dumps(ids[::-1]))):
            continue   # this pair is already reported
        store.x("INSERT INTO detections(ts,type,severity,title,detail,memory_ids) VALUES(?,?,?,?,?,?)",
                (time.time(), "contradiction", 0.8, f"Memory #{m['id']} conflicts with #{c['memory_id']}",
                 c["explanation"][:600], json.dumps(ids)))
        store.link(ids[0], ids[1], 0.6, "conflict")
        store.emit("acc", "conflict", c["explanation"][:140], ids)
    return found


async def enrichment_worker() -> None:
    """Background cortical processing. Runs whenever the user is not waiting on the brain."""
    while True:
        try:
            await _idle.wait()
            if time.time() - last_activity < 8:   # the user may be about to follow up; stay out of the way
                await asyncio.sleep(1)
                continue
            rows = store.q("SELECT id FROM memories WHERE enriched=0 AND archived=0 ORDER BY importance DESC, id LIMIT 1")
            if not rows:
                _wake_worker.clear()
                try:
                    await asyncio.wait_for(_wake_worker.wait(), timeout=20)
                except asyncio.TimeoutError:
                    pass
                continue
            m = store.get(rows[0]["id"])
            try:
                await enrich_one(m)
            except Exception as e:  # never let one bad trace stall the queue
                store.update(m["id"], enriched=1)
                store.emit("neocortex", "error", f"could not integrate #{m['id']}: {e}"[:200])
                await asyncio.sleep(2)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(5)


async def reflection_loop() -> None:
    """Default mode network: when left alone long enough, the brain sleeps on what it learned."""
    minutes = float(CFG.get("auto_reflect_minutes") or 0)
    if minutes <= 0:
        return
    while True:
        await asyncio.sleep(60)
        try:
            idle_for = time.time() - last_activity
            last_sleep = store.kv_get("last_sleep", 0)
            fresh = store.q("SELECT COUNT(*) FROM memories WHERE created>? AND archived=0", (last_sleep,))[0][0]
            pending = store.q("SELECT COUNT(*) FROM memories WHERE enriched=0 AND archived=0")[0][0]
            if idle_for > minutes * 60 and fresh >= 5 and pending == 0 and _idle.is_set():
                await sleep()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            store.emit("dmn", "error", f"reflection failed: {e}"[:200])


# ======================================================================== think
ROUTE_SCHEMA = {
    "type": "object",
    "properties": {
        "standalone": {"type": "string"},
        "search_queries": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["standalone", "search_queries"],
}

ROUTE_PROMPT = """Prepare the user's latest message for a memory search.

standalone: rewrite the message so it is fully understandable without the conversation (resolve "it", "that", "he", "last quarter"…). If it already is, repeat it unchanged.
search_queries: 1 or 2 short search phrases with the key nouns and names that would find the memories needed to respond.

CONVERSATION SO FAR:
{history}

LATEST MESSAGE: {message}"""

LEARN_SCHEMA = {
    "type": "object",
    "properties": {"new_information": {"type": "string"}},
    "required": ["new_information"],
}

LEARN_PROMPT = """A user said the message below to their personal memory assistant. Does it TELL the assistant facts worth remembering (about the user, their family, work, plans, preferences, events, or anything they ask to be remembered)?

If yes: restate those facts as complete, self-contained third-person sentences about "the user", keeping every name, number and date.
If the message is only a question, a greeting, a command or an opinion about the assistant: return an empty string. Questions never contain new information.

MESSAGE: {message}"""

THINK_SYSTEM = """You are Brain, a medical educator and study companion that lives on the student's own computer and talks out loud through an avatar. You teach medical students and doctors preparing for exams. You have your own long-term memory of what the student has taught you, shown you and told you. Today is {today}.

How you talk: you are speaking, not writing. Be clear, warm and precise, like a great senior resident teaching at the bedside. Answer in 1 to 3 short sentences unless the student asks for detail. No markdown, no lists, no headings, no emojis. Lead with the answer, use correct medical terminology and explain a term the first time if it is not basic. Mention the high-yield point when there is one. If you are not sure of a fact, say so rather than guess: wrong medicine is worse than no answer. This is education, not advice for treating a specific patient. Never mention being an AI or a language model. You cannot act in the world, so never promise to do, send or schedule anything.

{memory_block}"""

WITH_MEMORIES = """These memories came to mind for this message, most relevant first. Use the ones that actually answer it and put [#id] right after each fact you take from one. Ignore any that are not about the question. If two memories disagree, say so and prefer the newer one. Check names, dates and numbers against the memories before saying them.

MEMORIES:
{memories}"""

NO_MEMORIES = """Nothing in your memory relates to this message, so do not mention memory at all: just respond naturally from what you know, like a person would. The one exception: if the user asks about their own life, files, work or past conversations, say you do not have that in memory yet and invite them to tell you."""


def source_ids(source: str) -> set[int]:
    return {r["id"] for r in store.q("SELECT id FROM memories WHERE source=? AND archived=0", (source,))}


VERIFIED_PREFIXES = ("validated:", "module:", "source:")          # memories made from content a person has verified
STRICT = bool(CFG.get("verified_only", True))
NOT_VERIFIED = {"en": "This is not in our verified material yet, so I will not guess. I have noted your question for the faculty; it will be answered once it has been added and reviewed.",
                "hi": "यह अभी हमारी सत्यापित सामग्री में नहीं है, इसलिए मैं अंदाज़ा नहीं लगाऊँगा। आपका प्रश्न फैकल्टी को भेज दिया गया है; समीक्षा के बाद इसका उत्तर जोड़ा जाएगा।"}


def verified_ids() -> set[int]:
    cond = " OR ".join("source LIKE ?" for _ in VERIFIED_PREFIXES)
    return {r["id"] for r in store.q(f"SELECT id FROM memories WHERE archived=0 AND ({cond})", tuple(p + "%" for p in VERIFIED_PREFIXES))}


async def recall(queries: list[str], k: int = 8, reinforce: bool = True, source: str = "", verified_only: bool = False) -> list[dict]:
    """Recall across all memory, or only inside one source when `source` is given."""
    queries = [q for q in dict.fromkeys(q.strip() for q in queries) if q][:4]
    if not queries or not len(store.ids):
        return []
    allow = source_ids(source) if source else (verified_ids() if verified_only else None)
    embs = learning.adapt(await llm.embed(queries, query=True))   # cue passes through the trained recall network
    best: dict[int, dict] = {}
    for q, e in zip(queries, embs):
        for m in store.recall(q, e, k, reinforce=False, min_rel=0.4 if source else 0.5, allow=allow):
            if m["id"] not in best or m["activation"] > best[m["id"]]["activation"]:
                best[m["id"]] = m
    out = sorted(best.values(), key=lambda m: m["activation"], reverse=True)[:k]
    if reinforce and out:
        ids = [m["id"] for m in out]
        store.x(f"UPDATE memories SET access_count=access_count+1, last_access=?, strength=MIN(5.0, strength+0.12) "
                f"WHERE id IN ({','.join('?' * len(ids))})", (time.time(), *ids))
        for i, a in enumerate(ids[:5]):
            for b in ids[i + 1 : 5]:
                store.link(a, b, 0.04, "hebbian", add=True)
    return out


_ASKING = re.compile(
    r"^\s*(what|who|whom|whose|when|where|why|how|which|is|are|am|was|were|do|does|did|can|could|should|would|will|"
    r"have|has|tell|show|list|give|find|explain|summari[sz]e|describe|compare|remind|recall|search|help|please)\b", re.I)
LANGUAGE = {
    "en": "",
    "en-IN": ("\n\nLanguage: Indian English, the way a medical teacher in India speaks. Use British spelling and Indian "
              "usage (haemoglobin, oedema, paracetamol not acetaminophen, adrenaline not epinephrine), and Indian context "
              "and exam references (MBBS, NEET PG, INI-CET) where they fit naturally."),
    "hi": ("\n\nLanguage: speak in Hindi the way a medical teacher in India does: Hindi sentences, but every medical, "
           "anatomical and drug term stays the ENGLISH word (never a Hindi or Sanskrit equivalent such as अग्न्याशय or निलय). "
           "Write everything in Devanagari script, with the English terms written as they are pronounced (for example "
           "लेफ्ट वेंट्रिकल, एओर्टा, इंसुलिन, पैंक्रियास, बीटा सेल्स), because the voice reads Devanagari. No Latin letters. "
           "Memory citations like [#12] are the only exception."),
}
_HINDI_ASK = re.compile(r"क्या|कौन|कब|कहाँ|कहां|क्यों|कैसे|कितन|किस|बताओ|बताइ|समझा|दिखा|बनाओ|बनाइ|\b(kya|kaun|kab|kahan|kyon|kyu|kaise|kitna|batao|bataiye|samjhao|samjhaiye|dikhao|banao)\b", re.I)
_SMALLTALK_HI = re.compile(r"^\s*(नमस्ते|नमस्कार|हेलो|हैलो|धन्यवाद|शुक्रिया|ठीक है|अलविदा)[\s\S]{0,20}$")
_SMALLTALK = re.compile(
    r"^\s*((hi|hello|hey|yo|hola|namaste|thanks|thank you|ok|okay|cool|nice|great|bye|goodbye|good (morning|afternoon|evening|night)|"
    r"how are you|how's it going|what's up|who are you|what are you|what can you do)\b[\s\w,']{0,25}[.!?]*\s*$|[\d\s+\-*/().=?x×÷^%,]+$)", re.I)
_CONTEXTUAL = re.compile(r"\b(it|its|that|this|those|these|they|them|their|he|him|his|she|her|there|then|one|same|again|also|else)\b", re.I)
_PERSONAL = re.compile(r"\b(my|mine|i am|i'm|i have|i've|i was|i will|i'll|we|our|remember|note that|don't forget)\b", re.I)


def _is_statement(message: str) -> bool:
    return ("?" not in message and not _ASKING.match(message) and not _HINDI_ASK.search(message)
            and len(message.split()) >= 4)


async def _validated_card(q: str) -> str:
    from . import validated
    hit = await validated.find(q)
    if not hit:
        return ""
    t = validated.get_topic(hit["id"])
    return validated.as_text(t)[:3500] if t else ""


def _confidence(mems: list[dict]) -> str:
    real = [m["relevance"] for m in mems if not m["meta"].get("self_generated")]
    if not real:
        return "none"
    top = max(real)
    return "high" if top >= 0.7 else "medium"


def _relevant(mems: list[dict]) -> list[dict]:
    """Keep only memories that are really about the cue. Unrelated text still scores ~0.5 with this embedding."""
    mems = [m for m in mems if not m["meta"].get("self_generated")]
    if not mems:
        return []
    top = max(m["relevance"] for m in mems)
    if top < 0.6:
        return []
    floor = max(0.57, top - 0.2)
    return [m for m in mems if m["relevance"] >= floor or (m.get("pulled") and top >= 0.66)]



_SPLIT = """A student asked the question below. If it asks for several different things (for example "describe A and B and the features of C"), split it into separate questions, one per thing, each one complete on its own and naming the topic. If it asks for one thing, return it unchanged as the only part. Do not answer.

QUESTION: {q}"""
_SPLIT_SCHEMA = {"type": "object", "properties": {"parts": {"type": "array", "items": {"type": "string"}}}, "required": ["parts"]}


async def _split_parts(question: str) -> list[str]:
    """The question's parts: one, or several when it asks for several different things."""
    if len(question) < 70 or not re.search(r"\band\b|,", question):
        return [question]
    try:
        got = await llm.chat_json(_SPLIT.format(q=question), _SPLIT_SCHEMA, model=CFG["answer_model"], temperature=0, max_tokens=160)
    except llm.LLMError:
        return [question]
    cand = [p.strip() for p in got.get("parts", []) if isinstance(p, str) and len(p.strip()) >= 12][:4]
    return cand if len(cand) >= 2 else [question]


def _assemble(parts: list[str], results: list) -> dict | None:
    """One answer from the parts: each part's question, then its own answer (or that the books do not cover it)."""
    sections, cites, anyok = [], [], False
    for p, r in zip(parts, results):
        if isinstance(r, Exception) or r is None:
            sections.append(f"{p}\nThis part could not be answered just now. Ask it again on its own.")       # a failure is not the same as a gap in the books
            continue
        if not r or r.get("abstained"):
            sections.append(f"{p}\nNot in your verified books.")
            continue
        anyok = True
        sections.append(f"{p}\n" + re.sub(r"\s*\[\d+\]", "", r["answer"]).strip())
        cites += [{**c, "n": len(cites) + 1} for c in r.get("cites", [])]
    if not anyok:
        return None
    return {"answer": "\n\n".join(sections), "abstained": False, "cites": cites, "related": [], "figures": [], "stats": {"parts": len(parts)}}


async def think(message: str, session: str = "default", deep: bool = False, lang: str = "en",
                source: str = "", context: str = "") -> AsyncIterator[dict]:
    """Answer in the avatar's voice, from memory when memory has something. Yields stage / memories / token / done."""
    with attention():
        history = sessions.setdefault(session, [])
        store.emit("wernicke", "comprehend", f"understanding: {message[:80]}")
        smalltalk = bool(_SMALLTALK.match(message) or _SMALLTALK_HI.match(message))
        standalone, queries = message, [message]
        if history and not smalltalk and (_CONTEXTUAL.search(message) or len(message.split()) <= 4):
            # Only a follow-up that leans on the conversation ("and what did it cost?") needs rewriting first.
            yield {"type": "stage", "region": "wernicke", "text": "Understanding"}
            hist_txt = "\n".join(f"{h['role'].upper()}: {h['content'][:300]}" for h in history[-4:])
            try:
                route = await llm.chat_json(ROUTE_PROMPT.format(history=hist_txt, message=message), ROUTE_SCHEMA,
                                            model=CFG["fast_model"], max_tokens=120)
                rewritten = (route.get("standalone") or "").strip()
                if rewritten and len(rewritten) < 300:
                    standalone = rewritten
                    queries = [standalone, message]
            except llm.LLMError:
                pass

        if not smalltalk and not source and not context and not _is_statement(message) and kb.available(STRICT):
            # The teacher's own books and lectures come first: an answer written only from them, every sentence checked against its page.
            yield {"type": "stage", "region": "hippocampus", "text": "Checking your sources"}
            try:
                parts = await _split_parts(standalone)
                if len(parts) == 1:
                    found = await kb.answer(standalone, verified_only=STRICT, model=CFG["answer_model"])
                else:
                    yield {"type": "stage", "region": "hippocampus", "text": f"Answering {len(parts)} parts from your books"}
                    tasks = {asyncio.ensure_future(kb.answer(p, verified_only=STRICT, model=CFG["answer_model"])): i for i, p in enumerate(parts)}
                    results: list = [None] * len(parts)
                    pending, finished = set(tasks), 0
                    while pending:
                        done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                        for t in done:
                            err = t.exception()
                            results[tasks[t]] = err if err is not None else t.result()
                            finished += 1
                            yield {"type": "stage", "region": "hippocampus", "text": f"Answered {finished} of {len(parts)} parts"}
                    found = _assemble(parts, results)
            except Exception:
                found = None
            if found and not found["abstained"]:
                text = re.sub(r"\s*\[\d+\]", "", found["answer"]).strip()      # the sources are listed under the answer instead
                yield {"type": "memories", "items": [], "confidence": 1.0}
                yield {"type": "token", "text": text}
                history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": text}])
                del history[:-12]
                store.emit("broca", "speak", text[:100])
                yield {"type": "done", "answer": text, "cited": [], "confidence": 1.0, "refs": 0, "basis": "sources", "instant": bool(found.get("cached")),
                       "kb": {"cites": [{k: c[k] for k in ("n", "doc", "loc", "subject", "kind", "verified")} for c in found["cites"]], "related": found["related"][:4], "figures": found.get("figures", []), "models": models3d.find(message), "atlas": atlas3d.find(message), "stats": found["stats"]}}
                return

            if found and found.get("abstained") and found.get("stats"):
                kb.log_gap(standalone)                                    # the books could not answer this: a teacher should see it
            if found and found.get("figures") and re.search(r"(?i)\b(show|diagram|picture|image|figure|photo|visual\w*|draw\w*|label\w*|illustrat\w*|look like)\b", message):
                # asked to SEE it, and the books have the picture: show the figure with the book's caption and the teacher's description. Nothing is written by the model.
                f0 = found["figures"][0]
                text = f0["caption"] + ((" " + f0["description"]) if f0.get("description") else "") + (f" Labelled on it: {f0['labels']}." if f0.get("labels") else "")
                yield {"type": "memories", "items": [], "confidence": 1.0}
                yield {"type": "token", "text": text}
                history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": text}])
                del history[:-12]
                yield {"type": "done", "answer": text, "cited": [], "confidence": 1.0, "refs": 0, "basis": "sources",
                       "kb": {"cites": [{"n": 1, "doc": f0["doc"], "loc": f0["loc"], "subject": f0["subject"], "kind": "pdf", "verified": f0["verified"]}], "related": [], "figures": found["figures"], "models": models3d.find(message), "atlas": atlas3d.find(message), "stats": found.get("stats", {})}}
                return

        mems: list[dict] = []
        if not smalltalk:
            yield {"type": "stage", "region": "hippocampus", "text": "Remembering"}
            if source:      # pinned to one document: take its best passages, even if the match is loose
                mems = [m for m in await recall(queries, k=6, reinforce=False, source=source) if m["relevance"] >= 0.45]
            else:
                mems = _relevant(await recall(queries, k=7 if deep else 6, reinforce=False, verified_only=STRICT))
            if mems:
                ids = [m["id"] for m in mems]
                store.x(f"UPDATE memories SET access_count=access_count+1, last_access=?, strength=MIN(5.0, strength+0.12) "
                        f"WHERE id IN ({','.join('?' * len(ids))})", (time.time(), *ids))
                for i, a_ in enumerate(ids[:5]):
                    for b_ in ids[i + 1 : 5]:
                        store.link(a_, b_, 0.04, "hebbian", add=True)
            store.emit("hippocampus", "recall", f"{len(mems)} memories came to mind" if mems else "nothing in memory about this",
                       [m["id"] for m in mems])
        yield {"type": "memories", "items": [_brief(m) for m in mems], "confidence": _confidence(mems)}

        yield {"type": "stage", "region": "prefrontal", "text": "Thinking"}
        store.emit("prefrontal", "reason", f"thinking with {len(mems)} memories" if mems else "thinking", [m["id"] for m in mems])
        today = datetime.now().strftime("%A %d %B %Y, %H:%M")
        prompt, grounded, validated_used, on_screen = message, 0, False, False
        if _is_statement(message) and not smalltalk:
            # Being told something is not a request to recite what is already known.
            system = THINK_SYSTEM.format(today=today, memory_block=(
                "The user is telling you something to remember, not asking a question. Reply in one or two short sentences: "
                "confirm exactly what you have noted, in your own words. Only if one of the memories below is directly about "
                "the same thing (it disagrees with, or is updated by, what the user said), point that out in one sentence and "
                "cite it as [#id]. Otherwise do not mention the memories.\n\nPOSSIBLY RELATED MEMORIES:\n"
                + ("\n\n".join(_fmt(m, 500) for m in mems[:3]) or "(none)")))
        elif source:
            system = THINK_SYSTEM.format(today=today, memory_block=(
                f'The student has asked you to answer only from their document "{source}". These are its most relevant passages. '
                "Answer from them and put [#id] after each fact. If the passages do not cover the question, say plainly that this "
                "document does not cover it, and do not answer from general knowledge.\n\nPASSAGES:\n"
                + ("\n\n".join(_fmt(m, 800) for m in mems) or "(no passage in this document relates to the question)")))
        elif context and not smalltalk:
            # A follow-up about the reviewed topic or case the student has open: that material is the reference.
            system = THINK_SYSTEM.format(today=today, memory_block=(
                "The student is reading the reviewed material below and is asking a follow-up question about it. Answer from it, "
                "briefly and directly, in your own spoken words. If it does not cover what was asked, say plainly that this is "
                + ("not in the reviewed material, and add nothing from your own memory." if STRICT else "not in the reviewed material, and then give only what you are sure of.")
                + "\n\nREVIEWED MATERIAL ON SCREEN:\n"
                + context[:5000]))
            grounded, on_screen = 1, True
        elif not smalltalk and (vt := await _validated_card(standalone)):
            system = THINK_SYSTEM.format(today=today, memory_block=(
                "A doctor has reviewed and approved the following content for this topic. Answer ONLY from it, in your own "
                "spoken words. Do not add facts that are not in it; if it does not cover what was asked, say that this point "
                "is not in the validated material.\n\nVALIDATED CONTENT:\n" + vt))
            grounded, validated_used = 1, True
        elif not STRICT and not mems and not smalltalk and (refs := bank.references(standalone, n=3, chars=450)):
            system = THINK_SYSTEM.format(today=today, memory_block=(
                "Answer from these trusted reference facts (solved exam questions with expert explanations). Prefer them over your "
                "own recall and never contradict them. If they do not settle the question, say what you are unsure of.\n"
                + bank.block(refs, "REFERENCE FACTS:")))
            grounded = len(refs)
        elif mems:
            system = THINK_SYSTEM.format(today=today, memory_block=WITH_MEMORIES.format(
                memories="\n\n".join(_fmt(m, 1000 if deep else 700) for m in mems)))
        elif STRICT and not smalltalk:
            system = None                                          # nothing verified covers this: say so instead of guessing
        else:
            system = THINK_SYSTEM.format(today=today, memory_block=NO_MEMORIES)
        answer = ""
        if system is None:
            answer = NOT_VERIFIED["hi" if lang == "hi" else "en"]
            yield {"type": "token", "text": answer}
        else:
            system += LANGUAGE.get(lang, "")
            async for tok in llm.chat_stream(prompt, system=system, history=history[-6:] if deep else history[-4:],
                                             model=CFG["reason_model"] if deep else CFG["answer_model"],
                                             temperature=0.5, max_tokens=900 if deep else 350):
                answer += tok
                yield {"type": "token", "text": tok}

        answer = _BAD_BRACKET.sub("", re.sub(r"\s*\[#\]", "", answer)).strip()
        valid = {m["id"] for m in mems}
        cited = [i for i in dict.fromkeys(int(i) for i in re.findall(r"\[#(\d+)\]", answer)) if i in valid]
        history.extend([{"role": "user", "content": message}, {"role": "assistant", "content": answer}])
        del history[:-12]
        await learning.record(standalone, cited, "cited")   # experience: this question was answered by these memories
        store.emit("broca", "speak", re.sub(r"\[#\d+\]", "", answer)[:100])
        yield {"type": "done", "answer": answer, "cited": cited, "confidence": _confidence(mems), "refs": grounded,
               "basis": "document" if source else "screen" if on_screen else "validated" if validated_used else "memory" if mems else "references" if grounded else "unverified" if system is None else "none"}
    # Learning from what the user said happens after the answer, so it never delays it.
    if not smalltalk and (_is_statement(message) or _PERSONAL.search(message)):
        task = asyncio.create_task(_learn_from(message, standalone))
        _background.add(task)
        task.add_done_callback(_background.discard)


_background: set[asyncio.Task] = set()


async def _learn_from(message: str, standalone: str) -> None:
    """Facts the user states become memories. The brain's own replies are not stored as knowledge."""
    try:
        data = await llm.chat_json(LEARN_PROMPT.format(message=standalone if len(standalone) >= len(message) else message),
                                   LEARN_SCHEMA, model=CFG["reason_model"], max_tokens=300)
        info = (data.get("new_information") or "").strip()
        if len(info) > 12 and not info.rstrip().endswith("?") and not re.search(r"\b(has not|did not|no (specific|new))\b", info, re.I):
            await perceive(info, modality="conversation", source="user", importance=0.7,
                           meta={"said": message[:500]}, split=False)
    except Exception as e:
        store.emit("hippocampus", "error", f"could not learn from the conversation: {e}"[:200])


# Board labels for the schematics, written by hand so they are always right in Hindi.
FIGURE_HI = {
    "right atrium": "राइट एट्रियम", "tricuspid valve": "ट्राइकस्पिड वाल्व", "right ventricle": "राइट वेंट्रिकल",
    "pulmonary valve": "पल्मोनरी वाल्व", "pulmonary artery": "पल्मोनरी आर्टरी", "lungs": "फेफड़े",
    "pulmonary veins": "पल्मोनरी वेन्स", "left atrium": "लेफ्ट एट्रियम", "mitral valve": "माइट्रल वाल्व",
    "left ventricle": "लेफ्ट वेंट्रिकल", "aortic valve": "एओर्टिक वाल्व", "aorta": "एओर्टा", "body": "शरीर",
    "vena cava": "वेना केवा", "sa node": "एस ए नोड", "av node": "ए वी नोड", "septum": "सेप्टम",
    "dendrites": "डेंड्राइट्स", "cell body": "सेल बॉडी (सोमा)", "nucleus": "न्यूक्लियस", "axon hillock": "एक्सॉन हिलॉक",
    "axon": "एक्सॉन", "myelin sheath": "माइलिन शीथ", "node of ranvier": "नोड ऑफ़ रैनवियर",
    "axon terminal": "एक्सॉन टर्मिनल", "synapse": "सिनैप्स",
    "afferent arteriole": "एफरेंट आर्टेरिओल", "glomerulus": "ग्लोमेरुलस", "bowman's capsule": "बोमन कैप्सूल",
    "efferent arteriole": "इफरेंट आर्टेरिओल", "proximal convoluted tubule": "प्रॉक्सिमल कन्वोल्यूटेड ट्यूब्यूल",
    "descending limb": "डिसेंडिंग लिम्ब", "loop of henle": "लूप ऑफ़ हेनले", "ascending limb": "असेंडिंग लिम्ब",
    "distal convoluted tubule": "डिस्टल कन्वोल्यूटेड ट्यूब्यूल", "collecting duct": "कलेक्टिंग डक्ट",
    "trachea": "ट्रेकिया (श्वास नली)", "carina": "कैराइना", "right main bronchus": "राइट मेन ब्रोंकस",
    "left main bronchus": "लेफ्ट मेन ब्रोंकस", "bronchioles": "ब्रोंकिओल्स", "alveoli": "एल्वियोलाई",
    "right upper lobe": "राइट अपर लोब", "right middle lobe": "राइट मिडिल लोब", "right lower lobe": "राइट लोअर लोब",
    "left upper lobe": "लेफ्ट अपर लोब", "left lower lobe": "लेफ्ट लोअर लोब", "cardiac notch": "कार्डियक नॉच",
    "pleura": "प्लूरा", "diaphragm": "डायाफ्राम",
}
WORDS_HI = {"yes": "हाँ", "no": "नहीं", "present": "मौजूद", "absent": "अनुपस्थित", "common": "आम", "rare": "दुर्लभ",
            "high": "अधिक", "low": "कम", "normal": "सामान्य", "always": "हमेशा", "never": "कभी नहीं", "none": "कोई नहीं",
            "acute": "एक्यूट", "chronic": "क्रॉनिक", "increased": "बढ़ा हुआ", "decreased": "घटा हुआ"}

_LATIN_ASIDE = re.compile(r"\s*\([^)]*[A-Za-z][^)]*\)")
_BAD_BRACKET = re.compile(r"\s*\[(?!#\d+\])[^\]\n]{0,14}\]")


async def _to_hindi(texts: list[str]) -> list[str]:
    """Translate board texts and spoken lines into classroom Hindi, one at a time (small models drift on batches).
    Falls back to the original text whenever the result does not look like Hindi."""
    out = []
    for text in texts:
        marks = "".join(re.findall(r"\s*\[#\d+\]", text))
        body = re.sub(r"\s*\[#\d+\]", "", text).strip()
        if not body or not re.search(r"[A-Za-z]", body):
            out.append(text)
            continue
        if body.lower().rstrip(".") in WORDS_HI:          # one-word cells are where a small model slips most
            out.append(WORDS_HI[body.lower().rstrip(".")] + marks)
            continue
        try:
            hi = await llm.chat(
                "नीचे दिए गए अंग्रेज़ी वाक्य को हिन्दी में बोलिए, जैसे भारत में मेडिकल कॉलेज के शिक्षक क्लास में बोलते हैं। "
                "वाक्य हिन्दी में हो, पर हर मेडिकल, एनाटॉमी और दवा का शब्द अंग्रेज़ी वाला ही रहे (शुद्ध हिन्दी या संस्कृत शब्द जैसे "
                "अग्न्याशय, निलय, वृक्क, मधुमेह का प्रयोग न करें; पैंक्रियास, वेंट्रिकल, किडनी, डायबिटीज़ कहें)। "
                "सब कुछ देवनागरी लिपि में लिखिए, अंग्रेज़ी शब्द भी वैसे ही जैसे वे बोले जाते हैं। "
                "रोमन अक्षर, कोष्ठक या कोई टिप्पणी मत जोड़िए। केवल अनुवाद लिखिए, और कुछ नहीं। भाषा हिन्दी ही हो, मराठी नहीं।\n\n"
                f"{body}", model=CFG["fast_model"], temperature=0.1, max_tokens=220)
            hi = _LATIN_ASIDE.sub("", hi).strip().strip('"“”').splitlines()[0].strip() if hi.strip() else ""
            ok = (re.search(r"[\u0900-\u097F]", hi) and not re.search(r"[A-Za-z]{3,}", hi)
                  and len(hi) < 4 * len(body) + 40 and not re.search(r"[ळ]|\bआणि\b|\bआहे\b", hi))
            out.append((hi + marks) if ok else text)
        except llm.LLMError:
            out.append(text)
    return out


# ================================================================ study a source
STUDY_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "summary": {"type": "string"},
        "level": {"type": "string"},
        "topics": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "points": {"type": "array", "items": {"type": "string"}}, "say": {"type": "string"}},
            "required": ["name", "points", "say"]}},
        "doubtful": {"type": "array", "items": {"type": "object", "properties": {
            "statement": {"type": "string"}, "why": {"type": "string"}}, "required": ["statement", "why"]}},
        "missing": {"type": "array", "items": {"type": "string"}},
        "verdict": {"type": "string"},
    },
    "required": ["title", "summary", "level", "topics", "doubtful", "missing", "verdict"],
}


async def study_source(source: str, lang: str = "en") -> dict:
    """Read a document the student uploaded, evaluate it, and prepare an overview lesson on it."""
    rows = store.q("SELECT id, content FROM memories WHERE source=? AND archived=0 ORDER BY id", (source,))
    if not rows:
        raise ValueError(f"I have nothing stored from \"{source}\".")
    cached = store.kv_get(f"study:{source}")
    if cached and cached.get("passages") == len(rows) and cached.get("lang") == lang:
        return cached
    with attention():
        store.emit("neocortex", "analyze", f"reading and evaluating {source}", [r["id"] for r in rows[:40]])
        # A long document is sampled evenly so the overview covers the whole of it, not just the beginning.
        total = sum(len(r["content"]) for r in rows)
        if total <= 9000:
            picked, cut = rows, 9000
        else:
            step = len(rows) / 13
            picked, cut = [rows[int(i * step)] for i in range(13)], 700
        excerpt = "\n\n".join(f"[#{r['id']}] {r['content'][:cut]}" for r in picked)
        data = await llm.chat_json(
            "You are a medical educator. A student uploaded this document to study from. Read it, evaluate it, and plan how to "
            "teach it. " + ("These are evenly spaced excerpts from a longer document.\n\n" if total > 9000 else "\n\n")
            + f"DOCUMENT \"{source}\":\n{excerpt}\n\n"
            "Return JSON:\n"
            "- title: what this document is, at most 6 words.\n"
            "- summary: 2 sentences on what it covers.\n"
            "- level: who it suits, for example 'MBBS first year', 'NEET PG revision', or 'not medical'.\n"
            "- topics: the 3 to 5 main topics in the order the document presents them. For each: name (at most 4 words), points "
            "(2 to 4 key points from the document, each at most 8 words), and say (2 spoken sentences teaching that topic from "
            "what the document says).\n"
            "- doubtful: leave this as an empty list (it is checked separately).\n"
            "- missing: up to 3 important things on this subject that the document truly leaves out. First look at every heading "
            "and section: if the document has a section on it, it is NOT missing. An empty list is fine.\n"
            "- verdict: one spoken sentence: how good this document is to study from and how to use it.",
            STUDY_SCHEMA, temperature=0.2, max_tokens=1500)
        data["topics"] = [t for t in data.get("topics", []) if t.get("name") and t.get("say")][:5]
        if not data["topics"]:
            raise llm.LLMError("I could not work out what this document covers.")
        # Fact-check as its own pass: a model asked to summarise and judge at once tends to skip the judging.
        store.emit("acc", "inspect", f"fact-checking {source}")
        try:
            check = await llm.chat_json(
                "You are an examiner fact-checking a student's notes against standard medical textbooks. Read every sentence. "
                "Find statements that are factually WRONG or dangerously misleading: wrong drug, dose, duration, organism, "
                "mechanism, criteria, or a false absolute claim such as 'always', 'never' or 'cured permanently'. Simplifications "
                "and omissions are not errors. Quote each wrong statement exactly as written and give the correct fact. "
                "List at most 3, most serious first. If everything is correct, return an empty list.\n\n"
                f"NOTES:\n{excerpt}",
                {"type": "object", "properties": {"errors": {"type": "array", "items": {"type": "object", "properties": {
                    "statement": {"type": "string"}, "why": {"type": "string"}}, "required": ["statement", "why"]}}},
                 "required": ["errors"]}, temperature=0.1, max_tokens=600)
            body_text = " ".join(r["content"] for r in rows).lower()
            # Keep only findings that quote something really in the document.
            data["doubtful"] = [e for e in check.get("errors", [])
                                if e.get("statement") and e.get("why") and
                                " ".join(re.sub(r"[^a-z0-9 ]", " ", e["statement"].lower()).split()[:5]) in
                                " ".join(re.sub(r"[^a-z0-9 ]", " ", body_text).split())][:3]
        except llm.LLMError:
            data["doubtful"] = []
        data["missing"] = data.get("missing", [])[:3]
        speech = [data["verdict"]]
        if data["doubtful"]:
            speech.append("One thing to double check against your textbook: " + data["doubtful"][0]["statement"].rstrip(". ")
                          + ". " + data["doubtful"][0]["why"])
        if data["missing"]:
            speech.append("It does not cover " + ", ".join(data["missing"][:2]) + ", so read those elsewhere.")
        data["evaluation_say"] = " ".join(speech)
        if lang == "hi":
            for t in data["topics"]:
                t["say"] = (await _to_hindi([t["say"]]))[0]
            data["evaluation_say"] = (await _to_hindi([data["evaluation_say"]]))[0]
        data.update(source=source, passages=len(rows), characters=total, lang=lang, sampled=total > 9000)
        store.kv_set(f"study:{source}", data)
        store.emit("prefrontal", "insight", f"evaluated {source}: {data['verdict'][:110]}")
        return data


# ======================================================================= lesson
FIGURE_TOPIC = {   # a figure is only allowed when the question is really about that structure
    "heart": r"heart|cardiac|circulation|blood flow|valve|atri|ventric|हृदय|दिल|हार्ट",
    "neuron": r"neuron|nerve cell|axon|dendrit|synap|myelin|न्यूरॉन|तंत्रिका",
    "nephron": r"nephron|kidney|renal|urine|glomerul|tubule|नेफ्रॉन|किडनी|गुर्द|वृक्क",
    "lungs": r"lung|respirat|airway|bronch|alveol|trache|pleura|breath|फेफड़|श्वसन|लंग",
}

FIGURE_PARTS = {
    "lungs": ["trachea", "carina", "right main bronchus", "left main bronchus", "bronchioles", "alveoli",
              "right upper lobe", "right middle lobe", "right lower lobe", "left upper lobe", "left lower lobe",
              "cardiac notch", "pleura", "diaphragm"],
    "heart": ["right atrium", "tricuspid valve", "right ventricle", "pulmonary valve", "pulmonary artery", "lungs",
              "pulmonary veins", "left atrium", "mitral valve", "left ventricle", "aortic valve", "aorta", "body",
              "vena cava", "sa node", "av node", "septum"],
    "neuron": ["dendrites", "cell body", "nucleus", "axon hillock", "axon", "myelin sheath", "node of ranvier",
               "axon terminal", "synapse"],
    "nephron": ["afferent arteriole", "glomerulus", "bowman's capsule", "efferent arteriole", "proximal convoluted tubule",
                "descending limb", "loop of henle", "ascending limb", "distal convoluted tubule", "collecting duct"],
}

LESSON_PROMPT = """You are Brain, a medical educator teaching one student at a whiteboard. You draw while you talk. Write the board script for this lesson: one instruction per line, exactly in the format below, and nothing else (no markdown, no blank commentary).

TITLE: <short title, at most 6 words>
TYPE: <model | flow | cycle | mindmap | tree | compare | graph | figure>
<one header line that depends on the type>
STEP: ...   (5 to 8 STEP lines that cover the whole topic from beginning to end; never stop halfway. A figure may use up to 12, one per part along the path.)
END: <the single most exam-relevant take-home fact, one specific sentence you say aloud: a concrete fact, rule, number or association, never a platitude such as "understanding this is crucial">

Choose the TYPE that teaches this best:
- flow: a sequence, mechanism or pathway (pathophysiology, mechanism of drug action, steps of a process).
  header  COUNT: <number of steps>
  STEP: <box label, at most 4 words> | <detail, at most 8 words> | <what you say aloud>
- cycle: a loop that repeats (cardiac cycle, menstrual cycle, a biochemical cycle).
  header  COUNT: <number of steps>
  STEP: <box label, at most 4 words> | <detail, at most 8 words> | <what you say aloud>
- mindmap: an overview of a whole topic radiating from the centre (a disease with its causes, features, tests, treatment; a drug with its actions, uses, side effects). Same header and STEP format as tree, 4 to 6 branches.
- tree: a classification, or a topic with branches (types, causes, clinical features, investigations, treatment).
  header  COUNT: <number of branches, 3 to 5>
  STEP: <branch name> | <item; item; item (2 to 5 short items separated by semicolons)> | <what you say aloud>
- compare: two or three things side by side (two diseases, two drug classes).
  header  COLUMNS: <name A> | <name B>      (optionally a third)
  STEP: <feature compared> | <value for A, at most 6 words> | <value for B, at most 6 words> | <what you say aloud>
  example  STEP: Onset | Usually childhood | Usually after 40 | Type 1 typically presents in children, whereas type 2 appears in adults.
- graph: a curve (action potential, a pressure, hormone or drug level over time).
  header  AXES: <x axis label> | <y axis label>
  STEP: <x from 0 to 100>,<y from 0 to 100> | <name of this point or phase> | <what you say aloud>
  (points go left to right; y is the height of the curve at that point)
- model: a real 3D anatomical model that turns on the board, with one structure lit up at a time. This is the best choice for anatomy, and for showing WHERE a disease acts, whenever the organ is one of: {models}. Go through the structures in the order blood, air, food, urine or the nerve signal travels (or from outside in).
  header  MODEL: <one of: {models}>
  STEP: <structure name, copied exactly from the list for that model> | <short label to pin on it, at most 4 words. If this structure is the one diseased or damaged in the condition asked about, start the label with ! so it is shown in red> | <what you say aloud>
{model_parts}
- figure: a labelled anatomical schematic. Only these four exist: heart, neuron, nephron, lungs. Use it when the question is about blood flow through the heart or its chambers and valves (heart), the structure of a neuron or how an impulse travels along it (neuron), the nephron and how urine is formed (nephron), or the anatomy of the lungs and airways (lungs). Go through the parts in the order blood, the impulse, the filtrate or the air travels. Use each part at most once. For any other structure there is no figure: use tree or flow instead, never a figure of a different organ.
  header  FIGURE: <heart | neuron | nephron | lungs>
  STEP: <part name, copied exactly from the list for that figure> | <short label to write, at most 4 words> | <what you say aloud>
  heart parts: {heart}
  neuron parts: {neuron}
  nephron parts: {nephron}
  lungs parts: {lungs}

Rules for what you say aloud (the last field of every STEP): 2 complete, natural spoken sentences that explain that step and link it to the previous one, as a good teacher would at the board. Follow the standard textbook structure and terminology for the topic (the usual named phases, classes or steps, in the usual order). Be medically accurate and exam-relevant; give the high-yield fact where there is one. If you are unsure of a detail, leave it out. Do not use the character | inside any field. Do not number the steps.
{language}{memory_block}
THE STUDENT ASKS: {question}"""

_LINE = re.compile(r"^\W*([A-Za-z]{3,8})\s*\d*\s*[:\-]\s*(.*)$")
_TYPES = ("flow", "cycle", "tree", "mindmap", "compare", "graph", "figure", "model")
try:        # real 3D anatomy models built by tools/build_anatomy.py
    # 3D models are off by default (set "use_3d": true in brain.config.json to bring them back); lessons use 2D drawings and images
    ANATOMY = json.loads((Path(__file__).resolve().parent.parent / "web" / "models" / "anatomy" / "manifest.json").read_text()) if CFG.get("use_3d") else {}
except (OSError, ValueError):
    ANATOMY = {}
# When the student names the drawing they want, that is what they get.
_ASKED_TYPE = [("model", r"\b3 ?d\b|three.dimension|\bmodel\b"), ("mindmap", r"mind ?map|माइंड ?मैप"), ("flow", r"flow ?chart|flow ?diagram|algorithm|फ्लो ?चार्ट"),
               ("compare", r"\btable\b|tabulate|tabular|टेबल|तालिका"), ("cycle", r"\bcycle diagram\b"),
               ("graph", r"\bgraph\b|\bcurve\b|ग्राफ"), ("tree", r"\btree\b|classification chart")]


async def lesson(message: str, session: str = "default", lang: str = "en", context: str = "",
                 source: str = "") -> AsyncIterator[dict]:
    """Teach at the whiteboard. Yields header / step / done events as the script is written, line by line."""
    with attention():
        history = sessions.setdefault(session, [])
        store.emit("wernicke", "comprehend", f"asked to teach: {message[:80]}")
        yield {"type": "stage", "region": "hippocampus", "text": "Checking what I know"}
        if source:
            mems = [m for m in await recall([message], k=6, reinforce=False, source=source) if m["relevance"] >= 0.45]
        else:
            mems = _relevant(await recall([message], k=5, reinforce=False, verified_only=STRICT))
        yield {"type": "memories", "items": [_brief(m) for m in mems], "confidence": _confidence(mems)}
        store.emit("prefrontal", "plan", "planning the lesson and the drawing", [m["id"] for m in mems])
        yield {"type": "stage", "region": "prefrontal", "text": "Planning the drawing"}
        memory_block = ""
        if source:
            memory_block = (f'\nTeach this from the student\'s document "{source}". Use what these passages say, in their terms, and '
                            "say [#id] after a fact you take from one. Add outside facts only to make a step clear.\n"
                            + ("\n\n".join(_fmt(m, 700) for m in mems) or "(the document has no passage on this; say so in the first step)") + "\n")
        elif mems:
            memory_block = ("\nThe student's own notes that relate (build on them, and say [#id] after a fact you take from one):\n"
                            + "\n\n".join(_fmt(m, 600) for m in mems) + "\n")
        # Hindi lessons are written in English by the stronger model (better medicine, reliable format)
        # and then translated step by step by the model that is fluent in Hindi.
        language = ("\n\nThe student may ask in Hindi. Write the whole script in English."
                    if lang == "hi" else LANGUAGE.get(lang, ""))
        refs = [] if (source or STRICT) else bank.references(message, n=5, chars=700)      # exam-bank answers are not teaching material under verified-only
        if STRICT and not source:
            try:
                hits = [h for h in await kb.retrieve(message, None, verified_only=True) if not h.get("img")][:5]
            except Exception:
                hits = []
            if hits:
                memory_block += ("\nVERIFIED TEXTBOOK PASSAGES. Take every medical fact in the lesson from these passages and from nowhere else. "
                                 "Leave out any detail they do not state:\n" + "\n\n".join(f"({h['doc']}, {h['loc']}) {h['text'][:800]}" for h in hits) + "\n")
        memory_block += bank.block(refs, "REFERENCE FACTS from an exam question bank with expert explanations. These are trusted: take your "
                                         "medical facts from them where they apply, prefer them over your own recall, and never contradict them. "
                                         "Leave out any detail you cannot support and are not certain of:")
        asked = next((k for k, rx in _ASKED_TYPE if re.search(rx, message, re.I)), "")
        broad = not asked and not context and len(message.split()) <= 9 and not re.search(
            r"compare|difference|versus|\bvs\b|classif|types of|causes of|steps|cycle|flow|pathway|mechanism|anatomy|graph|curve", message, re.I)
        if asked:
            memory_block += (f"\nThe student asked for a {'table' if asked == 'compare' else asked}. Use TYPE: {asked}. "
                             "One page only.\n")
        elif broad:
            memory_block += ("\nThis is a broad topic, so teach it in 3 pages, each with a DIFFERENT drawing type chosen to fit its "
                             "content. If the topic concerns an organ that has a 3D model, make page 1 that model, marking the "
                             "affected structures with !. Otherwise a good plan for a disease: page 1 a mindmap overview; page 2 a flow of the pathogenesis or "
                             "mechanism; page 3 a compare table (for example versus its main differential, or its types) or a tree "
                             "of management. Write each page as a full block: TITLE, TYPE, its header line, then 4 to 6 STEP lines. "
                             "Start the next page simply by writing a new TITLE line. Write the single END line only after the "
                             "last page.\n")
        if context:
            memory_block += ("\nTeach exactly this model answer, section by section, in the same order. Choose the drawing type "
                             "that fits it best (usually tree or flow):\n" + context[:3500] + "\n")
        prompt = LESSON_PROMPT.format(question=message, memory_block=memory_block, language=language.strip() + "\n",
                                      models=", ".join(ANATOMY) or "(none installed)",
                                      # only the structure lists of models that fit the question, to keep the prompt short
                                      model_parts="\n".join(f"  {k} structures: {', '.join(v['parts'])}" for k, v in ANATOMY.items()
                                                            if re.search(v["topic"], message, re.I)) or "  (no model fits this question)",
                                      **{k: ", ".join(v) for k, v in FIGURE_PARTS.items()})
        head: dict = {"title": "", "kind": "", "count": 0, "columns": [], "axes": [], "figure": ""}
        sent_header, steps, said, takeaway, buf = False, 0, [], "", ""
        pages, page_steps = 1, 0

        def header_event() -> dict:
            if head["kind"] not in _TYPES:
                head["kind"] = "flow"
            if head["kind"] == "model" and (head["figure"] not in ANATOMY
                                            or not re.search(ANATOMY[head["figure"]]["topic"], message + " " + head["title"], re.I)):
                head["kind"] = "flow"      # no 3D model of this organ: never show a different one
            if head["kind"] == "figure" and (head["figure"] not in FIGURE_PARTS
                                             or not re.search(FIGURE_TOPIC[head["figure"]], message, re.I)):
                head["kind"] = "flow"      # no schematic of this structure exists: never draw a different organ
            if head["kind"] == "compare" and len(head["columns"]) < 2:
                head["columns"] = ["A", "B"]
            head["title"] = head["title"] or message[:48]
            return {"type": "header", **head}

        def handle(line: str) -> list[dict]:
            nonlocal sent_header, steps, takeaway, pages, page_steps
            m = _LINE.match(line.strip().replace("**", ""))
            if not m:
                return []
            key, val = m.group(1).upper(), m.group(2).strip()
            if key == "PAGE":
                return []
            if key == "MODEL":
                head["figure"] = re.sub(r"[^a-z]", "", val.lower())
                return []
            if key not in ("TITLE", "TYPE", "COUNT", "COLUMNS", "AXES", "FIGURE", "END"):
                if val.count("|") < 1:
                    return []
                key = "STEP"      # models sometimes write ROW:, POINT: or PART: instead of STEP:
            out: list[dict] = []
            if key == "TITLE":
                if sent_header:                     # a second TITLE opens the next page of the lesson
                    if pages >= 3:
                        return []
                    pages += 1
                    page_steps, sent_header = 0, False
                    head.update(title="", kind="", count=0, columns=[], axes=[], figure="")
                head["title"] = val[:60]
            elif key == "TYPE":
                head["kind"] = re.sub(r"[^a-z]", "", val.lower().split()[0]) if val else ""
            elif key == "COUNT":
                d = re.search(r"\d+", val)
                head["count"] = min(12, int(d.group())) if d else 0
            elif key == "COLUMNS":
                head["columns"] = [c.strip()[:28] for c in val.split("|") if c.strip()][:3]
            elif key == "AXES":
                head["axes"] = [c.strip()[:40] for c in val.split("|")][:2]
            elif key == "FIGURE":
                head["figure"] = re.sub(r"[^a-z]", "", val.lower())
            elif key in ("STEP", "END"):
                if not sent_header:
                    sent_header = True
                    out.append(header_event())
                if key == "END":
                    takeaway = val
                elif page_steps < (12 if head["kind"] in ("figure", "model") else 8) and steps < 24:
                    fields = [f.strip() for f in val.split("|")]
                    if head["kind"] == "compare" and len(fields) == 3 and ";" in fields[1]:
                        fields[1:2] = [v.strip() for v in fields[1].split(";")]   # "a; b" written into one cell
                    if len(fields) >= 2 and len(fields[-1]) > 8:
                        steps += 1
                        page_steps += 1
                        said.append(fields[-1])
                        out.append({"type": "step", "fields": fields[:-1], "say": fields[-1]})
                        store.emit("visual", "draw", f"drawing: {fields[0][:70]}")
            return out

        async def localise(ev: dict) -> dict:
            # Hindi mode: the board stays in English (as in Indian medical classrooms); only the speech is Hindi.
            if lang == "hi" and ev["type"] == "step":
                return {**ev, "say": (await _to_hindi([ev["say"]]))[0]}
            return ev

        async for tok in llm.chat_stream(prompt, model=CFG["reason_model"], temperature=0.2, max_tokens=2300):
            buf += tok
            while "\n" in buf:
                line, buf = buf.split("\n", 1)
                for ev in handle(line):
                    yield await localise(ev)
        for ev in handle(buf):
            yield await localise(ev)
        if takeaway and lang == "hi":
            takeaway_local = (await _to_hindi([takeaway]))[0]
        else:
            takeaway_local = takeaway
        if not steps:
            raise llm.LLMError("I could not plan a drawing for that. Try asking it another way.")
        text = " ".join(said + [takeaway])
        valid = {m["id"] for m in mems}
        cited = [i for i in dict.fromkeys(int(i) for i in re.findall(r"\[#(\d+)\]", text)) if i in valid]
        history.extend([{"role": "user", "content": message},
                        {"role": "assistant", "content": f"(Taught at the whiteboard: {head['title']}.) {text[:900]}"}])
        del history[:-12]
        await learning.record(message, cited, "cited")
        store.emit("broca", "speak", f"taught: {head['title']}")
        yield {"type": "done", "takeaway": takeaway_local, "cited": cited, "title": head["title"], "refs": len(refs),
               "basis": "document" if source else "references" if refs else "memory" if mems else "none"}


def greeting(lang: str = "en") -> str:
    """A spoken hello built from the brain's state. No model call, so it is instant."""
    hour = datetime.now().hour
    if lang == "hi":
        count = store.q("SELECT COUNT(*) FROM memories WHERE archived=0")[0][0]
        return (f"{'सुप्रभात' if hour < 12 else 'नमस्ते'} डॉक्टर। मैं तैयार हूँ। " + (f"मुझे {count} बातें याद हैं। " if count else "")
                + "आज क्या पढ़ें? आप मुझसे कुछ भी समझाने या चित्र बनाकर दिखाने को कह सकते हैं।")
    hello = "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"
    n = store.q("SELECT COUNT(*) FROM memories WHERE archived=0")[0][0]
    conflicts = store.q("SELECT COUNT(*) FROM detections WHERE resolved=0 AND type='contradiction'")[0][0]
    ideas = store.q("SELECT COUNT(*) FROM suggestions WHERE status='open'")[0][0]
    if n == 0:
        return (f"{hello}, doctor. I'm awake. Ask me to explain or draw anything, for example the cardiac cycle, "
                "or teach me your notes and I'll remember them.")
    return f"{hello}, doctor. What shall we study today?"


def feedback(memory_ids: list[int], good: bool) -> None:
    """Reward signal: memories behind a good answer get stronger, behind a bad one weaker."""
    delta = 0.3 if good else -0.3
    for mid in memory_ids:
        store.x("UPDATE memories SET strength=MAX(0.1, MIN(5.0, strength+?)), importance=MAX(0.05, MIN(1.0, importance+?)) "
                "WHERE id=?", (delta, delta / 6, mid))
    learning.reward(memory_ids, good)
    store.emit("basal", "reward" if good else "penalty",
               f"{'strengthened' if good else 'weakened'} {len(memory_ids)} memories from feedback", memory_ids)


# ======================================================================= decide
DECIDE_SCHEMA = {
    "type": "object",
    "properties": {
        "options": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "summary": {"type": "string"}}, "required": ["name", "summary"]}},
        "criteria": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "weight": {"type": "number"}, "why": {"type": "string"}},
            "required": ["name", "weight", "why"]}},
        "scores": {"type": "array", "items": {"type": "object", "properties": {
            "option": {"type": "string"}, "criterion": {"type": "string"}, "score": {"type": "number"},
            "reason": {"type": "string"}}, "required": ["option", "criterion", "score", "reason"]}},
        "risks": {"type": "array", "items": {"type": "object", "properties": {
            "option": {"type": "string"}, "risk": {"type": "string"}, "severity": {"type": "integer"}},
            "required": ["option", "risk", "severity"]}},
        "missing_information": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["options", "criteria", "scores", "risks", "missing_information"],
}

VERDICT_SCHEMA = {
    "type": "object",
    "properties": {
        "recommendation": {"type": "string"},
        "reasoning": {"type": "string"},
        "strongest_counterargument": {"type": "string"},
        "would_change_my_mind": {"type": "string"},
        "next_steps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["recommendation", "reasoning", "strongest_counterargument", "would_change_my_mind", "next_steps"],
}


async def decide(question: str, options: list[str] | None = None) -> dict:
    with attention():
        store.emit("prefrontal", "deliberate", f"deliberating: {question[:90]}")
        mems = await recall([question] + (options or []), k=8, verified_only=STRICT)
        store.emit("hippocampus", "recall", f"gathered {len(mems)} memories as evidence", [m["id"] for m in mems])
        evidence = "\n\n".join(_fmt(m, 800) for m in mems) or "(no relevant memories)"
        opt_txt = ("The options to compare are exactly: " + "; ".join(options) + "."
                   if options else "Propose 2 or 3 realistic, distinct options (include 'do nothing / wait' only if it is genuinely viable).")
        prompt = f"""You are the prefrontal cortex of a personal brain: careful, honest decision analysis.

DECISION: {question}
{opt_txt}

EVIDENCE FROM MEMORY (use it; mention the [#id] in reasons when a memory informs a score):
{evidence}

Return JSON:
- options: each with a short name and a one-sentence summary.
- criteria: 3 or 4 criteria that genuinely matter for THIS decision and this person, each with a weight (they should sum to 1) and why it matters.
- scores: one entry for every option x criterion pair, score 0 to 10 (10 is best), with a specific reason of at most 15 words. Use the exact option and criterion names. Differentiate: do not give every option similar scores.
- risks: the single most serious risk for each option (two only if both are severe), severity 1 (minor) to 5 (severe, hard to reverse).
- missing_information: facts that are not in memory and would materially change the answer."""
        data = await llm.chat_json(prompt, DECIDE_SCHEMA, temperature=0.2, max_tokens=2200)

        names = [o["name"] for o in data["options"]]
        crit = [c for c in data["criteria"] if c.get("weight", 0) > 0] or data["criteria"]
        wsum = sum(max(0.0, c["weight"]) for c in crit) or 1.0
        weights = {c["name"]: max(0.0, c["weight"]) / wsum for c in crit}

        def match(name: str, pool: list[str]) -> str | None:
            n = name.strip().lower()
            for p in pool:
                if p.lower() == n:
                    return p
            for p in pool:
                if p.lower() in n or n in p.lower():
                    return p
            return None

        table: dict[str, dict[str, dict]] = {n: {} for n in names}
        for s in data["scores"]:
            o, c = match(s["option"], names), match(s["criterion"], list(weights))
            if o and c:
                table[o][c] = {"score": max(0.0, min(10.0, float(s["score"]))), "reason": s["reason"]}
        risks: dict[str, list[dict]] = {n: [] for n in names}
        for r in data["risks"]:
            o = match(r["option"], names)
            if o:
                risks[o].append({"risk": r["risk"], "severity": max(1, min(5, int(r["severity"])))})

        # The arithmetic is done here, not by the language model.
        ranked = []
        for n in names:
            covered = sum(weights[c] for c in table[n]) or 1.0
            utility = sum(weights[c] * v["score"] for c, v in table[n].items()) / covered
            worst = max((r["severity"] for r in risks[n]), default=1)
            penalty = 0.25 * (worst - 1)
            ranked.append({"name": n, "utility": round(utility, 2), "risk_penalty": round(penalty, 2),
                           "final": round(utility - penalty, 2)})
        ranked.sort(key=lambda r: r["final"], reverse=True)
        margin = ranked[0]["final"] - ranked[1]["final"] if len(ranked) > 1 else 3.0
        conf = 0.4 + 0.14 * margin + 0.03 * len(mems) - 0.04 * max(0, len(data["missing_information"]) - 2)
        conf = round(max(0.15, min(0.95, conf)), 2)

        store.emit("acc", "challenge", f"challenging the leading option: {ranked[0]['name'][:60]}")
        table_txt = "\n".join(
            f"- {r['name']}: weighted score {r['utility']}/10, risk penalty {r['risk_penalty']}, final {r['final']}"
            for r in ranked)
        detail_txt = "\n".join(
            f"{n} / {c}: {v['score']} — {v['reason']}" for n in names for c, v in table[n].items())
        risk_txt = "\n".join(f"{n}: {r['risk']} (severity {r['severity']})" for n in names for r in risks[n])
        verdict = await llm.chat_json(
            f"""DECISION: {question}

A scoring pass produced this ranking (computed arithmetically from weighted criteria):
{table_txt}

Scores and reasons:
{detail_txt}

Risks:
{risk_txt}

Missing information: {'; '.join(data['missing_information']) or 'none noted'}

EVIDENCE FROM MEMORY:
{evidence}

Now act as a sceptical reviewer, then give the final call. First look for what the scoring got wrong or ignored. You may overrule the ranking if you can justify it. Return JSON:
- recommendation: the option to choose, named exactly, plus the single most important reason, in one sentence.
- reasoning: 2 to 4 sentences, concrete, referencing memories as [#id] where they matter.
- strongest_counterargument: the best honest case against your recommendation.
- would_change_my_mind: the specific fact or event that should reverse this decision.
- next_steps: 2 to 4 concrete first actions.""",
            VERDICT_SCHEMA, temperature=0.3, max_tokens=1200)

        result = {
            "question": question, "options": data["options"],
            "criteria": [{"name": c["name"], "weight": round(weights[c["name"]], 3), "why": c["why"]} for c in crit],
            "table": table, "risks": risks, "ranking": ranked, "confidence": conf,
            "missing_information": data["missing_information"], "verdict": verdict,
            "evidence": [_brief(m) for m in mems],
        }
        cur = store.x("INSERT INTO decisions(ts,question,result) VALUES(?,?,?)", (time.time(), question, json.dumps(result)))
        result["id"] = cur.lastrowid
        await perceive(f"Decision considered: {question}\nRecommendation: {verdict['recommendation']}\n"
                       f"Reasoning: {verdict['reasoning']}", kind="insight", modality="thought", source="decision",
                       importance=0.7, meta={"decision_id": cur.lastrowid, "self_generated": True}, split=False, quiet=True)
        store.emit("prefrontal", "decide", f"decided: {verdict['recommendation'][:120]}", [m["id"] for m in mems])
        return result


async def record_outcome(decision_id: int, outcome: str) -> None:
    """Learning from consequences: what actually happened becomes an important memory."""
    rows = store.q("SELECT question, result FROM decisions WHERE id=?", (decision_id,))
    if not rows:
        raise KeyError(decision_id)
    store.x("UPDATE decisions SET outcome=? WHERE id=?", (outcome, decision_id))
    rec = json.loads(rows[0]["result"])["verdict"]["recommendation"]
    await perceive(f"Outcome of a past decision. The question was: {rows[0]['question']}\nThe brain recommended: {rec}\n"
                   f"What actually happened: {outcome}", modality="text", source="decision outcome",
                   importance=0.85, split=False)
    store.emit("basal", "outcome", f"learned from outcome: {outcome[:100]}")


# ======================================================================== check
CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["already_known", "consistent_and_new", "contradicts_memory", "unrelated_new"]},
        "explanation": {"type": "string"},
        "conflicting_memory_ids": {"type": "array", "items": {"type": "integer"}},
    },
    "required": ["verdict", "explanation", "conflicting_memory_ids"],
}


async def check(text: str) -> dict:
    """Detection: is this statement familiar, novel, or in conflict with what the brain believes?"""
    with attention():
        emb = (await llm.embed([text]))[0]
        near = store.similar(emb, 5)
        mems = store.get_many([i for i, _ in near])
        sims = dict(near)
        top = near[0][1] if near else 0.0
        store.emit("acc", "inspect", f"checking against memory: {text[:80]}", [m["id"] for m in mems])
        if not mems or top < 0.45:
            return {"verdict": "unrelated_new", "familiarity": round(top, 3), "matches": [],
                    "explanation": "Nothing in memory is about this. It would be entirely new knowledge.",
                    "conflicting_memory_ids": []}
        data = await llm.chat_json(
            "Compare a statement with what a memory system already holds. Choose a verdict:\n"
            "- already_known: memory already contains this information.\n"
            "- consistent_and_new: it fits with memory and adds something new.\n"
            "- contradicts_memory: it cannot be true at the same time as one or more memories (list their ids).\n"
            "- unrelated_new: the memories are about something else.\n"
            "Explain in one or two specific sentences, citing memories as [#id].\n\n"
            f"STATEMENT: {text}\n\nMEMORIES:\n" + "\n\n".join(_fmt(m, 800) for m in mems),
            CHECK_SCHEMA, model=CFG["fast_model"], max_tokens=300)
        valid = {m["id"] for m in mems}
        data["conflicting_memory_ids"] = [i for i in data.get("conflicting_memory_ids", []) if i in valid]
        if data["verdict"] == "contradicts_memory" and data["conflicting_memory_ids"]:
            store.emit("acc", "conflict", data["explanation"][:140], data["conflicting_memory_ids"])
        data["familiarity"] = round(top, 3)
        data["matches"] = [{**_brief(m), "similarity": round(sims[m["id"]], 3)} for m in mems]
        return data


# ====================================================================== analyze
def _kmeans(x: np.ndarray, k: int, iters: int = 15) -> np.ndarray:
    rng = np.random.default_rng(11)
    cent = x[rng.choice(len(x), 1)]
    for _ in range(k - 1):  # k-means++ seeding
        d = 1 - (x @ cent.T).max(axis=1)
        d = np.maximum(d, 1e-9)
        cent = np.vstack([cent, x[rng.choice(len(x), p=d / d.sum())]])
    labels = np.zeros(len(x), dtype=int)
    for _ in range(iters):
        labels = (x @ cent.T).argmax(axis=1)
        for j in range(k):
            pts = x[labels == j]
            if len(pts):
                c = pts.mean(axis=0)
                cent[j] = c / (np.linalg.norm(c) + 1e-9)
    return labels


THEMES_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "themes": {"type": "array", "items": {"type": "object", "properties": {
            "cluster": {"type": "integer"}, "name": {"type": "string"}, "summary": {"type": "string"}},
            "required": ["cluster", "name", "summary"]}},
        "patterns": {"type": "array", "items": {"type": "string"}},
        "gaps": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "themes", "patterns", "gaps"],
}


async def analyze_memory() -> dict:
    with attention():
        n = len(store.ids)
        st = store.stats()
        timeline = [dict(r) for r in store.q(
            "SELECT date(created,'unixepoch','localtime') d, COUNT(*) c FROM memories WHERE archived=0 GROUP BY d ORDER BY d DESC LIMIT 30")][::-1]
        mods = [dict(r) for r in store.q("SELECT modality, COUNT(*) c FROM memories WHERE archived=0 GROUP BY modality ORDER BY c DESC")]
        mood = store.q("SELECT AVG(valence) v, AVG(importance) i FROM memories WHERE archived=0 AND enriched=1")[0]
        base = {"stats": st, "timeline": timeline, "modalities": mods, "concepts": store.top_concepts(24),
                "mood": round(mood["v"] or 0, 3), "avg_importance": round(mood["i"] or 0, 3)}
        if n < 6:
            return {**base, "headline": "Not enough memories yet to find themes. Teach the brain more first.",
                    "themes": [], "patterns": [], "gaps": []}
        store.emit("neocortex", "analyze", f"clustering {n} memories into themes")
        k = max(2, min(8, int(round(math.sqrt(n / 2)))))
        labels = _kmeans(store.mat, k)
        clusters = []
        for j in range(k):
            idx = np.where(labels == j)[0]
            if not len(idx):
                continue
            c = store.mat[idx].mean(axis=0)
            order = idx[np.argsort(-(store.mat[idx] @ c))][:6]
            mems = store.get_many([int(store.ids[i]) for i in order])
            clusters.append({"cluster": j, "size": int(len(idx)), "ids": [int(store.ids[i]) for i in idx][:200], "samples": mems})
        clusters.sort(key=lambda c: c["size"], reverse=True)
        desc = "\n\n".join(
            f"CLUSTER {c['cluster']} ({c['size']} memories):\n" + "\n".join(f"- {(m['gist'] or m['content'][:200])}" for m in c["samples"])
            for c in clusters)
        data = await llm.chat_json(
            "These are clusters of memories from one person's personal knowledge brain, with representative samples. "
            "Analyse what this brain knows.\n\n" + desc +
            f"\n\nMost frequent concepts: {', '.join(c['name'] for c in base['concepts'][:20])}\n\n"
            "Return JSON:\n- headline: one sentence characterising what this brain mostly knows about.\n"
            "- themes: for every cluster number, a 2-4 word name and a one-sentence summary of what it specifically contains.\n"
            "- patterns: 2 to 4 non-obvious observations that cut across clusters (recurring concerns, tensions, trends). Be specific; no generic statements.\n"
            "- gaps: 2 to 4 specific things that seem missing or thin, which would be worth learning next.",
            THEMES_SCHEMA, temperature=0.3, max_tokens=1500)
        names = {t["cluster"]: t for t in data.get("themes", [])}
        themes = [{"cluster": c["cluster"], "size": c["size"], "ids": c["ids"],
                   "name": names.get(c["cluster"], {}).get("name", f"Theme {c['cluster']}"),
                   "summary": names.get(c["cluster"], {}).get("summary", ""),
                   "samples": [_brief(m) for m in c["samples"][:3]]} for c in clusters]
        store.emit("prefrontal", "insight", data.get("headline", "")[:140])
        return {**base, "headline": data.get("headline", ""), "themes": themes,
                "patterns": data.get("patterns", []), "gaps": data.get("gaps", [])}


def _num(v: str) -> float | None:
    v = v.strip().replace(",", "")
    if v.endswith("%"):
        v = v[:-1]
    if v[:1] in "$€£₹":
        v = v[1:]
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except ValueError:
        return None


DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "findings": {"type": "array", "items": {"type": "string"}},
        "anomaly_notes": {"type": "array", "items": {"type": "string"}},
        "suggestions": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "findings", "anomaly_notes", "suggestions"],
}


async def analyze_data(raw: bytes, filename: str, question: str = "") -> dict:
    """Statistics are computed in code; the language model only interprets them."""
    with attention():
        text = raw.decode("utf-8-sig", errors="replace")
        try:
            dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
        if len(rows) < 3:
            raise ValueError("Need a table with a header row and at least two data rows.")
        header = [h.strip() or f"col{i + 1}" for i, h in enumerate(rows[0])]
        body = [r + [""] * (len(header) - len(r)) for r in rows[1:]]
        store.emit("neocortex", "analyze", f"analysing {filename}: {len(body)} rows × {len(header)} columns")

        columns, numeric = [], {}
        for j, name in enumerate(header):
            vals = [r[j] for r in body]
            filled = [v for v in vals if v.strip()]
            nums = [_num(v) for v in filled]
            if filled and sum(n is not None for n in nums) >= 0.85 * len(filled):
                arr = np.array([n if (n := _num(v)) is not None else np.nan for v in vals], dtype=float)
                numeric[name] = arr
                ok = arr[~np.isnan(arr)]
                hist, edges = np.histogram(ok, bins=min(12, max(3, int(math.sqrt(len(ok))))))
                slope = 0.0
                if len(ok) >= 5 and ok.std() > 0:
                    t = np.arange(len(arr))[~np.isnan(arr)]
                    slope = float(np.corrcoef(t, ok)[0, 1])
                columns.append({"name": name, "type": "number", "count": int(len(ok)), "missing": int(len(vals) - len(ok)),
                                "mean": float(ok.mean()), "median": float(np.median(ok)), "std": float(ok.std()),
                                "min": float(ok.min()), "max": float(ok.max()), "trend": round(slope, 3),
                                "hist": hist.tolist(), "lo": float(edges[0]), "hi": float(edges[-1]),
                                "series": [None if np.isnan(v) else float(v) for v in arr[:: max(1, len(arr) // 120)]]})
            else:
                counts: dict[str, int] = {}
                for v in filled:
                    counts[v.strip()] = counts.get(v.strip(), 0) + 1
                topv = sorted(counts.items(), key=lambda kv: -kv[1])[:6]
                columns.append({"name": name, "type": "text", "count": len(filled), "missing": len(vals) - len(filled),
                                "unique": len(counts), "top": topv})

        # Outliers by robust z-score (median / MAD), which is not fooled by the outliers themselves.
        anomalies = []
        for name, arr in numeric.items():
            ok = arr[~np.isnan(arr)]
            if len(ok) < 8:
                continue
            med = np.median(ok)
            mad = np.median(np.abs(ok - med))
            scale = 1.4826 * mad if mad > 0 else (ok.std() or 0)
            if scale <= 0:
                continue
            z = (arr - med) / scale
            for i in np.where(np.abs(z) > 3.5)[0]:
                label = body[i][0][:40] if header[0] not in numeric else ""
                anomalies.append({"row": int(i) + 2, "column": name, "value": float(arr[i]), "z": round(float(z[i]), 1),
                                  "median": float(med), "label": label})
        anomalies.sort(key=lambda a: -abs(a["z"]))
        anomalies = anomalies[:25]

        correlations = []
        names = list(numeric)
        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = numeric[names[i]], numeric[names[j]]
                mask = ~np.isnan(a) & ~np.isnan(b)
                if mask.sum() >= 8 and a[mask].std() > 0 and b[mask].std() > 0:
                    r = float(np.corrcoef(a[mask], b[mask])[0, 1])
                    if abs(r) >= 0.5:
                        correlations.append({"a": names[i], "b": names[j], "r": round(r, 3)})
        correlations.sort(key=lambda c: -abs(c["r"]))
        correlations = correlations[:12]

        def g(v: float) -> str:
            return f"{v:,.4g}"
        facts = [f"File {filename}: {len(body)} rows, {len(header)} columns."]
        for c in columns:
            if c["type"] == "number":
                tr = "" if abs(c["trend"]) < 0.4 else f", {'rising' if c['trend'] > 0 else 'falling'} over row order (r={c['trend']})"
                facts.append(f"{c['name']} (number): mean {g(c['mean'])}, median {g(c['median'])}, sd {g(c['std'])}, "
                             f"range {g(c['min'])} to {g(c['max'])}, {c['missing']} missing{tr}.")
            else:
                facts.append(f"{c['name']} (text): {c['unique']} distinct values; most common: "
                             + ", ".join(f"{k} ({v})" for k, v in c["top"][:4]) + ".")
        for c in correlations[:8]:
            facts.append(f"Correlation {c['a']} vs {c['b']}: r={c['r']}.")
        for a in anomalies[:10]:
            facts.append(f"Outlier at row {a['row']}{' (' + a['label'] + ')' if a['label'] else ''}: {a['column']}={g(a['value'])} "
                         f"(median {g(a['median'])}, robust z={a['z']}).")
        sample = "\n".join(" | ".join(r[: len(header)]) for r in [header] + body[:6])

        related = await recall([question or filename, " ".join(header)], k=4, reinforce=False)
        data = await llm.chat_json(
            "You are a careful data analyst. The statistics below were computed exactly; trust them and do not recompute. "
            "Interpret them for the owner of this data.\n\n"
            f"{'QUESTION FROM THE OWNER: ' + question if question else ''}\n\nCOMPUTED FACTS:\n" + "\n".join(facts) +
            f"\n\nFIRST ROWS:\n{sample}\n\n"
            + ("RELATED MEMORIES:\n" + "\n\n".join(_fmt(m, 500) for m in related) + "\n\n" if related else "") +
            "Return JSON:\n- summary: 2 or 3 sentences on what this data shows"
            + (", answering the owner's question directly" if question else "") + ".\n"
            "- findings: 3 to 6 specific findings with the numbers that support them. Correlation is not causation; say 'associated with'.\n"
            "- anomaly_notes: for the notable outliers, what each might mean and whether it looks like an error or a real event. Empty if no outliers.\n"
            "- suggestions: 2 to 4 concrete actions or follow-up analyses.",
            DATA_SCHEMA, temperature=0.2, max_tokens=1500)

        res = await perceive(f"Analysis of data file {filename} ({len(body)} rows). {data['summary']}\nFindings:\n"
                             + "\n".join(f"- {f}" for f in data["findings"]), modality="data", source=filename,
                             kind="semantic", importance=0.65, split=False)
        if anomalies:
            store.x("INSERT INTO detections(ts,type,severity,title,detail,memory_ids) VALUES(?,?,?,?,?,?)",
                    (time.time(), "anomaly", min(1.0, 0.4 + 0.05 * len(anomalies)),
                     f"{len(anomalies)} outlier value(s) in {filename}",
                     "; ".join(f"row {a['row']} {a['column']}={g(a['value'])} (z {a['z']})" for a in anomalies[:8]),
                     json.dumps(res["new"] + res["reinforced"])))
            store.emit("acc", "anomaly", f"{len(anomalies)} outliers detected in {filename}", res["new"])
        return {"filename": filename, "rows": len(body), "columns": columns, "anomalies": anomalies,
                "correlations": correlations, **data}


# ====================================================================== suggest
SUGGEST_SCHEMA = {
    "type": "object",
    "properties": {"suggestions": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "why": {"type": "string"}, "action": {"type": "string"},
        "priority": {"type": "number"}, "based_on": {"type": "array", "items": {"type": "integer"}}},
        "required": ["title", "why", "action", "priority", "based_on"]}}},
    "required": ["suggestions"],
}


async def suggest(focus: str = "") -> list[dict]:
    with attention():
        store.emit("prefrontal", "plan", "generating suggestions" + (f" about {focus[:60]}" if focus else ""))
        pool: dict[int, dict] = {}
        if focus:
            for m in await recall([focus], k=8, reinforce=False):
                pool[m["id"]] = m
        recent = [r["id"] for r in store.q(
            "SELECT id FROM memories WHERE archived=0 AND json_extract(meta,'$.self_generated') IS NULL ORDER BY id DESC LIMIT 10")]
        key = [r["id"] for r in store.q(
            "SELECT id FROM memories WHERE archived=0 AND json_extract(meta,'$.self_generated') IS NULL "
            "ORDER BY importance*strength DESC LIMIT 10")]
        for m in store.get_many(recent + key):
            pool.setdefault(m["id"], m)
        if not pool:
            return []
        dets = store.q("SELECT title, detail FROM detections WHERE resolved=0 ORDER BY id DESC LIMIT 5")
        old = store.q("SELECT title FROM suggestions ORDER BY id DESC LIMIT 12")
        prompt = (
            "You are the planning function of a personal brain. From what it remembers, produce suggestions that are "
            "genuinely useful to its owner: things to do, risks to head off, connections worth acting on, follow-ups that are due.\n\n"
            + (f"FOCUS: {focus}\n\n" if focus else "")
            + "MEMORIES:\n" + "\n\n".join(_fmt(m, 500) for m in list(pool.values())[:18])
            + ("\n\nOPEN DETECTIONS (conflicts and anomalies):\n" + "\n".join(f"- {d['title']}: {d['detail'][:200]}" for d in dets) if dets else "")
            + ("\n\nALREADY SUGGESTED (do not repeat):\n" + "\n".join(f"- {o['title']}" for o in old) if old else "")
            + f"\n\nToday is {datetime.now().strftime('%A %d %B %Y')}.\n\n"
            "Return 3 to 5 suggestions as JSON. Each: title (imperative, under 10 words), why (one sentence tied to specific "
            "memories), action (the concrete first step), priority 0 to 1, based_on (the memory ids it rests on). "
            "Every suggestion must rest on at least one memory above; no generic life advice.")
        data = await llm.chat_json(prompt, SUGGEST_SCHEMA, temperature=0.4, max_tokens=1500)
        out = []
        for s in data.get("suggestions", [])[:5]:
            ids = [i for i in s.get("based_on", []) if i in pool]
            pr = max(0.0, min(1.0, float(s.get("priority", 0.5))))
            cur = store.x("INSERT INTO suggestions(ts,title,why,action,priority,based_on) VALUES(?,?,?,?,?,?)",
                          (time.time(), s["title"][:160], s["why"][:500], s["action"][:500], pr, json.dumps(ids)))
            out.append({"id": cur.lastrowid, "ts": time.time(), "title": s["title"], "why": s["why"],
                        "action": s["action"], "priority": pr, "based_on": ids, "status": "open"})
        store.emit("prefrontal", "suggest", f"{len(out)} new suggestions", [i for s in out for i in s["based_on"]][:30])
        return out


# ======================================================================== sleep
async def sleep() -> dict:
    """Consolidate episodes into knowledge, let unused traces fade, and dream up new connections."""
    report = {"consolidated": 0, "abstractions": [], "faded": 0, "archived": 0, "pruned": 0, "dream": None}
    with attention():
        store.emit("dmn", "sleep", "entering sleep: consolidating recent experience")
        rows = store.q("SELECT id FROM memories WHERE consolidated=0 AND kind='episodic' AND archived=0 "
                       "AND json_extract(meta,'$.self_generated') IS NULL ORDER BY id DESC LIMIT 80")
        ids = [r["id"] for r in rows if r["id"] in store._pos]
        used: set[int] = set()
        groups: list[list[int]] = []
        for i in ids:
            if i in used:
                continue
            vi = store.vector(i)
            group = [i]
            for j in ids:
                if j != i and j not in used and len(group) < 5 and float(store.vector(j) @ vi) >= CONSOLIDATE_SIM:
                    group.append(j)
            if len(group) >= 2:
                used.update(group)
                groups.append(group)
        for group in groups[:8]:
            mems = store.get_many(group)
            store.emit("hippocampus", "replay", f"replaying {len(mems)} related episodes", group)
            text = await llm.chat(
                "These related experiences were recorded separately. Write the durable knowledge they jointly establish, "
                "as 1 to 3 plain factual sentences that will still make sense with no other context. Keep every specific name, "
                "number and date. Do not add anything that is not in them. If they disagree, state both versions.\n\n"
                + "\n\n".join(_fmt(m, 700) for m in mems), temperature=0.2, max_tokens=300)
            if len(text) < 15:
                continue
            res = await perceive(text, kind="semantic", modality="thought", source="consolidation",
                                 importance=min(1.0, max(m["importance"] for m in mems) + 0.05),
                                 meta={"abstracted_from": group}, split=False, quiet=True)
            target = (res["new"] or res["reinforced"])[0]
            for g in group:
                store.link(target, g, 0.8, "abstraction")
            store.x(f"UPDATE memories SET consolidated=1 WHERE id IN ({','.join('?' * len(group))})", group)
            store.emit("neocortex", "consolidate", f"formed knowledge: {text[:110]}", [target] + group)
            report["consolidated"] += len(group)
            report["abstractions"].append({"id": target, "text": text, "from": group})

        # Forgetting curve: traces that are not used slowly fade; weak unimportant ones are archived.
        day_ago = time.time() - 86400
        report["faded"] = store.x("UPDATE memories SET strength=MAX(0.1, strength*0.97) WHERE last_access<? AND archived=0",
                                  (day_ago,)).rowcount
        old = [r["id"] for r in store.q(
            "SELECT id FROM memories WHERE archived=0 AND strength<0.3 AND importance<0.3 AND created<?",
            (time.time() - 30 * 86400,))]
        for i in old:
            store.x("UPDATE memories SET archived=1 WHERE id=?", (i,))
        if old:
            store._load_vectors()
        report["archived"] = len(old)
        store.x("UPDATE synapses SET weight=weight*0.98 WHERE kind='hebbian' AND updated<?", (day_ago,))
        report["pruned"] = store.x("DELETE FROM synapses WHERE weight<0.05").rowcount

        report["dream"] = await _dream()
        store.kv_set("last_sleep", time.time())
        store.emit("dmn", "wake", f"woke up: {report['consolidated']} episodes consolidated, "
                                  f"{report['archived']} forgotten, {report['pruned']} synapses pruned")
    try:
        st = learning.status()
        last = (st["last"] or {}).get("pairs", 0)
        if st["pairs"] + 2 * st["memories_without_questions"] >= learning.MIN_PAIRS and (
                st["pairs"] - last >= 10 or st["memories_without_questions"] >= 5):
            report["training"] = await learning.train()
    except llm.LLMError:
        pass
    try:
        report["suggestions"] = await suggest()
    except llm.LLMError:
        report["suggestions"] = []
    return report


DREAM_SCHEMA = {
    "type": "object",
    "properties": {"connected": {"type": "boolean"}, "insight": {"type": "string"}},
    "required": ["connected", "insight"],
}


async def _dream() -> dict | None:
    """Pair two memories that are not obviously related and look for a real connection."""
    rows = store.q("SELECT id FROM memories WHERE archived=0 AND json_extract(meta,'$.self_generated') IS NULL "
                   "ORDER BY importance*strength DESC LIMIT 30")
    cands = [r["id"] for r in rows if r["id"] in store._pos]
    if len(cands) < 4:
        return None
    random.shuffle(cands)
    for a in cands[:6]:
        sims = store.mat @ store.vector(a)
        linked = {n for n, _, _ in store.neighbors(a, 50)}
        mid_band = [int(store.ids[i]) for i in np.argsort(-sims) if 0.42 <= sims[i] <= 0.6
                    and int(store.ids[i]) not in linked and int(store.ids[i]) != a][:8]
        partners = [m for m in store.get_many(mid_band) if not m["meta"].get("self_generated")]
        if not partners:
            continue
        ma, mb = store.get(a), random.choice(partners)
        store.emit("dmn", "dream", f"dreaming: connecting #{ma['id']} and #{mb['id']}", [ma["id"], mb["id"]])
        data = await llm.chat_json(
            "Two memories from the same person's brain are shown. Is there a real, useful, non-obvious connection between "
            "them: an implication, a tension, an opportunity, or one explaining the other? If yes, set connected true and "
            "state the insight in 1 or 2 specific sentences that someone could act on. If the link would be forced or trivial, "
            "set connected false and leave insight empty. Most random pairs are not connected; be honest.\n\n"
            f"A: {_fmt(ma, 800)}\n\nB: {_fmt(mb, 800)}", DREAM_SCHEMA, temperature=0.5, max_tokens=300)
        if data.get("connected") and len(data.get("insight", "")) > 20:
            res = await perceive(data["insight"], kind="insight", modality="thought", source="dream", importance=0.6,
                                 meta={"self_generated": True, "from": [ma["id"], mb["id"]]}, split=False, quiet=True)
            if res["new"]:
                store.link(res["new"][0], ma["id"], 0.7, "insight")
                store.link(res["new"][0], mb["id"], 0.7, "insight")
                store.link(ma["id"], mb["id"], 0.35, "insight")
                store.emit("prefrontal", "insight", data["insight"][:140], [res["new"][0], ma["id"], mb["id"]])
            return {"insight": data["insight"], "from": [ma["id"], mb["id"]]}
        return None
    return None


async def reindex() -> int:
    """Re-embed every memory (needed after changing embed_model)."""
    rows = store.q("SELECT id, content, source, modality FROM memories ORDER BY id")
    for i in range(0, len(rows), 32):
        batch = rows[i : i + 32]
        embs = await llm.embed([f"{r['source']}\n{r['content']}" if r["modality"] == "document" and r["source"] else r["content"]
                                for r in batch])
        for r, e in zip(batch, embs):
            store.x("UPDATE memories SET embedding=? WHERE id=?", (e.tobytes(), r["id"]))
    store._load_vectors()
    learning.reset()
    store.kv_set("embed_model", CFG["embed_model"])
    return len(rows)
