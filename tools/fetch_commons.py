"""Find and add real, openly licensed images from Wikimedia Commons to the Brain image library.

Search (shows title, licence, size, author):
    python tools/fetch_commons.py "inferior myocardial infarction ECG" --n 8
Download one and register it (file goes to memory/library/, row to the `images` table with licence,
author and the Commons page URL; only Public domain / CC0 / CC BY / CC BY-SA are accepted):
    python tools/fetch_commons.py --get "File:Name.jpg" --kind ecg --subject Medicine --topic "inferior STEMI" \
        --title "Inferior STEMI ECG" --caption "What it honestly shows" [--width 1600] [--id cx-inf-ecg]
Always LOOK at the downloaded picture before using it in a case. Run from the project root.
"""
from __future__ import annotations

import argparse, html, json, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
API = "https://commons.wikimedia.org/w/api.php"
UA = {"User-Agent": "brain-edu-bot/1.0 (medical education tool)"}
OK = re.compile(r"^(public domain|cc0|pdm|cc by(-sa)? \d)", re.I)


def call(**p) -> dict:
    url = API + "?" + urllib.parse.urlencode({**p, "format": "json"})
    for wait in (0, 4, 10, 25):
        time.sleep(wait)
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40))
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
    raise SystemExit("Commons is rate limiting; try again in a minute")


def download(url: str) -> bytes:
    url = url.split("?")[0]
    for wait in (0, 8, 20, 45):
        time.sleep(wait)
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=90).read()
        except urllib.error.HTTPError as e:
            if e.code != 429:
                raise
    raise SystemExit("download rate limited; try again in a minute")


def info(d: dict) -> list[dict]:
    out = []
    for p in (d.get("query", {}).get("pages", {}) or {}).values():
        ii = (p.get("imageinfo") or [{}])[0]
        m = {k: html.unescape(re.sub(r"<[^>]+>", "", str(v.get("value", "")))).strip() for k, v in ii.get("extmetadata", {}).items()}
        out.append({"title": p["title"], "licence": m.get("LicenseShortName", ""), "author": m.get("Artist", ""), "desc": m.get("ImageDescription", ""),
                    "page": ii.get("descriptionurl", ""), "mime": ii.get("mime", ""), "w": ii.get("width"), "size": ii.get("size"), "thumb": ii.get("thumburl", ""), "url": ii.get("url", "")})
    return out


def search(term: str, n: int) -> list[dict]:
    d = call(action="query", generator="search", gsrsearch=term + " filetype:bitmap", gsrnamespace=6, gsrlimit=n, prop="imageinfo",
             iiprop="url|mime|size|extmetadata", iiurlwidth=1600)
    return info(d)


def get(title: str, a) -> None:
    from brain.library import DIR
    from brain.memory import store
    title = title if title.startswith("File:") else "File:" + title
    r = info(call(action="query", titles=title, prop="imageinfo", iiprop="url|mime|size|extmetadata", iiurlwidth=a.width))
    if not r or not r[0]["page"]:
        raise SystemExit("not found")
    r = r[0]
    if not OK.match(r["licence"]) or "nc" in r["licence"].lower().split() or "-nc" in r["licence"].lower():
        raise SystemExit(f"licence not accepted: {r['licence']!r}")
    if r["mime"] not in ("image/jpeg", "image/png"):
        raise SystemExit(f"not a JPG/PNG: {r['mime']}")
    src = r["thumb"] if r["thumb"] and (r["w"] or 0) > a.width and (r["size"] or 0) > 1_400_000 else r["url"]  # originals when small enough
    ext = ".png" if r["mime"] == "image/png" else ".jpg"
    name = (a.id or "cx-" + re.sub(r"[^a-z0-9]+", "-", title[5:].rsplit(".", 1)[0].lower()).strip("-")[:40]) + ext
    time.sleep(2)
    data = download(src)
    DIR.mkdir(parents=True, exist_ok=True)
    (DIR / name).write_bytes(data)
    store.x("INSERT OR REPLACE INTO images(kind,subject,section,topic,title,caption,licence,author,source_url,file,status,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            [a.kind, a.subject, a.section, a.topic, a.title or title[5:], a.caption or r["desc"][:400], r["licence"], r["author"][:200], r["page"], name, "approved", time.time()])
    print(f"saved {DIR / name} ({len(data) // 1024} KB)  {r['licence']}  by {r['author'][:60]}  {r['page']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("terms", nargs="?", default="")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--get")
    ap.add_argument("--kind", default="radiology")
    ap.add_argument("--subject", default="Medicine")
    ap.add_argument("--section", default="")
    ap.add_argument("--topic", default="")
    ap.add_argument("--title", default="")
    ap.add_argument("--caption", default="")
    ap.add_argument("--width", type=int, default=1600)
    ap.add_argument("--id", default="")
    a = ap.parse_args()
    if a.get:
        get(a.get, a)
    elif a.terms:
        for r in search(a.terms, a.n):
            ok = "ok " if OK.match(r["licence"]) else "NO "
            print(f"{ok}{r['title']} | {r['licence']} | {r['mime']} {r['w']}px {((r['size'] or 0)//1024)}KB | {r['author'][:40]}\n     {r['desc'][:160]}")
    else:
        ap.print_help()
