"""Fill the image library from Wikimedia Commons, for the topics in content/image_topics.json.

Only openly licensed images are taken (CC BY, CC BY-SA, CC0, public domain). Each keeps its licence, author,
source page and the description written by its uploader; the tutor shows that description, it does not guess.
Every image starts as "unreviewed": a teacher approves or rejects it in the app before students rely on it.

    .venv/bin/python tools/build_image_library.py [images per topic, default 2]
"""
import json, re, sqlite3, sys, time
from pathlib import Path
import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from brain.config import MEMORY

PER = int(sys.argv[1]) if len(sys.argv) > 1 else 2
UA = {"User-Agent": "MedTutorImageLibrary/0.1 (local educational tool)"}
OK_LICENCE = re.compile(r"^(cc0|cc by(-sa)? \d|public domain|pd\b)", re.I)
BAD_WORDS = re.compile(r"mongol|idiot|imbecil|cretin|\bfreak|cartoon|logo|poster|book cover|stamp|coat of arms|\bmap of\b", re.I)
FOREIGN = re.compile(r"[ _\-(](es|pt|fr|de|it|ru|ca|pl|nl|ar|zh|ja|tr|cs|hu|uk|fa|he|ko|sv|id|vi|gl|eu|sr|hr|bg|el|ro|fi|da|no|hi|bn|ta|te|ml|th|lt|lv|sk|sl|et|mk|az|ka|hy|kk)\)?\.(svg|png|jpe?g)$", re.I)   # translated copies of a diagram
NOT_PHOTO = re.compile(r"diagram|schematic|flowchart|illustration", re.I)      # unwanted for photographs, wanted for diagrams
STOP = set("of the and with in on for a an by to from histology histopathology gross pathology blood smear clinical x-ray xray radiograph ct image".split())
lib = MEMORY / "library"; lib.mkdir(exist_ok=True)
db = sqlite3.connect(MEMORY / "brain.db")
db.execute("""CREATE TABLE IF NOT EXISTS images(id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, subject TEXT, section TEXT, topic TEXT,
  title TEXT, caption TEXT, licence TEXT, author TEXT, source_url TEXT, file TEXT, status TEXT DEFAULT 'unreviewed', note TEXT DEFAULT '', added REAL,
  UNIQUE(source_url))""")
strip = lambda s: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()
client = httpx.Client(headers=UA, timeout=40, follow_redirects=True)
topics = json.loads((ROOT / "content" / "image_topics.json").read_text())["topics"]
added = skipped = refused = 0
for t in topics:
    have = db.execute("SELECT COUNT(*) FROM images WHERE topic=? AND kind=?", (t["topic"], t["kind"])).fetchone()[0]
    if have >= PER:
        continue
    d = None
    for attempt in range(3):                 # Wikimedia limits request rates: wait and retry when asked to
        try:
            r = client.get("https://commons.wikimedia.org/w/api.php", params={
                "action": "query", "generator": "search", "gsrnamespace": "6", "gsrsearch": t["query"] + (" filetype:bitmap|drawing" if t["kind"] == "diagram" else " filetype:bitmap"), "gsrlimit": "12",
                "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size", "iiurlwidth": "960", "format": "json", "maxlag": "5"})
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("application/json"):
                d = r.json(); break
            time.sleep(min(30, int(r.headers.get("retry-after", "0") or 0) or 15 * (attempt + 1)))
        except Exception:
            time.sleep(15)
    if d is None:
        print("  search failed:", t["topic"], flush=True); continue
    want = [w for w in re.findall(r"[a-z]+", t["query"].lower()) if w not in STOP and len(w) > 3]
    got = have
    for pg in sorted(d.get("query", {}).get("pages", {}).values(), key=lambda x: x.get("index", 0)):
        if got >= PER:
            break
        ii = pg["imageinfo"][0]; m = ii.get("extmetadata", {})
        licence = strip(m.get("LicenseShortName", {}).get("value")); title = pg["title"][5:]
        caption = strip(m.get("ImageDescription", {}).get("value"))[:900]
        text = (title + " " + caption).lower()
        diagram = t["kind"] == "diagram"
        if (not OK_LICENCE.match(licence) or FOREIGN.search(title) or sum(ord(ch) > 127 for ch in caption) > 0.15 * len(caption) or BAD_WORDS.search(text) or (not diagram and NOT_PHOTO.search(text)) or ii.get("width", 0) < 500 or len(caption) < 12
                or ii.get("mime") not in (("image/jpeg", "image/png", "image/svg+xml") if diagram else ("image/jpeg", "image/png")) or not want or sum(w[:6] in text for w in want) < max(1, round(len(want) * 0.6))):
            skipped += 1; continue
        page = ii.get("descriptionurl", "")
        if db.execute("SELECT 1 FROM images WHERE source_url=?", (page,)).fetchone():
            continue
        raw = b""
        if ii.get("thumburl"):                 # standard-size thumbnail only; if Wikimedia refuses it, move on to the next candidate
            try:
                r = client.get(ii["thumburl"])
                if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
                    raw = r.content
                elif r.status_code == 429:
                    refused += 1
                    time.sleep(6)
            except Exception:
                pass
        if len(raw) < 8000:
            continue
        cur = db.execute("INSERT INTO images(kind,subject,section,topic,title,caption,licence,author,source_url,file,added) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                         (t["kind"], t["subject"], t["section"], t["topic"], re.sub(r"\.(jpe?g|png)$", "", title, flags=re.I)[:160], caption, licence,
                          strip(m.get("Artist", {}).get("value"))[:120], page, "", time.time()))
        name = f"{cur.lastrowid}.{'jpg' if ii.get('mime') == 'image/jpeg' else 'png'}"
        (lib / name).write_bytes(raw)
        db.execute("UPDATE images SET file=? WHERE id=?", (name, cur.lastrowid)); db.commit()
        got += 1; added += 1
        time.sleep(1.5)
    if got == 0:
        print("  nothing suitable:", t["kind"], "|", t["topic"], flush=True)
    time.sleep(2.0)
total = db.execute("SELECT COUNT(*) FROM images").fetchone()[0]
covered = db.execute("SELECT COUNT(DISTINCT topic||kind) FROM images").fetchone()[0]
print(f"added {added}, rejected {skipped} candidates, {refused} downloads refused by rate limit; library now has {total} images covering {covered} of {len(topics)} topics")
for r in db.execute("SELECT kind, COUNT(*) FROM images GROUP BY kind"): print("  ", r)
