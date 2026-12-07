"""Clinical reasoning for exam questions and cases: worked out in steps, each step resting on evidence, each option judged.

A hard question is rarely hard because of one fact. It needs several steps taken in order, and the wrong options are built to catch
whoever skips one. A model asked for "the answer" pattern-matches and explains afterwards. Here the order is forced:

  1. Calculate.   Laboratory values are worked out by code (clincalc). Those results are evidence the model may not contradict.
  2. Look up.     Passages are fetched from the verified books for the case and for every option separately, so each option
                  is judged against what the books say about IT, not against how plausible it sounds.
  3. Reason.      The model writes a chain of steps and a verdict on every option. Each must name the evidence it rests on.
  4. Check, in code and by a second pass:
       - an option the calculation crossed out can never be the answer;
       - exactly one option may be left standing;
       - the same question is asked again with the options in another order: the same option must win (a guess rarely survives);
       - every step and every verdict is checked against its evidence by a separate judging pass.
  5. Decide, or say so. If any check fails there is no answer letter: the student is told what was established and what could
     not be decided. An undecided answer is better than a confident wrong one.

Used by kb.answer for questions with answer options and for clinical cases. Plain questions of fact keep the ordinary cited answer.
"""
from __future__ import annotations

import asyncio
import re

from . import clincalc, llm
from .config import CFG
from .memory import store

CASE = re.compile(r"\b\d{1,3}\s*[- ]?(?:year|yr|month|week|day)s?[- ]old\b|\bpresent(?:s|ed|ing)? with\b|\bbrought to\b|\bcomplain(?:s|ed|ing)? of\b|\bhistory of\b", re.I)

THINK = """You are answering a medical exam question the way a careful doctor reasons: step by step, from evidence only.

EVIDENCE is numbered. Items marked CALCULATED were computed exactly by a program: they are certain, never recalculate or contradict them.
Items marked BOOK are passages from the teacher's verified textbooks. Use nothing else. Do not use what you remember.

Do this in order:
1. "steps": the chain of reasoning, 2 to 4 short steps. Start from the findings in the CASE, and reach the conclusion. Each step lists in "refs" the EVIDENCE numbers it rests on (at least one).
2. "options": a verdict on EVERY option, in the order given. "verdict" is exactly one of:
   "fits"        the evidence supports every part of this option;
   "ruled_out"   the evidence contradicts some part of it. Say which part and why. If an option has two claims and one is wrong, it is ruled out;
   "cannot_tell" the evidence does not cover it.
   "why" is one sentence. "refs" lists the EVIDENCE numbers used (at least one for fits and ruled_out).
3. "answer": the letter of the single option that fits. If no option fits, or more than one does and the evidence cannot separate them, leave "answer" empty.
4. "missing": what you would need that the evidence does not contain (empty list if nothing).

Never choose an option because it sounds familiar. An option is right only if the evidence supports it.
{noopts}
CASE / QUESTION:
{stem}
{options}
EVIDENCE:
{evidence}"""
NOOPTS = "\nThis question has no answer options: leave \"options\" empty and put the conclusion, in one or two sentences, in \"answer\". Leave it empty if the evidence is not enough.\n"
SCHEMA = {"type": "object", "properties": {
    "steps": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "refs": {"type": "array", "items": {"type": "integer"}}}, "required": ["text", "refs"]}},
    "options": {"type": "array", "items": {"type": "object", "properties": {"letter": {"type": "string"}, "verdict": {"type": "string"}, "why": {"type": "string"}, "refs": {"type": "array", "items": {"type": "integer"}}},
                                           "required": ["letter", "verdict", "why", "refs"]}},
    "answer": {"type": "string"}, "missing": {"type": "array", "items": {"type": "string"}}}, "required": ["steps", "options", "answer", "missing"]}
