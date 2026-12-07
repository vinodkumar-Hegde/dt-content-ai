"""2-D diagrams of every body system, brought into the picture library from Wikimedia Commons.

Only files under a licence that allows reuse are taken (public domain, CC0, CC BY, CC BY-SA); the licence, the author and the page each
came from are stored with the picture and shown as its credit. Every imported picture arrives as "unreviewed": a search engine chose it,
not a doctor, so a person approves or rejects each one in the picture library before students see it.
"""
from __future__ import annotations

import asyncio
import re
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from . import library, webdraft
from .memory import store

SYSTEMS = [
    ("Skeletal system", "Anatomy", ["human skeleton diagram", "long bone structure diagram", "synovial joint diagram", "vertebral column regions diagram"]),
    ("Muscular system", "Anatomy", ["human muscles diagram", "muscles of the human body posterior", "skeletal muscle fiber sarcomere diagram"]),
    ("Cardiovascular system", "Anatomy", ["heart anatomy diagram", "human circulatory system diagram", "coronary arteries diagram", "cardiac conduction system diagram"]),
    ("Respiratory system", "Anatomy", ["respiratory system diagram", "alveolus gas exchange diagram", "larynx anatomy diagram", "lung lobes bronchial tree diagram"]),
    ("Digestive system", "Anatomy", ["digestive system diagram", "stomach anatomy diagram", "liver gallbladder pancreas bile ducts diagram", "small intestine villus diagram"]),
    ("Urinary system", "Anatomy", ["urinary system diagram", "kidney anatomy section diagram", "nephron diagram"]),
    ("Nervous system", "Anatomy", ["human brain lateral view diagram", "brain sagittal section diagram", "spinal cord cross section diagram", "neuron diagram", "autonomic nervous system diagram"]),
    ("Endocrine system", "Physiology", ["endocrine glands human diagram", "pituitary gland hormones diagram", "thyroid gland anatomy diagram", "adrenal gland zones diagram"]),
    ("Lymphatic and immune system", "Anatomy", ["lymphatic system diagram", "lymph node structure diagram", "spleen structure diagram"]),
    ("Male reproductive system", "Anatomy", ["male reproductive system diagram", "testis section diagram"]),
    ("Female reproductive system", "Anatomy", ["female reproductive system diagram", "ovary follicle development diagram", "menstrual cycle hormones diagram"]),
    ("Integumentary system", "Anatomy", ["skin layers diagram", "hair follicle diagram"]),
    ("Eye and ear", "Anatomy", ["eye anatomy diagram", "ear anatomy diagram", "retina layers diagram", "cochlea cross section diagram"]),
]
PER_QUERY = 2
_OTHER_LANG = re.compile(r"(?:[-_ (.](?:ar|es|fr|de|ru|pt|it|pl|uk|zh|ja|hi|bn|ca|tr|nl|fa|he|ko|cs|sv|id|vi|th|el|hu|ro|sr|hr|bg|da|fi|no|lt|lv|et|sk|sl|ta|te|ml|mr|gu|kn|pa|ur|eu|gl|az|ka|hy|kk|uz|ms|tl)[)_ .-])", re.I)
_job = {"running": False, "system": "", "done": 0, "total": len(SYSTEMS), "added": 0, "skipped": 0, "error": "", "finished": 0.0}


_GENERIC = set("diagram human labeled labelled system anatomy structure section cross view regions development hormones layers body lobes long small nearby organs gland glands".split())
_SHORT_OK = {"en", "eye", "ear", "leg", "arm", "rib", "hip", "jaw", "gut", "svg", "png", "jpg"}


def _fits(title: str, query: str, width: int = 9999) -> bool:
    """Is this Commons file a usable diagram for what was searched? The title must be in English, must name the thing searched for
    (so "digestive system" never brings a limpet), and must not be a blank, an animal plate, a molecule, or a reporting chart."""
    t = re.sub(r"\.(svg|png|jpe?g|gif|webp|tiff?)$", "", re.sub(r"^File:", "", title.strip()), flags=re.I).strip()      # the name without "File:" and without its type
    if re.search(r"\b(kurdish|latin|deutsch|german|french|spanish|arabic|hindi|russian|esp|x-old)\b|-(jp|de|fr|es|ru|ar)\b", t, re.I):
        return False
    if width < 700 or not t.isascii() or _OTHER_LANG.search(t + " "):
        return False
    end = re.search(r"[ _\-]([a-z]{2,3})$", t)
    if end and end.group(1) not in _SHORT_OK:              # "… ku", "… cy", "… mn": the same diagram with labels in another language
        return False
    if re.search(r"\b(icon|logo|blank|unlabel\w*|without text|no labels?|no text|numbered|animation|pdb|protein|cytology|reporting|reflex|histolog\w*)\b", t, re.I):
        return False
    if re.search(r"\b(bird|animal|animals|fish|insect|frog|horse|dog|cat|cow|pig|rat|mouse|chicken|plant|leaf|worm|snail|shark|reptile|mammal|sheep|rabbit|bee|spider|limpet|amphipod|anteater|mollus\w*)s?\b", t, re.I):
        return False
    must = [w for w in re.findall(r"[a-z]{4,}", query.lower()) if w not in _GENERIC]
    low = t.lower()
    return not must or any(w[:5] in low for w in must)


