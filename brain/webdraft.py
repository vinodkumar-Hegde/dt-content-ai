"""Drafting help for the content editor, so faculty do not start from a blank page.

- draft(): reads the open-licensed Wikipedia articles for a subtopic, has the local model rearrange them into
  short teaching sections (source only, nothing added), and adds real exam questions from the question bank.
- commons_search() / commons_import(): finds openly licensed pictures on Wikimedia Commons and stores a copy with its credit.
- labels(): proposes the structures worth pinning on a picture; the editor then places each with one click.

Everything it produces is a DRAFT in the editor. Nothing is published until a person reviews and publishes it.
This is the only part of the system that uses the internet, and only when an admin presses the button.
"""
from __future__ import annotations

import json
import re

import httpx

from . import library, llm, modules, sources, validated
from .config import CFG
from .memory import store

_UA = {"User-Agent": "MedContentEditor/1.0 (local content drafting tool)"}
_web = httpx.AsyncClient(timeout=httpx.Timeout(40, connect=8), headers=_UA, follow_redirects=True)
_OPEN = re.compile(r"public domain|^pd\b|cc0|cc[ -]by(?:[ -]sa)?[ -]?\d", re.I)

DRAFT_SCHEMA = {"type": "object", "properties": {
    "simple": {"type": "string"},
    "sections": {"type": "array", "items": {"type": "object", "properties": {"title": {"type": "string"}, "body": {"type": "string"}}, "required": ["title", "body"]}},
    "clinical": {"type": "string"}, "high_yield": {"type": "array", "items": {"type": "string"}}},
    "required": ["simple", "sections", "clinical", "high_yield"]}
DRAFT_PROMPT = """You are a senior medical professor writing a study module on "{name}" ({subject}: {topic}) for MBBS students.
Use ONLY the facts in the SOURCE below; do not add anything from your own knowledge, and leave out whatever the source does not cover.
Write in your own plain words, never copying sentences.

Return:
- simple: 2 sentences a beginner understands.
- sections: 4 to 6 sections in the order a student should learn them. Each has a short title and a body of 60-120 words in Markdown: short paragraphs or "- " bullets, with **bold** on the terms examiners ask.
- clinical: 60-120 words of clinical correlation found in the source (empty if the source has none).
- high_yield: 5 to 8 one-line facts.

SOURCE:
{source}"""


def _title_ok(title: str, name: str) -> bool:
    """A search hit is used only when its title says the same thing as the subtopic name (every word of the name appears in the title)."""
    want = {w[:6] for w in re.findall(r"[a-z]{3,}", name.lower())}
    have = {w[:6] for w in re.findall(r"[a-z]{3,}", title.lower())}
    return bool(want) and want <= have


def _page(p: dict) -> dict:
    return {"title": p["title"] + " - Wikipedia", "url": "https://en.wikipedia.org/wiki/" + p["title"].replace(" ", "_"), "licence": "CC BY-SA 4.0",
            "text": re.sub(r"\n{3,}", "\n\n", p.get("extract", ""))}


async def wiki(query: str, n: int = 3, exact: str = "") -> list[dict]:
    """Open-licensed Wikipedia text. With `exact`, the article of that very name is fetched first (redirects followed), so
    "Rheumatic heart disease" is never written from an article about something merely related. Search hits are kept only if
    their title matches the name."""
    common = {"action": "query", "prop": "extracts", "explaintext": 1, "format": "json", "redirects": 1}
    if exact:
        r = await _web.get("https://en.wikipedia.org/w/api.php", params={**common, "titles": exact})
        pages = [p for p in (r.json().get("query", {}).get("pages", {}) or {}).values() if "missing" not in p and len(p.get("extract", "")) > 400]
        if pages:
            return [_page(pages[0])]
    r = await _web.get("https://en.wikipedia.org/w/api.php", params={**common, "generator": "search", "gsrsearch": query, "gsrlimit": n, "exlimit": n})
    pages = sorted((r.json().get("query", {}).get("pages", {}) or {}).values(), key=lambda p: p.get("index", 9))
    return [_page(p) for p in pages if len(p.get("extract", "")) > 400 and (not exact or _title_ok(p["title"], exact))]