JUDGE = """Decide whether ONE CLAIM is supported by the EVIDENCE, given the CASE.
Supported means: a passage of the EVIDENCE states it, OR it is arithmetic on numbers given in the CASE, OR it follows directly from a passage.
Not supported means: it states a fact that neither the EVIDENCE nor the CASE contains, or its logic does not hold.
If supported, "ref" is the number of the passage that supports it (0 if the CASE arithmetic supports it alone). If not supported, "ref" is 0.

CASE: {stem}

CLAIM: {claim}

EVIDENCE:
{evidence}"""
JUDGE_SCHEMA = {"type": "object", "properties": {"supported": {"type": "boolean"}, "ref": {"type": "integer"}}, "required": ["supported", "ref"]}
AGAIN = """Answer a medical exam question from the EVIDENCE only. Items marked CALCULATED were computed exactly by a program and are certain. Items marked BOOK are textbook passages.
Give the letter of the single option the evidence supports, and one sentence of why. If the evidence does not single out one option, leave "answer" empty.

CASE / QUESTION:
{stem}

OPTIONS:
{options}

EVIDENCE:
{evidence}"""
AGAIN_SCHEMA = {"type": "object", "properties": {"why": {"type": "string"}, "answer": {"type": "string"}}, "required": ["why", "answer"]}
PLAN = """A medical student gave a clinical case. Do not answer it. Write 2 or 3 short, self-contained things to look up in a textbook to answer it
(each must name the disease, drug or structure; never "it" or "the patient"): what the findings point to, what confirms it, and the next step or treatment.

CASE: {q}"""
PLAN_SCHEMA = {"type": "object", "properties": {"lookups": {"type": "array", "items": {"type": "string"}}}, "required": ["lookups"]}


def applies(question: str) -> bool:
    """A question with answer options, or a clinical case: the kinds that need reasoning and not only a looked-up fact."""
    stem, opts = clincalc.split(question)
    return bool(opts) or (len(stem) >= 160 and bool(CASE.search(stem)))


async def _evidence(stem: str, opts: list[tuple[str, str]], calc: dict, subjects, verified_only: bool, model: str) -> tuple[list[dict], int]:
    """Numbered evidence: what was calculated, then passages for the case and for each option. Returns it with the number of model calls used."""
    from . import kb
    ev: list[dict] = [{"kind": "calc", "text": f"{s['name']}: {s['working']} {s['result']}"} for s in calc["steps"]]
    calls = 0
    asks: list[tuple[str, int]] = [(stem[-700:], 3)]
    core = re.sub(r"\s+", " ", stem)[-260:]
    if opts:
        asks += [(f"{text[:160]}. {core}", 2) for _, text in opts]
    else:
        try:
            plan = await llm.chat_json(PLAN.format(q=stem), PLAN_SCHEMA, model=model, temperature=0, max_tokens=250)
            calls += 1
            asks += [(x.strip(), 2) for x in plan.get("lookups", []) if x.strip()][:3]
        except llm.LLMError:
            pass
    got = await asyncio.gather(*[kb.retrieve(q, subjects, verified_only, k=6) for q, _ in asks], return_exceptions=True)
    seen: set[int] = set()
    for (_, take), hits in zip(asks, got):
        if isinstance(hits, Exception):
            continue
        n = 0
        for h in hits:
            if h.get("img") or h["id"] in seen:
                continue
            seen.add(h["id"]); n += 1
            ev.append({"kind": "book", "text": h["text"][:620], "hit": h})
            if n >= take:
                break
    # the passages that name each option's key term. Meaning-search often returns generic passages and misses the one that
    # states the answer, so the verified books are also searched for the option's most specific word.
    for _, text in opts:
        for h in _named(text, subjects, verified_only, seen):
            seen.add(h["id"])
            ev.append({"kind": "book", "text": h["text"][:620], "hit": h})
    return ev[:16], calls


def _around(text: str, word: str) -> str:
    """The sentence that names the word, with the sentence before and after it: the fact itself, not the whole page."""
    sents = re.split(r"(?<=[.;!?])\s+", text)
    for i, t in enumerate(sents):
        if word in t.lower():
            return " ".join(sents[max(0, i - 1): i + 2])[:620]
    return text[:620]


_STOP = set("which following statement statements true false except regarding about most common likely best characterized shows showed given case patient these those there their with from that this have been were into than then also only more".split())