def _usable(hit: dict, query: str = "") -> bool:
    return _fits(hit["title"], query, hit.get("width") or 0)


def tidy() -> int:
    """Pictures an earlier, looser import brought in that the present rules would refuse are marked rejected, so nobody has to do it by hand."""
    n = 0
    for r in store.q("SELECT id, title, topic FROM images WHERE kind='diagram' AND status='unreviewed' AND source_url LIKE '%commons.wikimedia.org%' AND section IN (" + ",".join("?" * len(SYSTEMS)) + ")", [x[0] for x in SYSTEMS]):
        if not _fits(r["title"], r["topic"]):
            store.x("UPDATE images SET status='rejected', note='Refused by the importer: not a usable human-anatomy diagram for this search' WHERE id=?", (r["id"],)); n += 1
    return n


async def _import_one(title: str, system: str, subject: str, topic: str) -> bool:
    r = await webdraft._web.get("https://commons.wikimedia.org/w/api.php", params={"action": "query", "titles": title, "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": 1200, "format": "json"})
    info = (next(iter(r.json()["query"]["pages"].values())).get("imageinfo") or [{}])[0]
    m = webdraft._meta(info)
    page = info.get("descriptionurl", "")
    if not info.get("thumburl") or not page or not webdraft._OPEN.search(m["licence"]):
        return False
    name0 = re.sub(r"^File:", "", title).rsplit(".", 1)[0].replace("_", " ")[:120]
    if store.q("SELECT 1 FROM images WHERE source_url=? OR (kind='diagram' AND section=? AND title=?)", (page, system, name0)):
        return False                                     # already in the library (or the same diagram under another file type)
    img = await webdraft._web.get(info["thumburl"])
    if img.status_code != 200 or len(img.content) < 8000:
        return False
    ext = info["thumburl"].split("?")[0].rsplit(".", 1)[-1].lower()
    if ext not in ("png", "jpg", "jpeg", "webp", "gif"):
        return False
    name = re.sub(r"^File:", "", title).rsplit(".", 1)[0].replace("_", " ")[:120]
    cur = store.x("INSERT OR IGNORE INTO images(kind,subject,section,topic,title,caption,licence,author,source_url,file,status,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  ("diagram", subject, system, topic, name, m["about"], m["licence"], m["author"], page, "", "unreviewed", time.time()))
    if not cur.rowcount:
        return False
    iid = cur.lastrowid
    library.DIR.mkdir(parents=True, exist_ok=True)
    fname = f"{iid}.{ext}"
    (library.DIR / fname).write_bytes(img.content)
    store.x("UPDATE images SET file=? WHERE id=?", (fname, iid))
    return True


async def import_all(only: list[str] | None = None) -> None:
    if _job["running"]:
        return
    todo = [s for s in SYSTEMS if not only or s[0] in only]
    _job.update(running=True, system="", done=0, total=len(todo), added=0, skipped=0, error="", missed=0, tidied=tidy())
    try:
        for system, subject, queries in todo:
            _job["system"] = system
            for q in queries:
                hits = []
                for wait in (0, 6, 15, 30):                # Commons answers "slow down" with a page that is not data: wait and ask again
                    await asyncio.sleep(wait)
                    try:
                        hits = [h for h in await webdraft.commons_search(q, 24) if _usable(h, q)]
                        break
                    except Exception as e:
                        _job["error"] = f"Wikimedia Commons asked the app to slow down ({e.__class__.__name__}); it is waiting and trying again."
                else:
                    _job["missed"] = _job.get("missed", 0) + 1
                got = 0
                for h in hits:
                    if got >= PER_QUERY:
                        break
                    try:
                        ok = await _import_one(h["title"], system, subject, re.sub(r"\s*(labeled|labelled)?\s*diagram$", "", q).strip().capitalize())
                    except Exception:
                        ok = False
                    got += int(ok); _job["added"] += int(ok); _job["skipped"] += int(not ok)
                    await asyncio.sleep(1.5)             # be a polite visitor
                await asyncio.sleep(2.0)
            _job["done"] += 1
    finally:
        if not _job.get("missed"):
            _job["error"] = ""
        else:
            _job["error"] = f"{_job['missed']} searches got no answer from Wikimedia Commons. Press the button again later to fill those in."
        _job.update(running=False, system="", finished=time.time())


def status() -> dict:
    per = {r["section"]: dict(r) for r in store.q("SELECT section, SUM(status<>'rejected') n, SUM(status='approved') ok, SUM(status='unreviewed') wait FROM images WHERE kind='diagram' AND section IN ("
                                                    + ",".join("?" * len(SYSTEMS)) + ") GROUP BY section", [s[0] for s in SYSTEMS])}
    return {"job": dict(_job), "systems": [{"system": s[0], "subject": s[1], "pictures": (per.get(s[0]) or {}).get("n", 0), "approved": (per.get(s[0]) or {}).get("ok", 0) or 0, "waiting": (per.get(s[0]) or {}).get("wait", 0) or 0} for s in SYSTEMS],
            "library": {"total": store.q("SELECT COUNT(*) FROM images")[0][0], "waiting": store.q("SELECT COUNT(*) FROM images WHERE status='unreviewed'")[0][0]}}


router = APIRouter()


@router.get("/api/admin/library/systems")
def r_status():
    return status()


@router.post("/api/admin/library/systems/import")
async def r_import():
    if not _job["running"]:
        asyncio.create_task(import_all())
    return {"started": True}


# ---------------------------------------------------------------- the Diagram library page: one screen, eight at a time
if not any(r["name"] == "reviewed_by" for r in store.q("PRAGMA table_info(images)")):
    store.x("ALTER TABLE images ADD COLUMN reviewed_by TEXT DEFAULT ''")


@router.get("/api/admin/library/review")
def r_review_list(status: str = "unreviewed", subject: str = "", section: str = "", q: str = "", offset: int = 0):
    where, args = "1=1", []
    for col, val in (("subject", subject), ("section", section)):
        if val:
            where += f" AND {col}=?"; args.append(val)
    if q.strip():
        where += " AND lower(title||' '||caption||' '||topic) LIKE ?"; args.append(f"%{q.strip().lower()}%")
    counts = {r["status"]: r["n"] for r in store.q(f"SELECT status, COUNT(*) n FROM images WHERE {where} GROUP BY status", args)}
    total = counts.get(status, 0)
    rows = [dict(r) for r in store.q(f"SELECT * FROM images WHERE {where} AND status=? ORDER BY subject, section, topic, id LIMIT 8 OFFSET ?", (*args, status, max(0, offset)))]
    return {"counts": {k: counts.get(k, 0) for k in ("unreviewed", "approved", "rejected")}, "total": total, "offset": offset, "items": rows,
            "subjects": [r[0] for r in store.q("SELECT DISTINCT subject FROM images WHERE subject<>'' ORDER BY 1")],
            "sections": [r[0] for r in store.q("SELECT DISTINCT section FROM images WHERE section<>''" + (" AND subject=?" if subject else "") + " ORDER BY 1", ([subject] if subject else []))]}


class LibReviewIn(BaseModel):
    status: str
    reviewer: str = ""
    title: str | None = None
    caption: str | None = None


@router.post("/api/admin/library/review/{image_id}")
def r_review_one(image_id: int, body: LibReviewIn):
    if body.status not in ("unreviewed", "approved", "rejected"):
        raise HTTPException(400, "Choose approve, reject or back to waiting.")
    if body.status == "approved" and len(body.reviewer.strip()) < 2:
        raise HTTPException(400, "Give the name of the person who checked this picture.")
    if not store.q("SELECT 1 FROM images WHERE id=?", (image_id,)):
        raise HTTPException(404, "That picture was not found.")
    store.x("UPDATE images SET status=?, reviewed_by=? WHERE id=?", (body.status, body.reviewer.strip()[:60] if body.status != "unreviewed" else "", image_id))
    if body.title is not None and body.title.strip():
        store.x("UPDATE images SET title=? WHERE id=?", (body.title.strip()[:160], image_id))
    if body.caption is not None:
        store.x("UPDATE images SET caption=? WHERE id=?", (body.caption.strip()[:600], image_id))
    return {"ok": True}
