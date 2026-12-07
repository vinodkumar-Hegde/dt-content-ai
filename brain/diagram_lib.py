"""The teaching diagrams the board draws (content/diagrams/*.json, built by tools/build_diagram_templates.py).

A diagram has named parts as vector outlines. The board picks the one that fits the topic and draws it stroke by stroke, labelling each part.
"""
from __future__ import annotations

import json
import re

from .config import ROOT

DIR = ROOT / "content" / "diagrams"
_cache: dict[str, dict] = {}


def _load() -> dict[str, dict]:
    if not _cache or len(_cache) != len(list(DIR.glob("*.json"))):
        _cache.clear()
        for f in sorted(DIR.glob("*.json")):
            try:
                d = json.loads(f.read_text())
                _cache[d["id"]] = d
            except (OSError, ValueError, KeyError):
                continue
    return _cache


def match(topic: str) -> dict | None:
    """The diagram whose keywords best fit the topic, or None. Longer keyword matches win."""
    t = " " + re.sub(r"[^a-z0-9' ]+", " ", topic.lower()) + " "
    best, score = None, 0
    for d in _load().values():
        for k in d.get("keywords", []):
            kk = " " + k.lower() + " "
            if kk in t or (k.lower() + "s ") in t.lstrip():
                if len(k) > score:
                    best, score = d, len(k)
    # an anatomy diagram does not fit a question about a disease or its treatment ("heart failure" is not "the heart"), unless the match is a specific phrase
    if best and " " not in max((k for k in best.get("keywords", []) if (" " + k.lower() + " ") in t or (k.lower() + "s ") in t.lstrip()), key=len, default="") \
            and re.search(r"failure|infarct|disease|syndrome|treatment|manage|pathophys|shock|arrest|murmur|hypertens|cancer|carcinoma|tumou?r|infection|fracture|injur|palsy|diagnos|drug|pharmac|therap|ischaem|ischem|attack|surgery", t) \
            and not re.search(r"anatomy|structure|diagram|parts of|labell?ed", t):
        return None
    return best


def listing() -> list[dict]:
    return [{"id": d["id"], "title": d["title"], "parts": len(d["parts"])} for d in _load().values()]


SYSTEMS = ["Cardiovascular", "Respiratory", "Digestive", "Urinary", "Reproductive", "Endocrine", "Nervous", "Special senses", "Integumentary", "Musculoskeletal", "Lymphatic", "Head and neck", "Cell biology", "Other"]
_PATH_OK = set("MLHVCSQTAZmlhvcsqtaz0123456789 .,-")


def full() -> list[dict]:
    _cache.clear()
    return sorted(_load().values(), key=lambda x: (SYSTEMS.index(x.get("system", "Other")) if x.get("system", "Other") in SYSTEMS else 99, x["title"]))


def _write(obj: dict) -> None:
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / f"{obj['id']}.json").write_text(json.dumps(obj, indent=1))
    _cache.clear()


def save_edit(diagram_id: str, title: str, system: str, keywords: list[str], parts: list[dict]) -> dict:
    """Faculty edits: title, system, matching keywords, and the names and notes of the parts. The shapes stay as drawn. The file is then protected from the rebuild."""
    f = DIR / f"{re.sub(r'[^a-z0-9-]', '', diagram_id)}.json"
    if not f.is_file():
        raise LookupError("No such diagram.")
    obj = json.loads(f.read_text())
    obj["title"] = title.strip()[:120] or obj["title"]
    obj["system"] = system if system in SYSTEMS else obj.get("system", "Other")
    obj["keywords"] = [k.strip().lower()[:60] for k in keywords if k.strip()][:40] or obj["keywords"]
    for p, edit in zip(obj["parts"], parts):
        p["name"] = str(edit.get("name", p["name"])).strip()[:60] or p["name"]
        p["note"] = str(edit.get("note", "")).strip()[:200]
    obj["locked"] = True
    _write(obj)
    return obj


def import_json(raw: dict) -> dict:
    """A faculty-made diagram: a title, keywords, a viewBox and parts with outline paths. Checked before it is kept."""
    try:
        vb = [float(x) for x in raw["viewBox"]]
        if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0:
            raise ValueError
        parts = []
        for p in raw["parts"][:40]:
            dd = str(p.get("d", "")).strip()
            if dd and (not set(dd) <= _PATH_OK or len(dd) > 6000):
                raise ValueError(f"The outline of '{p.get('name')}' uses something other than SVG path commands.")
            parts.append({"name": str(p["name"]).strip()[:60], "d": dd, "ax": float(p["ax"]), "ay": float(p["ay"]), "note": str(p.get("note", ""))[:200]})
        if len(parts) < 2:
            raise ValueError("A diagram needs at least two parts.")
        det = [str(x) for x in raw.get("details", [])[:40] if set(str(x)) <= _PATH_OK]
        slug = re.sub(r"[^a-z0-9]+", "-", str(raw.get("id") or raw["title"]).lower()).strip("-")[:50]
        if not slug:
            raise ValueError("Give the diagram an id or a title.")
        obj = {"id": slug, "title": str(raw["title"]).strip()[:120], "system": raw.get("system") if raw.get("system") in SYSTEMS else "Other",
               "keywords": [str(k).strip().lower()[:60] for k in raw.get("keywords", []) if str(k).strip()][:40] or [str(raw["title"]).lower()], "viewBox": vb, "parts": parts, "details": det, "locked": True}
    except (KeyError, TypeError) as e:
        raise ValueError(f"The file is missing {e}. It needs id or title, viewBox, parts (name, d, ax, ay).")
    _write(obj)
    return obj