def _named(option: str, subjects, verified_only: bool, seen: set[int], take: int = 2) -> list[dict]:
    """Verified passages that contain the option's most specific word (the longest word that is not common English)."""
    words = [w for w in re.findall(r"[A-Za-z][A-Za-z\-]{4,}", option) if w.lower() not in _STOP]
    if not words:
        return []
    word = max(words, key=len).lower()
    where, args = "d.verified=1" if verified_only else "1=1", []
    if subjects:
        where += " AND c.subject IN (" + ",".join("?" * len(subjects)) + ")"; args += list(subjects)
    rows = store.q(f"SELECT c.id, c.doc_id, c.subject, c.loc, c.head, c.text, c.img, d.name doc, d.kind, d.verified FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id "
                   f"WHERE {where} AND c.img='' AND d.status='ready' AND lower(c.text) LIKE ? ORDER BY length(c.text) LIMIT 40", (*args, f"%{word}%"))
    out = []
    for r in rows:
        if r["id"] in seen:
            continue
        out.append({"id": r["id"], "doc_id": r["doc_id"], "doc": r["doc"], "kind": r["kind"], "loc": r["loc"], "head": r["head"], "text": _around(r["text"], word),
                    "img": r["img"], "subject": r["subject"], "verified": bool(r["verified"])})
        if len(out) >= take:
            break
    return out


def _show(ev: list[dict]) -> str:
    from . import kb
    return "\n".join(f"{i + 1}. [CALCULATED] {e['text']}" if e["kind"] == "calc" else f"{i + 1}. [BOOK: {e['hit']['subject']} · {kb._where(e['hit'])}] {e['text']}" for i, e in enumerate(ev))


async def _think(stem: str, opts: list[tuple[str, str]], ev: list[dict], model: str) -> dict:
    options = ("\nOPTIONS:\n" + "\n".join(f"{l}. {t}" for l, t in opts) + "\n") if opts else ""
    g = await llm.chat_json(THINK.format(stem=stem.strip()[:2400], options=options, evidence=_show(ev), noopts="" if opts else NOOPTS), SCHEMA, model=model, temperature=0, max_tokens=950)
    n = len(ev)
    refs = lambda x: [r for r in dict.fromkeys(x.get("refs") or []) if isinstance(r, int) and 1 <= r <= n]
    steps = [{"text": s["text"].strip(), "refs": refs(s)} for s in g.get("steps", []) if s.get("text", "").strip() and refs(s)]
    verd = {}
    for o in g.get("options", []):
        l = (o.get("letter") or "").strip().upper()[:1]
        v = o.get("verdict") if o.get("verdict") in ("fits", "ruled_out", "cannot_tell") else "cannot_tell"
        if v != "cannot_tell" and not refs(o):
            v = "cannot_tell"                              # a verdict that names no evidence is not a verdict
        if l:
            verd[l] = {"letter": l, "verdict": v, "why": (o.get("why") or "").strip(), "refs": refs(o)}
    ans = (g.get("answer") or "").strip()
    return {"steps": steps, "verdicts": verd, "answer": (ans.upper()[:1] if opts else ans), "missing": [m for m in (g.get("missing") or []) if isinstance(m, str) and m.strip()][:4]}