async def draft(sub_id: int) -> None:
    """Background job: fills an (empty or partly written) subtopic with a first draft. Progress shows in the shared job list."""
    sub = modules.get(sub_id)
    key = f"draft-{sub_id}"
    job = validated.jobs[key] = {"id": key, "name": sub["name"], "stage": "Reading open-licensed sources", "done": 0, "total": 3, "topics": 0, "skipped": 0, "finished": False, "error": ""}
    try:
        hits = [h for h in await sources.search(sub["subject"], f"{sub['name']} {sub['topic']}", 8) if h["score"] >= sources.MIN_SIM]
        if len(hits) >= 2:                                         # the admin's own sources come first
            job["stage"] = "Reading your uploaded sources"
            source = "\n\n".join(f"## {h['source']}\n{h['text']}" for h in hits)[:11000]
            pages = [{"title": s, "url": "", "licence": "uploaded by admin"} for s in sorted({h["source"] for h in hits})]
        else:                                                      # nothing relevant uploaded: open-licensed Wikipedia articles
            pages = await wiki(f"{sub['name']} {sub['topic']} anatomy" if sub["subject"] == "Anatomy" else f"{sub['name']} {sub['subject']}", exact=sub["name"])
            if not pages:
                raise ValueError("Nothing was found for this name in your sources or on Wikipedia. Upload a source for this subject, or try a simpler name.")
            source = "\n\n".join(f"## {p['title']}\n{p['text'][:5200]}" for p in pages)[:11000]
        job.update(stage="Waiting for the language model", done=1)
        async with validated._pipeline:
            job["stage"] = "Writing the sections from the sources"
            out = await llm.chat_json(DRAFT_PROMPT.format(name=sub["name"], subject=sub["subject"], topic=sub["topic"], source=source), DRAFT_SCHEMA,
                                      model=CFG.get("transform_model") or CFG["reason_model"], temperature=0.1, max_tokens=2200)
        blocks = [b for b in sub["blocks"]]
        if out.get("simple"):
            blocks.append({"kind": "text", "title": "In simple words", "body": out["simple"]})
        blocks += [{"kind": "text", "title": s["title"], "body": s["body"]} for s in out.get("sections", []) if s.get("body")]
        if out.get("clinical"):
            blocks.append({"kind": "text", "title": "Clinical correlation", "body": out["clinical"]})
        if out.get("high_yield"):
            blocks.append({"kind": "text", "title": "High-yield points", "body": "\n".join("- " + x for x in out["high_yield"])})
        job.update(stage="Linking real exam questions", done=2)
        ids = validated.link_mcqs(sub["name"], 4)
        for q in (store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids) if ids else []):
            opts = json.loads(q["options"])
            keys = [o[0] for o in opts]
            if q["answer"] in keys:
                blocks.append({"kind": "qa", "type": "mcq", "q": q["stem"], "options": [o[1] for o in opts], "answer": keys.index(q["answer"]),
                               "explain": re.sub(r"\s+", " ", q["explanation"] or "")[:600]})
        modules.save(sub_id, blocks=blocks, sources=[{k: p[k] for k in ("title", "url", "licence")} for p in pages])
        job.update(stage="Draft ready: review every line before publishing", done=3, topics=1)
    except Exception as e:
        job.update(stage="Failed", error=f"{e.__class__.__name__}: {e}"[:220])
    job["finished"] = True


def _meta(info: dict) -> dict:
    ext = info.get("extmetadata") or {}
    strip = lambda k: re.sub(r"<[^>]+>", "", (ext.get(k) or {}).get("value", "") or "").strip()
    return {"licence": strip("LicenseShortName"), "author": strip("Artist")[:80] or "Unknown author", "about": strip("ImageDescription")[:240]}