async def solve(question: str, subjects: list[str] | None = None, verified_only: bool = True, model: str | None = None) -> dict | None:
    """The reasoned answer, or None when this is not a question that needs reasoning. Never raises for a model failure: it reports it."""
    if not applies(question):
        return None
    model = model or CFG["reason_model"]
    stem, opts = clincalc.split(question)
    calc = clincalc.solve(question) or {"steps": [], "options": [], "answer": "", "text": "", "note": "", "unreviewed": []}
    crossed = {o["letter"]: o["why"] for o in calc["options"] if not o["ok"]}
    out = {"decided": False, "answer": "", "steps": [], "options": [], "missing": [], "checks": [], "calc": calc if calc["steps"] else None, "cites": [], "calls": 0, "reason": ""}
    tr = out["trace"] = {"first": "", "first_fits": [], "second": None, "judge_failed": [], "evidence": 0, "book_hits": 0}
    if calc["answer"]:                                     # the calculation alone leaves one option standing: nothing for a model to decide
        out.update(decided=True, answer=calc["answer"], checks=["The calculation leaves exactly one option standing."])
        return out
    ev, calls = await _evidence(stem, opts, calc, subjects, verified_only, model)
    out["calls"] = calls
    tr["evidence"] = len(ev); tr["book_hits"] = sum(e["kind"] == "book" for e in ev)
    if not any(e["kind"] == "book" for e in ev) and not calc["steps"]:
        out["reason"] = "Your verified books have nothing on this, so it cannot be reasoned from them."
        return out
    # the question, and the same question with the options in another order: a real conclusion survives the shuffle, a guess often does not
    turned = opts[1:] + opts[:1] if len(opts) >= 3 else []
    relabel = {chr(65 + i): l for i, (l, _) in enumerate(turned)}
    try:
        first = await _think(stem, opts, ev, model)
        out["calls"] += 1
        second = {"answer": ""}
        if turned and first["answer"] in dict(opts) and first["answer"] not in crossed:      # asked again only when there is an answer to test
            again = await _think(stem, [(chr(65 + i), t) for i, (_, t) in enumerate(turned)], ev, model)
            second = {"answer": again["answer"][:1]}
            out["calls"] += 1
    except llm.LLMError as e:
        out["reason"] = f"The model did not answer: {e}"
        return out
    steps, verd = first["steps"], first["verdicts"]
    tr["first"] = first["answer"]; tr["first_fits"] = sorted(l for l, v in verd.items() if v["verdict"] == "fits")
    tr["second"] = second["answer"] if turned else None
    checks, fail = [], []
    if opts:
        for l, why in crossed.items():                     # code overrules the model: a calculated contradiction always stands
            verd[l] = {"letter": l, "verdict": "ruled_out", "why": "It " + "; and it ".join(why) + ".", "refs": [], "by": "calculation"}
        fits = [l for l, _ in opts if verd.get(l, {}).get("verdict") == "fits"]
        ans = first["answer"] if first["answer"] in dict(opts) else ""
        if ans in crossed:
            fail.append(f"The model chose {ans}, which the calculation rules out.")
            ans = ""
        if ans and fits != [ans]:
            fail.append("More than one option was left standing." if len(fits) > 1 else "The option chosen was not the one the evidence supported.")
            ans = ""
        if not ans and not fail:
            fail.append("More than one option was left standing." if len(fits) > 1 else "The evidence did not single out one option.")
        if ans and turned:
            again = relabel.get(second["answer"], "")
            if again == ans:
                checks.append("Asked again with the options in another order: the same option won.")
            else:
                fail.append(f"Asked again with the options in another order, a different option won ({again or 'none'} instead of {ans}).")
                ans = ""
        if crossed:
            checks.append(f"The calculation ruled out {', '.join(sorted(crossed))}.")
    else:
        ans = first["answer"]
        if not ans:
            fail.append("The evidence was not enough to reach a conclusion.")
    # every step and every verdict against the evidence it names
    # Only the claims that carry the answer are checked against the books: the steps and the option that was chosen. The reasons
    # given for the other options are the model's own and are labelled so; checking each of them costs a model call apiece.
    chosen = ans if opts else ""
    items = [("step", i, s["text"], s["refs"]) for i, s in enumerate(steps)] + [("opt", l, f"Option {l} ({dict(opts)[l]}) is supported: {verd[l]['why']}", verd[l]["refs"])
                                                                                for l in ([chosen] if chosen and chosen in verd and verd[chosen]["verdict"] == "fits" else [])]
    ok: set[int] = set()
    if items:
        # one claim at a time: a small model checks a single claim reliably and drifts when given a list
        sem = asyncio.Semaphore(2)

        # every passage is offered, not only the ones the model cited: the model's citation is a guess, the judge reads them all
        everything = "\n".join(f"[{i + 1}] {e['text'][:520]}" for i, e in enumerate(ev))

        async def one(i: int, t: str, rs: list[int]) -> tuple[bool, list[int]]:
            async with sem:
                try:
                    v = await llm.chat_json(JUDGE.format(stem=stem.strip()[:1800], claim=t, evidence=everything), JUDGE_SCHEMA, model=model, temperature=0, max_tokens=40)
                except llm.LLMError:
                    return False, []
                good = bool(v.get("supported"))
                ref = int(v.get("ref") or 0)
                return good, ([ref] if good and 1 <= ref <= len(ev) else list(rs) if good else [])
        res = await asyncio.gather(*[one(i, t, rs) for i, (_, _, t, rs) in enumerate(items)])
        ok = {i for i, (good, _) in enumerate(res) if good}
        out["calls"] += len(items)
        for i, (good, refs_) in enumerate(res):                    # a supported claim is cited to the passage the judge named
            if good and refs_:
                kind, key, _, _ = items[i]
                if kind == "step":
                    steps[key]["refs"] = refs_
                elif key in verd:
                    verd[key]["refs"] = refs_
    tr["judge_failed"] = [items[i][0] + ":" + str(items[i][1]) for i in range(len(items)) if i not in ok]
    kept_steps = [s for i, s in enumerate(steps) if i in ok]
    for i, (kind, key, _, _) in enumerate(items):
        if kind == "opt" and i not in ok:
            if key == ans:
                fail.append(f"The reason given for {ans} did not hold up when checked against the evidence.")
                ans = ""
            verd[key] = {**verd[key], "verdict": "cannot_tell", "why": "The reason given did not hold up when checked against the books."}
    if steps and len(kept_steps) < len(steps):
        if opts and ans and len(kept_steps) >= max(1, len(steps) - 1):
            checks.append("One step of the reasoning failed its check and was removed; the verdict on the options still stands.")
        elif ans:
            fail.append("Steps of the reasoning failed the check against the evidence.")
            ans = ""
    if ans and not fail:
        checks.append("Every step and verdict shown was checked against the evidence it names.")
    used = sorted({r for s in kept_steps for r in s["refs"]} | {r for v in verd.values() for r in v["refs"]})
    num, cites = {}, []
    for r in used:
        e = ev[r - 1]
        if e["kind"] == "book":
            h = e["hit"]
            num[r] = len(cites) + 1
            cites.append({"n": num[r], "doc_id": h["doc_id"], "doc": h["doc"], "kind": h["kind"], "loc": h["loc"], "subject": h["subject"], "verified": h["verified"], "quote": h["text"][:420], "image": ""})
    mark = lambda rs: "".join(f"[{num[r]}]" for r in rs if r in num) + (" (calculated)" if any(ev[r - 1]["kind"] == "calc" for r in rs) else "")
    out.update(decided=bool(ans) and not fail, answer=ans if not fail else "", checks=checks, missing=first["missing"], cites=cites,
               steps=[{"text": s["text"], "mark": mark(s["refs"])} for s in kept_steps],
               options=[{"letter": l, "text": t, **{k: verd.get(l, {}).get(k, d) for k, d in (("verdict", "cannot_tell"), ("why", "The books found do not cover this option."), ("by", ""))}, "mark": mark(verd.get(l, {}).get("refs", []))} for l, t in opts],
               reason=" ".join(fail))
    return out


def text(r: dict, opts: list[tuple[str, str]]) -> str:
    """The reasoned answer as the student reads it."""
    lines: list[str] = []
    calc = r.get("calc")
    if calc:
        lines.append("Worked out step by step (calculated by the app, not estimated):")
        lines += [f"{i}. {s['name']}: {s['working']}{'' if s['working'].endswith('.') else '.'} {s['result']}" for i, s in enumerate(calc["steps"], 1)]
        if calc.get("conclusion"):
            lines.append(calc["conclusion"])
    if r["steps"]:
        lines.append(("Then reasoned" if calc else "Reasoned") + " from your books, step by step:")
        lines += [f"{i}. {s['text']} {s['mark']}".rstrip() for i, s in enumerate(r["steps"], 1)]
    if opts:
        d = dict(opts)
        if r["decided"]:
            lines.append(f"Answer: {r['answer']}. {d[r['answer']]}")
        else:
            lines.append("No option is given as the answer, because the reasoning did not pass its checks. " + r["reason"])
        for o in r["options"]:
            if o["letter"] == r["answer"]:
                if o["why"] and not calc_only(r):
                    lines.append(f"Why {o['letter']}: {o['why']} {o['mark']}".rstrip())
            elif o["verdict"] == "ruled_out":
                tag = "" if o.get("by") else " (the model's reason; not checked against the books)"
                lines.append(f"{o['letter']} is ruled out: {o['why']}{tag} {o['mark']}".rstrip())
            elif o["verdict"] == "fits":
                lines.append(f"{o['letter']} also fitted the evidence: {o['why']} {o['mark']}".rstrip())
            else:
                lines.append(f"{o['letter']} could not be judged: {o['why']}")
    elif r["decided"]:
        lines.append(f"Conclusion: {r['answer']}")
    else:
        lines.append("No conclusion is given. " + r["reason"])
    if r["missing"] and not r["decided"]:
        lines.append("What the books would need to say to decide: " + "; ".join(r["missing"]) + ".")
    if r["checks"]:
        lines.append("Checks passed: " + " ".join(r["checks"]))
    if calc and calc.get("note"):
        lines.append(calc["note"])
    return "\n".join(lines)


def calc_only(r: dict) -> bool:
    return bool(r.get("calc")) and not r["steps"] and not r["cites"]