async def commons_search(q: str, n: int = 18) -> list[dict]:
    r = await _web.get("https://commons.wikimedia.org/w/api.php", params={"action": "query", "generator": "search", "gsrsearch": q + " filetype:bitmap|drawing", "gsrnamespace": 6,
                                                                         "gsrlimit": n, "prop": "imageinfo", "iiprop": "url|extmetadata|size", "iiurlwidth": 320, "format": "json"})
    out = []
    for p in sorted((r.json().get("query", {}).get("pages", {}) or {}).values(), key=lambda p: p.get("index", 99)):
        info = (p.get("imageinfo") or [{}])[0]
        m = _meta(info)
        if info.get("thumburl") and _OPEN.search(m["licence"]):       # only licences that allow reuse
            out.append({"title": p["title"], "thumb": info["thumburl"], "width": info.get("width"), **m})
    return out


async def commons_import(title: str) -> dict:
    r = await _web.get("https://commons.wikimedia.org/w/api.php", params={"action": "query", "titles": title, "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 960, "format": "json"})
    info = (next(iter(r.json()["query"]["pages"].values())).get("imageinfo") or [{}])[0]
    m = _meta(info)
    if not info.get("thumburl") or not _OPEN.search(m["licence"]):
        raise ValueError("That file is not under a licence that allows reuse.")
    img = await _web.get(info["thumburl"])
    if img.status_code != 200:
        raise ValueError(f"Wikimedia Commons refused the download ({img.status_code}). Try again in a minute.")
    ext = info["thumburl"].split("?")[0].rsplit(".", 1)[-1].lower()            # the thumbnail's own type (an SVG is served as PNG)
    name = re.sub(r"^File:", "", title).rsplit(".", 1)[0] + "." + ext
    saved = modules.save_media(name, img.content)
    return {**saved, "caption": m["about"], "credit": f"{m['author']} · {m['licence']} · Wikimedia Commons", "source_url": info.get("descriptionurl", "")}


LABEL_SCHEMA = {"type": "object", "properties": {"labels": {"type": "array", "items": {"type": "object", "properties": {"label": {"type": "string"}, "note": {"type": "string"}}, "required": ["label", "note"]}}}, "required": ["labels"]}


async def labels(caption: str, context: str) -> list[dict]:
    """Structures worth pinning on a picture, taken from its caption and the module's own text. The admin places them."""
    out = await llm.chat_json(
        "A medical teacher will mark structures on a picture for students. From the picture's caption and the lesson text below, list 5 to 8 structures "
        "that such a picture shows and that students must identify. For each give its name and one short line on why it matters, using only the lesson text. "
        f"\n\nPICTURE CAPTION: {caption}\n\nLESSON TEXT:\n{context[:5000]}", LABEL_SCHEMA, model=CFG["fast_model"], temperature=0.1, max_tokens=500)
    return [{"label": str(x.get("label", "")).strip()[:80], "note": str(x.get("note", "")).strip()[:200]} for x in out.get("labels", []) if str(x.get("label", "")).strip()][:10]


def question_blocks(name: str, n: int = 4) -> list[dict]:
    """Real exam questions (with answer keys) about a subtopic, as ready-made question blocks."""
    ids = validated.link_mcqs(name, n)
    out = []
    for q in (store.q(f"SELECT * FROM questions WHERE id IN ({','.join('?' * len(ids))})", ids) if ids else []):
        opts = json.loads(q["options"])
        keys = [o[0] for o in opts]
        if q["answer"] in keys:
            out.append({"kind": "qa", "type": "mcq", "q": q["stem"], "options": [o[1] for o in opts], "answer": keys.index(q["answer"]),
                        "explain": re.sub(r"\s+", " ", q["explanation"] or "")[:600]})
    return out


def library_pictures(q: str, n: int = 18) -> list[dict]:
    return [{"id": r["id"], "title": r["topic"], "caption": r["caption"], "licence": r["licence"], "file": r["file"]} for r in library.find(q, n)]


def import_library_picture(image_id: int) -> dict:
    r = store.q("SELECT * FROM images WHERE id=?", (image_id,))
    if not r:
        raise ValueError("That picture is no longer in the library.")
    r = dict(r[0])
    raw = (library.DIR / r["file"]).read_bytes()
    saved = modules.save_media(r["file"], raw)
    return {**saved, "caption": (r["caption"] or r["topic"])[:300], "credit": f"{r['author'] or 'Unknown author'} · {r['licence']}", "source_url": r["source_url"] or ""}
