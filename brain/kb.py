"""The knowledge engine: one data model per subject, built only from the teacher's own books, scanned pages, images and lectures.

Ingestion (scales to large files; nothing is held in memory):
    PDF    page by page with poppler; a page with no text layer is OCR'd with tesseract; repeated headers and footers are dropped
    video  ffmpeg takes the sound, Whisper writes a time-stamped transcript
    image  tesseract reads the labels, the vision model describes it
Every passage remembers where it came from: file, page (or minute:second).

Answering ("grounded" means: nothing but the sources):
    1. find the best passages across ALL subject models
    2. write an answer using only those passages, citing each sentence
    3. a second pass checks every sentence against the passages it cites and DROPS any it cannot support
    4. if nothing survives, say "not in the loaded material" instead of guessing
    5. passages from OTHER subjects that match are returned as the correlation (Anatomy <-> Pathology <-> Surgery ...)

No system can promise 100% accuracy. This one makes every statement traceable to a page a person can check, refuses to guess, and measures itself
(see selftest). Speech-to-text from lectures can mishear a term: such passages are marked "from speech".
"""
from __future__ import annotations

import asyncio
from collections import Counter
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

from . import kag, llm, senses, validated
from .bank import tokens
from .config import CFG, MEMORY
from .memory import store

DIR = MEMORY / "kb"
DIR.mkdir(parents=True, exist_ok=True)
KINDS = {"pdf": "pdf", "mp4": "video", "mov": "video", "m4v": "video", "mkv": "video", "webm": "video", "mp3": "video", "wav": "video", "m4a": "video",
         "png": "image", "jpg": "image", "jpeg": "image", "webp": "image", "zip": "album", "txt": "text", "md": "text", "html": "text", "htm": "text",
         "srt": "transcript", "vtt": "transcript"}

_CUE = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[.,]\d{1,3}\s*-->|(\d{1,2}):(\d{2})[.,]\d{1,3}\s*-->")
_MARK = re.compile(r"^\s*[\[(]?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})[\])]?\s*(.*)$")


def transcript_cues(text: str) -> list[tuple[float, str]]:
    """(seconds, words) from a subtitle file (.srt / .vtt) or from a transcript copied off a video page, where a time such as 12:05 starts a line.
    Returns [] when the text carries no times at all."""
    out: list[tuple[float, str]] = []
    cur: float | None = None
    last = ""
    for raw in text.replace("\r", "").split("\n"):
        line = raw.strip()
        m = _CUE.search(line)
        if m:
            cur = (int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))) if m.group(1) is not None else int(m.group(4)) * 60 + int(m.group(5))
            continue
        if not line or line.isdigit() or line.upper().startswith(("WEBVTT", "KIND:", "LANGUAGE:", "NOTE")):
            continue
        k = _MARK.match(line)
        if k and (k.group(1) or k.group(2)) and not _CUE.search(line) and (k.group(4) == "" or cur is None or len(out) == 0 or True) and re.match(r"^\s*[\[(]?\d", line):
            cur = int(k.group(1) or 0) * 3600 + int(k.group(2)) * 60 + int(k.group(3))
            line = k.group(4).strip()
            if not line:
                continue
        if cur is None:
            continue
        line = re.sub(r"<[^>]+>", "", line).replace("&nbsp;", " ").strip()        # automatic captions carry timing tags inside the words
        if not line or line == last or (last and last.endswith(line)):          # ...and repeat each line as it scrolls
            continue
        out.append((float(cur), line)); last = line
    return out

store.x("""CREATE TABLE IF NOT EXISTS kb_docs(id INTEGER PRIMARY KEY, subject TEXT, name TEXT, kind TEXT, path TEXT, bytes INTEGER DEFAULT 0, units INTEGER DEFAULT 0,
  chunks INTEGER DEFAULT 0, ocr INTEGER DEFAULT 0, status TEXT DEFAULT 'queued', progress REAL DEFAULT 0, step TEXT DEFAULT '', error TEXT DEFAULT '', verified INTEGER DEFAULT 0, added REAL)""")
store.x("""CREATE TABLE IF NOT EXISTS kb_chunks(id INTEGER PRIMARY KEY, doc_id INTEGER, subject TEXT, loc TEXT, loc_n REAL, head TEXT, text TEXT, emb BLOB)""")
if not any(r["name"] == "img" for r in store.q("PRAGMA table_info(kb_chunks)")):
    store.x("ALTER TABLE kb_chunks ADD COLUMN img TEXT DEFAULT ''")
for _c, _d in (("verified_by", "TEXT DEFAULT ''"), ("verified_at", "REAL DEFAULT 0")):
    if not any(r["name"] == _c for r in store.q("PRAGMA table_info(kb_docs)")):
        store.x(f"ALTER TABLE kb_docs ADD COLUMN {_c} {_d}")
if not any(r["name"] == "raw" for r in store.q("PRAGMA table_info(kb_chunks)")):
    store.x("ALTER TABLE kb_chunks ADD COLUMN raw TEXT DEFAULT ''")
store.x("CREATE TABLE IF NOT EXISTS kb_edits(id INTEGER PRIMARY KEY, doc_id INTEGER, loc TEXT, heard TEXT, correct TEXT)")
if not any(r["name"] == "sha" for r in store.q("PRAGMA table_info(kb_docs)")):
    store.x("ALTER TABLE kb_docs ADD COLUMN sha TEXT DEFAULT ''")
if not any(r["name"] == "ann" for r in store.q("PRAGMA table_info(kb_chunks)")):
    store.x("ALTER TABLE kb_chunks ADD COLUMN ann TEXT DEFAULT ''")
store.x("CREATE INDEX IF NOT EXISTS kb_chunks_subj ON kb_chunks(subject)")
store.x("CREATE INDEX IF NOT EXISTS kb_chunks_doc ON kb_chunks(doc_id)")

_lock = asyncio.Lock()
_cache: dict[str, tuple[list[dict], np.ndarray]] = {}


# ------------------------------------------------------------------ fixing what the speech recogniser misheard
_vocab: dict = {"t": 0.0, "words": set()}
FIX = """This is an automatic transcript of a medical lecture (anatomy / histology). The speech recogniser misheard some medical terms.
These words in the transcript are not recognised: {unknown}

For each one that is a misheard medical term (a single word, or a short phrase that contains it), give the correct standard medical term, using the sentence around it as context.
Change nothing else. Do not fix grammar or style. If you are not sure what was meant, leave it out.

TRANSCRIPT:
{text}"""
FIX_SCHEMA = {"type": "object", "properties": {"fixes": {"type": "array", "items": {"type": "object", "properties": {"heard": {"type": "string"}, "correct": {"type": "string"}}, "required": ["heard", "correct"]}}}, "required": ["fixes"]}


def _medical_words() -> set[str]:
    """Words that really occur in medical text: the exam question bank and the written (not spoken) files. Spoken files are left out so a misheard word cannot vouch for itself."""
    if time.time() - _vocab["t"] > 900 or not _vocab["words"]:
        from collections import Counter
        c: Counter = Counter()
        for r in store.q("SELECT stem || ' ' || explanation || ' ' || options AS t FROM questions"):
            c.update(re.findall(r"[a-z]{4,}", r["t"].lower()))
        for r in store.q("SELECT c.text FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE d.kind!='video'"):
            c.update(re.findall(r"[a-z]{4,}", r["text"].lower()))
        _vocab.update(t=time.time(), words={w for w, n in c.items() if n >= 3})
    return _vocab["words"]


_PHON = str.maketrans({"b": "p", "d": "t", "g": "k", "c": "k", "q": "k", "v": "f", "z": "s", "j": "k", "x": "k"})


def _skeleton(w: str) -> str:
    """The consonants of a word, with sounds that are easily confused treated alike (ph=f, b=p, d=t, g=k=c...), so "philly" -> "fl" and "filiform" -> "flfrm"."""
    w = re.sub(r"[^a-z]", "", w.lower()).replace("ph", "f").replace("ck", "k").replace("sh", "s").replace("ch", "k")
    w = re.sub(r"[aeiouyhw]", "", w).translate(_PHON)
    return re.sub(r"(.)\1+", r"\1", w)


def _sounds_like(heard: str, correct: str) -> bool:
    """What was heard must be a sound-alike of the correction: its consonants must appear, in order, inside the correction's consonants."""
    h, c = _skeleton(heard), _skeleton(correct)
    if len(h) < 2 or not c:
        return False
    it = iter(c)
    return all(ch in it for ch in h)


async def _fix_text(text: str, common: set[str]) -> tuple[str, list[tuple[str, str]]]:
    unknown = [w for w in dict.fromkeys(re.findall(r"[A-Za-z]{4,}", text)) if w.lower() not in common]
    if not unknown:
        return text, []
    try:
        out = await llm.chat_json(FIX.format(unknown=", ".join(unknown), text=text), FIX_SCHEMA, model=CFG["reason_model"], temperature=0, max_tokens=500)
    except llm.LLMError:
        return text, []
    edits = []
    for f in out.get("fixes", []):
        heard, correct = (f.get("heard") or "").strip(), (f.get("correct") or "").strip()
        if not heard or not correct or heard.lower() == correct.lower() or heard.lower() not in text.lower():
            continue
        if any(w.lower() not in common for w in re.findall(r"[A-Za-z]{4,}", correct)):        # the fix itself must be made of real medical words
            continue
        if not any(u.lower() in heard.lower() for u in unknown):                             # and it must replace something that was unrecognised
            continue
        if not _sounds_like(heard, correct):                                                  # and it must sound like what was heard (a made-up replacement is rejected)
            continue
        text = re.sub(r"(?<![A-Za-z])" + re.escape(heard) + r"(?![A-Za-z])", correct, text, flags=re.I)
        edits.append((heard, correct))
    return text, edits


async def _fix_parts(doc_id: int, parts: list) -> tuple[list, dict[str, str]]:
    common, raws, out = _medical_words(), {}, []
    store.x("DELETE FROM kb_edits WHERE doc_id=?", (doc_id,))
    for loc, ln, head, text in parts:
        new, edits = await _fix_text(text, common)
        if edits:
            raws[loc] = text
            for h, c in edits:
                store.x("INSERT INTO kb_edits(doc_id,loc,heard,correct) VALUES(?,?,?,?)", (doc_id, loc, h, c))
        out.append((loc, ln, head, new))
    return out, raws


async def clean_speech(doc_id: int) -> dict:
    """Run the fix over a lecture that is already learned (and learn the corrected text)."""
    d = store.q("SELECT * FROM kb_docs WHERE id=? AND kind='video' AND status='ready'", (doc_id,))
    if not d:
        raise ValueError("Only a finished video or audio file has speech to fix.")
    async with _lock:
        common = _medical_words()
        rows = [dict(r) for r in store.q("SELECT id, loc, text, raw FROM kb_chunks WHERE doc_id=? ORDER BY loc_n", (doc_id,))]
        store.x("DELETE FROM kb_edits WHERE doc_id=?", (doc_id,))
        n = 0
        for r in rows:
            base = r["raw"] or r["text"]
            new, edits = await _fix_text(base, common)
            for h, c in edits:
                store.x("INSERT INTO kb_edits(doc_id,loc,heard,correct) VALUES(?,?,?,?)", (doc_id, r["loc"], h, c))
            if new != r["text"]:
                v = (await llm.embed([new]))[0]
                store.x("UPDATE kb_chunks SET text=?, raw=?, emb=? WHERE id=?", (new, base if new != base else "", np.asarray(v, dtype=np.float32).tobytes(), r["id"])); n += 1
        _cache.pop(d[0]["subject"], None)
    return {"passages_changed": n, "corrections": store.q("SELECT COUNT(*) n FROM kb_edits WHERE doc_id=?", (doc_id,))[0]["n"]}


def available(verified_only: bool = False) -> bool:
    """Is there any learned material (verified, if students may only see verified)?"""
    return bool(store.q("SELECT 1 FROM kb_docs WHERE status='ready'" + (" AND verified=1" if verified_only else "") + " LIMIT 1"))


def kind_of(name: str) -> str:
    return KINDS.get(name.lower().rsplit(".", 1)[-1], "")


# ------------------------------------------------------------------ reading
def _clean(t: str) -> str:
    t = t.replace("\u00ad", "").replace("\x0c", "")
    t = re.sub(r"-\n(\w)", r"\1", t)
    lines = []
    for ln in t.splitlines():
        # a line with two or more wide gaps is a table row: keep its columns apart ("Rhomboid major | T2-T5 | scapula | retracts") instead of running them together
        lines.append(re.sub(r" {3,}", " | ", ln.strip()) if len(re.findall(r"\S {3,}(?=\S)", ln)) >= 2 else re.sub(r"[ \t]+", " ", ln))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _pdf_pages(path: str) -> list[str]:
    r = subprocess.run(["pdftotext", "-layout", "-enc", "UTF-8", path, "-"], capture_output=True, timeout=3600)
    if r.returncode != 0:
        raise ValueError("The PDF could not be read: " + r.stderr.decode(errors="replace")[:160])
    pages = r.stdout.decode("utf-8", "replace").split("\f")
    return pages[:-1] if pages and not pages[-1].strip() else pages


def _pdf_pages_plain(path: str) -> list[str]:
    """The pages in reading order, without the page layout. In a two-column book a caption that the layout text runs into the
    neighbouring column stands on its own line here, so this is what captions are looked for in as well."""
    try:
        r = subprocess.run(["pdftotext", "-enc", "UTF-8", path, "-"], capture_output=True, timeout=3600)
        return r.stdout.decode("utf-8", "replace").split("\f") if r.returncode == 0 else []
    except Exception:
        return []


def _ocr_pdf_page(path: str, n: int) -> str:
    with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdftoppm", "-f", str(n), "-l", str(n), "-r", "230", "-gray", "-png", path, f"{d}/p"], check=True, timeout=180, capture_output=True)
        img = next(Path(d).glob("p*.png"))
        return subprocess.run(["tesseract", str(img), "stdout", "-l", "eng", "--psm", "6"], capture_output=True, text=True, timeout=240).stdout


def _split(text: str, size: int = 900) -> list[str]:
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        if para.count(" | ") >= 2:                               # a table: cut between rows, and repeat the header row on every piece
            if cur:
                out.append(cur); cur = ""
            rows = [r.strip() for r in para.splitlines() if r.strip()]
            head, piece = rows[0], ""
            for r in rows:
                if piece and len(piece) + len(r) > size:
                    out.append(piece); piece = head + "\n"
                piece = (piece + "\n" + r).strip() if piece else r
            if piece:
                out.append(piece)
            continue
        para = re.sub(r"\s+", " ", para).strip()
        if not para:
            continue
        while len(para) > size * 1.5:
            cut = max(para.rfind(". ", 0, size), size // 2)
            out.append((cur + " " + para[:cut + 1]).strip() if cur else para[:cut + 1]); cur, para = "", para[cut + 1:].strip()
        if len(cur) + len(para) < size:
            cur = (cur + " " + para).strip()
        else:
            if cur:
                out.append(cur)
            cur = para
    if cur:
        out.append(cur)
    return [p for p in out if len(p) >= 60]


def _drop_running_lines(pages: list[str]) -> list[str]:
    """Headers, footers and page numbers repeat on most pages: remove them so they are not searched as content."""
    from collections import Counter
    c = Counter(l.strip() for p in pages for l in set(p.splitlines()) if 0 < len(l.strip()) < 90)
    limit = max(4, int(len(pages) * 0.3))
    bad = {l for l, n in c.items() if n >= limit or re.fullmatch(r"[\-–— ]*\d{1,4}[\-–— ]*", l)}
    return ["\n".join(l for l in p.splitlines() if l.strip() not in bad) for p in pages]


def _duration(path: str) -> float:
    try:
        return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, timeout=60).stdout.strip())
    except Exception:
        return 0.0


def _transcribe(path: str, progress) -> list[tuple[float, float, str]]:
    """Speech to text in 10-minute windows (so a three-hour lecture never sits in memory). The sound is decoded here with ffmpeg and handed to Whisper
    as numbers: the file-reading route inside faster-whisper needs a newer audio library than this project has."""
    dur = _duration(path) or 1
    model, out, win = senses._load_whisper(), [], 600
    for start in range(0, int(dur) + 1, win):
        r = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(start), "-t", str(win), "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True, timeout=1800)
        if r.returncode != 0 and not r.stdout:
            raise ValueError("The sound could not be read from this file.")
        audio = np.frombuffer(r.stdout, dtype=np.float32)
        if len(audio) < 16000:
            continue
        segs, _ = model.transcribe(audio, vad_filter=True, beam_size=1, condition_on_previous_text=False, language="en",
                                   initial_prompt="A medical lecture: anatomy, histology, pathology, pharmacology, physiology.")
        for sg in segs:
            out.append((start + sg.start, start + sg.end, sg.text.strip())); progress(min(0.99, (start + sg.end) / dur))
    return out


def _stamp(sec: float) -> str:
    s = int(sec)
    return f"{s // 3600}:{(s % 3600) // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ------------------------------------------------------------------ ingestion
def _backfill_sha() -> None:
    """Files added before duplicate checking existed get their hash filled in the first time it is needed."""
    import hashlib
    for d in store.q("SELECT id, path FROM kb_docs WHERE sha='' OR sha IS NULL"):
        try:
            h = hashlib.sha256()
            with open(d["path"], "rb") as fh:
                while b := fh.read(1 << 22):
                    h.update(b)
            store.x("UPDATE kb_docs SET sha=? WHERE id=?", (h.hexdigest(), d["id"]))
        except OSError:
            pass


def same_file(sha: str) -> dict | None:
    _backfill_sha()
    r = store.q("SELECT id, name, subject FROM kb_docs WHERE sha=? AND sha!=''", (sha,))
    return dict(r[0]) if r else None


def register(subject: str, name: str, path: str, size: int, sha: str = "") -> int:
    kind = kind_of(name)
    return store.x("INSERT INTO kb_docs(subject,name,kind,path,bytes,added,sha) VALUES(?,?,?,?,?,?,?)", (subject, name, kind, path, size, time.time(), sha)).lastrowid


def _set(doc_id: int, **kw) -> None:
    store.x(f"UPDATE kb_docs SET {', '.join(k + '=?' for k in kw)} WHERE id=?", (*kw.values(), doc_id))


_WORDS = re.compile(r"[a-z0-9]{3,}")


def _shingles(text: str) -> set[tuple]:
    w = _WORDS.findall(text.lower())
    return {tuple(w[i:i + 5]) for i in range(max(0, len(w) - 4))}


def _twin(text: str, v: np.ndarray, old_n: np.ndarray, old_items: list[dict], old_keep: list[int]) -> str:
    """The name of the earlier source that already holds this passage, or "". Two tests must both agree, so that two books
    explaining the same thing in their own words are both kept: the meaning is close to passages the subject already has
    (cosine 0.8 or more), and four in five of this passage's five-word runs occur in those passages. The nearest five are
    looked at together, because another copy of a book is rarely cut into passages at the same places."""
    mine = _shingles(text)
    if len(mine) < 12:
        return ""
    n = float(np.linalg.norm(v)) or 1.0
    sims = old_n @ (v / n)
    top = [int(j) for j in np.argsort(-sims)[:5] if sims[j] >= 0.8]
    if not top:
        return ""
    theirs: set[tuple] = set()
    for j in top:
        theirs |= _shingles(old_items[old_keep[j]]["text"])
    if len(mine & theirs) / len(mine) < 0.8:
        return ""
    return old_items[old_keep[top[0]]]["doc"]


def _ahash(path) -> int:
    """A 64-bit fingerprint of how a picture looks, so the same figure printed in two books is recognised."""
    from PIL import Image
    im = Image.open(path).convert("L").resize((8, 8))
    px = list(im.getdata()); avg = sum(px) / 64
    return sum(1 << i for i, p in enumerate(px) if p > avg)


def _other_figure_hashes(subject: str, doc_id: int) -> list[int]:
    out = []
    for r in store.q("SELECT doc_id, img FROM kb_chunks WHERE subject=? AND img<>'' AND doc_id<>?", (subject, doc_id)):
        try:
            out.append(_ahash(DIR / "img" / str(r["doc_id"]) / r["img"]))
        except Exception:
            continue
    return out


def repeats(doc_id: int) -> dict:
    return store.kv_get(f"repeats:{doc_id}") or {"exact": 0, "near": 0, "from": {}, "figures": 0}


async def ingest(doc_id: int) -> None:
    """Background: read the file into passages with their place, embed them, and make them searchable."""
    if store.q("SELECT 1 FROM kb_docs WHERE id=? AND kind='album'", (doc_id,)):
        return await ingest_album(doc_id)
    async with _lock:
        d = store.q("SELECT * FROM kb_docs WHERE id=?", (doc_id,))
        if not d:
            return
        d = dict(d[0]); path, kind, subject = d["path"], d["kind"], d["subject"]
        key = f"kb-{doc_id}"
        validated.jobs[key] = {"id": key, "name": d["name"], "stage": "Reading", "done": 0, "total": 1, "topics": 0, "skipped": 0, "finished": False, "error": ""}
        try:
            _set(doc_id, status="reading", step="Reading the file", progress=0.01)
            parts: list[tuple[str, float, str, str]] = []                 # (loc, loc_n, heading, text)
            ocr = 0
            image_ann = ""
            if kind == "pdf":
                pages = await asyncio.to_thread(_pdf_pages, path)
                _set(doc_id, units=len(pages), step=f"{len(pages)} pages")
                pages = [_clean(p) for p in pages]
                for i, p in enumerate(pages):
                    if len(p) < 60:                                        # no text layer: a scanned page
                        _set(doc_id, step=f"Reading scanned page {i + 1} of {len(pages)} (OCR)", progress=0.02 + 0.3 * i / max(1, len(pages)))
                        try:
                            pages[i] = _clean(await asyncio.to_thread(_ocr_pdf_page, path, i + 1)); ocr += 1
                        except Exception:
                            pages[i] = ""
                pages = _drop_running_lines(pages)
                for i, p in enumerate(pages):
                    head = next((l.strip() for l in p.splitlines() if 3 < len(l.strip()) < 80), "")
                    for t in _split(p):
                        parts.append((f"p.{i + 1}", float(i + 1), head, t))
            elif kind == "video":
                _set(doc_id, step="Listening to the lecture (speech to text)")
                dur = await asyncio.to_thread(_duration, path)
                _set(doc_id, units=int(dur))
                last = [0.0]

                def prog(f):
                    if f - last[0] > 0.01:
                        last[0] = f; _set(doc_id, progress=0.02 + 0.6 * f, step=f"Listening: {int(f * 100)}% of the lecture")

                async with senses._whisper_lock:
                    segs = await asyncio.to_thread(_transcribe, path, prog)
                cur, start, end = "", 0.0, 0.0
                for s0, e0, t in segs:
                    if not cur:
                        start = s0
                    cur, end = (cur + " " + t).strip(), e0
                    if len(cur) >= 520 or (end - start) >= 75:
                        parts.append((_stamp(start), start, "from speech", cur)); cur = ""
                if len(cur) >= 60:
                    parts.append((_stamp(start), start, "from speech", cur))
            elif kind == "image":
                _set(doc_id, step="Reading the labels in the picture")
                from PIL import Image
                out = DIR / "img" / str(doc_id); out.mkdir(parents=True, exist_ok=True)
                im = Image.open(path).convert("RGB"); im.thumbnail((1400, 1400)); im.save(out / "picture.jpg", "JPEG", quality=85)
                labs = await asyncio.to_thread(_labels, out / "picture.jpg", _medical_words())
                title = re.sub(r"[_\-]+", " ", Path(d["name"]).stem).strip()
                parts.append(("picture", 0.0, "figure", f"Figure: {title}." + (" Labels read in the figure: " + "; ".join(l["t"] for l in labs) if labs else "")))
                image_ann = json.dumps({"caption": title, "labels": labs})
                _set(doc_id, units=1)
            else:
                body = Path(path).read_text(errors="replace")
                cues = transcript_cues(body) if (kind == "transcript" or re.search(r"(?m)^\s*[\[(]?\d{1,2}:\d{2}", body[:4000])) else []
                if len(cues) >= 5:                                         # a lecture transcript: keep the minute of every passage, as for a video
                    cur, start = "", 0.0
                    for sec, words in cues:
                        if not cur:
                            start = sec
                        cur = (cur + " " + words).strip()
                        if len(cur) >= 520 or (sec - start) >= 75:
                            parts.append((_stamp(start), start, "from speech", cur)); cur = ""
                    if len(cur) >= 60:
                        parts.append((_stamp(start), start, "from speech", cur))
                    _set(doc_id, units=int(cues[-1][0]))
                else:
                    parts = [("text", float(i), "", t) for i, t in enumerate(_split(_clean(body)))]
                    _set(doc_id, units=len(parts))
            if not parts:
                raise ValueError("No readable text was found in this file.")
            raws: dict[str, str] = {}
            if kind == "video":
                _set(doc_id, step="Fixing misheard medical terms", progress=0.62)
                parts, raws = await _fix_parts(doc_id, parts)
            validated.jobs[key].update(total=len(parts), stage=f"Learning {len(parts)} passages")
            _set(doc_id, status="learning", step=f"Learning {len(parts)} passages", progress=0.65)
            # the same passage twice (a book uploaded again, a repeated page) would crowd out the answers: keep the first copy only
            import hashlib
            fp = lambda t: hashlib.md5(re.sub(r"\W+", " ", t.lower()).strip().encode()).hexdigest()
            have = {fp(r["text"]) for r in store.q("SELECT text FROM kb_chunks WHERE subject=?", (subject,))}
            fresh = []
            for part in parts:
                f = fp(part[3])
                if f not in have:
                    have.add(f); fresh.append(part)
            dups = len(parts) - len(fresh)
            parts = fresh
            if not parts:
                raise ValueError("Everything in this file is already in the knowledge base for this subject.")
            old_items, old_m = _matrix(subject)                            # what this subject already holds, from sources read earlier
            old_keep = [j for j, it in enumerate(old_items) if not it["img"]]
            old_n = None
            if old_keep:
                om = old_m[old_keep]
                old_n = om / np.maximum(np.linalg.norm(om, axis=1, keepdims=True), 1e-9)
            near, near_from, kept = 0, Counter(), 0
            for i in range(0, len(parts), 32):
                batch = parts[i:i + 32]
                vecs = await llm.embed([f"{b[2]}. {b[3]}" if b[2] and b[2] != "from speech" else b[3] for b in batch])
                for (loc, ln, head, text), v in zip(batch, vecs):
                    twin = _twin(text, np.asarray(v, dtype=np.float32), old_n, old_items, old_keep) if old_n is not None else None
                    if twin:                                               # the same paragraph, reworded slightly or from another edition: keep the first copy only
                        near += 1; near_from[twin] += 1
                        continue
                    kept += 1
                    store.x("INSERT INTO kb_chunks(doc_id,subject,loc,loc_n,head,text,emb,raw) VALUES(?,?,?,?,?,?,?,?)", (doc_id, subject, loc, ln, head, text, np.asarray(v, dtype=np.float32).tobytes(), raws.get(loc, "")))
                validated.jobs[key]["done"] = min(len(parts), i + 32)
                _set(doc_id, progress=0.65 + 0.34 * min(1.0, (i + 32) / len(parts)))
            if not kept:
                raise ValueError("Everything in this file is already in the knowledge base for this subject.")
            store.kv_set(f"repeats:{doc_id}", {"exact": dups, "near": near, "from": dict(near_from.most_common(6)), "figures": 0})
            dups += near
            _cache.pop(subject, None)
            kag.kick()
            _set(doc_id, status="ready", chunks=kept, ocr=ocr, progress=1.0, step=f"{kept} passages" + (f", {ocr} scanned pages read by OCR" if ocr else "") + (f", {dups} repeated passages skipped" if dups else ""))
            validated.jobs[key].update(stage=f"Ready: {kept} passages")
            asyncio.create_task(recheck_gaps())                       # new material may answer what students asked before
            if kind == "pdf":
                asyncio.create_task(read_pictures(doc_id))             # figures, captions and labels follow by themselves
            elif kind == "image" and image_ann:
                store.x("UPDATE kb_chunks SET img='picture.jpg', ann=?, head='figure' WHERE doc_id=?", (image_ann, doc_id))
                _cache.pop(subject, None)
        except Exception as e:
            _set(doc_id, status="failed", error=f"{e.__class__.__name__}: {e}"[:300])
            validated.jobs[key].update(stage="Failed", error=str(e)[:200])
        validated.jobs[key]["finished"] = True


# ------------------------------------------------------------------ pictures inside PDFs (on request, one PDF at a time)
pic_jobs: dict[int, dict] = {}


def resume_pictures() -> None:
    """At start-up: a book whose pictures were still being read when the app stopped is read again, without anyone having to ask."""
    for r in store.q("SELECT id FROM kb_docs WHERE kind='pdf' AND status='ready'"):
        if not store.kv_get(f"pics_done:{r['id']}") and r["id"] not in pic_jobs:
            asyncio.create_task(read_pictures(r["id"]))
CAPTION = ("Describe this figure from a medical lecture in 2 or 3 plain sentences: what structure or process it shows and its main labelled parts. "
           "Say only what you can see. If it is NOT a medical figure (a logo, decoration, photo of a building or a person), reply with exactly: SKIP")


def _extract_images(path: str, out: Path, job: dict | None = None) -> list[tuple[int, Path]]:
    """Every picture in the PDF with its page number; small ones (icons, rules), blank ones and duplicates are dropped.
    A long book is gone through 200 pages at a time, so the admin sees how far it has got and no single step can time out."""
    from PIL import Image
    import hashlib
    try:
        info = subprocess.run(["pdfinfo", path], capture_output=True, text=True, timeout=300).stdout
        total = int(re.search(r"Pages:\s+(\d+)", info).group(1))
    except Exception:
        total = 0
    spans = [(a, min(a + 199, total)) for a in range(1, total + 1, 200)] or [(0, 0)]
    found, seen = [], set()
    if store.kv_get(f"pics_extracted:{out.name}") and any(out.glob("p*-*.jpg")):       # already pulled out of the book once: only the captions are matched again
        got = [(int(m.group(1)), f) for f in out.glob("p*-*.jpg") if (m := re.match(r"p(\d+)-(\d+)\.jpg", f.name))]
        return sorted(got, key=lambda x: (x[0], x[1].name))[:4000]
    mark = f"pics_upto:{out.name}"                      # the last page already gone through, so a restart carries on from there
    upto = int(store.kv_get(mark, 0) or 0) if total else 0
    if upto:
        for f in out.glob("p*-*.jpg"):
            m = re.match(r"p(\d+)-(\d+)\.jpg", f.name)
            if m and int(m.group(1)) <= upto:
                found.append((int(m.group(1)), f))
    for first, last in spans:
      if last and last <= upto:
          continue
      if job is not None and total:
          job["step"] = f"Finding the pictures: page {first} of {total}"
      with tempfile.TemporaryDirectory() as d:
        subprocess.run(["pdfimages", "-png", "-p"] + (["-f", str(first), "-l", str(last)] if first else []) + [path, f"{d}/i"], check=True, timeout=1800, capture_output=True)
        for f in sorted(Path(d).glob("i-*.png")):
            m = re.match(r"i-(\d+)-(\d+)\.png", f.name)
            try:
                im = Image.open(f)
                if im.width < 250 or im.height < 250 or im.width / im.height > 6 or im.height / im.width > 6:
                    continue
                g = im.convert("L").resize((24, 24))
                if max(g.getdata()) - min(g.getdata()) < 25:                  # a blank or flat colour block
                    continue
                h = hashlib.sha1(g.tobytes()).hexdigest()
                if h in seen:
                    continue
                seen.add(h)
                im = im.convert("RGB")
                im.thumbnail((1000, 1000))
                dest = out / f"p{int(m.group(1))}-{int(m.group(2))}.jpg"
                im.save(dest, "JPEG", quality=82)
                found.append((int(m.group(1)), dest))
            except Exception:
                continue
      if total:
          store.kv_set(mark, last)
    store.kv_set(f"pics_extracted:{out.name}", 1)
    return sorted(found, key=lambda x: x[0])[:4000]


_CAP = re.compile(r"(?im)^[ \t]*((?:fig(?:ure)?|plate)\.?[ \t]*[A-Z]?\d+(?:[.\-–]\d+)*[a-z]?\b[^\n]{3,240})")


def _captions(page_text: str) -> list[str]:
    """The book's own captions on a page ("Fig. 137 The ulnar artery ..."): the author's words, so they can be trusted as the figure's title."""
    out = []
    for m in _CAP.finditer(page_text or ""):
        cap = re.sub(r"\s+", " ", re.sub(r"(?i)^((?:fig(?:ure)?|plate)\.?\s*[\d.\-]+[a-z]?)\s*[◊•�:]+\s*", r"\1: ", m.group(1).strip())).strip()
        rest = page_text[m.end():m.end() + 200].split("\n\n")[0]
        if not cap.endswith((".", ")")) and rest.strip():                  # a caption that runs on to the next line
            cap = (cap + " " + re.sub(r"\s+", " ", rest).strip())[:300]
        if cap.lower() not in (c.lower() for c in out):
            out.append(cap)
    return out


def _layout(path: str) -> dict[int, tuple[list, list]]:
    """Where every picture and every "Fig. N" marker sits on each page, so a figure is given the caption printed under it and not its neighbour's."""
    out: dict[int, tuple[list, list]] = {}
    try:
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["pdftohtml", "-xml", "-hidden", "-q", path, f"{d}/o"], check=True, timeout=1800, capture_output=True)
            xml = Path(f"{d}/o.xml").read_text(errors="ignore")
    except Exception:
        return out
    for pm in re.finditer(r'<page number="(\d+)"[^>]*>(.*?)</page>', xml, re.S):
        imgs = [(int(t), int(l), int(w), int(h)) for t, l, w, h in re.findall(r'<image top="(-?\d+)" left="(-?\d+)" width="(\d+)" height="(\d+)"', pm.group(2)) if int(h) > 0]
        marks = []
        for t, body in re.findall(r'<text top="(-?\d+)"[^>]*>(.*?)</text>', pm.group(2), re.S):
            m = re.match(r"\s*(?:fig(?:ure)?|plate)\.?\s*(\d+(?:[.\-]\d+)*[a-z]?)", re.sub(r"<[^>]+>", "", body), re.I)
            if m:
                marks.append((int(t), m.group(1)))
        out[int(pm.group(1))] = (imgs, marks)
    return out


def _pair(page: int, f: Path, layout: dict, caps: list[str], used: set, alone: bool) -> str:
    """The caption that belongs to this picture: the "Fig. N" printed just below it (or nearest to it). Empty when that cannot be told for sure."""
    if not caps:
        return ""
    if alone and len(caps) == 1:
        return caps[0]
    from PIL import Image
    imgs, marks = layout.get(page, ([], []))
    try:
        W, H = Image.open(f).size
    except Exception:
        return ""
    same = [im for im in imgs if abs((im[2] / im[3]) / (W / H) - 1) < 0.06 and (page, im) not in used]
    if not same or not marks:
        return ""
    im = same[0]; used.add((page, im))
    bottom = im[0] + im[3]
    below = [m for m in marks if m[0] >= bottom - 25]
    mark = min(below, key=lambda m: m[0] - bottom) if below else min(marks, key=lambda m: abs(m[0] - im[0]))
    for c in caps:
        if re.match(rf"(?i)(?:fig(?:ure)?|plate)\.?\s*{re.escape(mark[1])}(?![\d.])", c):
            return c
    return ""


_PLATE = re.compile(r"(?m)^[ \t]*(\d{1,3})\.[ \t]+([A-Z][^\n]{8,200})")


def _plate_caption(page_text: str) -> str:
    """An atlas plate is titled under the picture with its number: "255. Muscles of the back ...". Only the last such line on the page is taken."""
    hits = list(_PLATE.finditer(page_text or ""))
    if not hits:
        return ""
    m = hits[-1]
    rest = page_text[m.end():m.end() + 160].split("\n\n")[0]
    cap = re.sub(r"\s+", " ", m.group(2) + (" " + rest if not m.group(2).rstrip().endswith((".", ")")) else "")).strip()
    return f"Fig. {m.group(1)}: {cap[:260]}"


def _labels(img: Path, known: set[str], stats: dict | None = None) -> list[dict]:
    """The words printed inside a figure, each with where it is (as fractions of the picture). A label is kept only if its words are real:
    written on the same page of the book or part of the medical vocabulary. That drops the junk OCR makes from lines and shading."""
    from PIL import Image
    try:
        W, H = Image.open(img).size
        tsv = subprocess.run(["tesseract", str(img), "stdout", "-l", "eng", "--psm", "11", "tsv"], capture_output=True, text=True, timeout=120).stdout
    except Exception:
        return []
    lines: dict[tuple, list] = {}
    for row in tsv.splitlines()[1:]:
        c = row.split("\t")
        if len(c) < 12 or not c[11].strip():
            continue
        try:
            conf = float(c[10])
        except ValueError:
            continue
        if conf < 55:
            continue
        lines.setdefault((c[2], c[3], c[4]), []).append((int(c[6]), int(c[7]), int(c[8]), int(c[9]), c[11].strip()))
    boxes = []
    for ws in lines.values():
        ws.sort()
        text = " ".join(w[4] for w in ws).strip(" .,;:-–|_'\"")
        if len(text) >= 2:
            boxes.append([min(w[0] for w in ws), min(w[1] for w in ws), max(w[0] + w[2] for w in ws), max(w[1] + w[3] for w in ws), text])
    if stats is not None:                                            # lines of seven or more words are running text, not labels
        stats["prose"] = sum(len(b[4].split()) >= 7 for b in boxes)
    boxes = [b for b in boxes if len(b[4].split()) <= 6]
    boxes.sort(key=lambda b: (b[1], b[0]))
    caps_first = sum(b[4][:1].isupper() for b in boxes) > 0.6 * len(boxes) if boxes else False

    def joins(a, b):
        """Is b the rest of label a? Side by side on one line, or a second line that reads as a continuation."""
        ha, hb = a[3] - a[1], b[3] - b[1]
        h = min(ha, hb) or 1
        if abs((a[1] + a[3]) / 2 - (b[1] + b[3]) / 2) < 0.5 * h and -3 <= b[0] - a[2] <= 1.3 * h:
            return True
        overlap = min(a[2], b[2]) - max(a[0], b[0])
        if -3 <= b[1] - a[3] <= 0.7 * h and overlap > 0.3 * min(a[2] - a[0], b[2] - b[0]) and abs(ha - hb) < 0.5 * h:
            cont = b[4][:1] == "(" or a[4].endswith("-") or a[4].split()[-1].lower() in ("and", "of", "the", "to", "with", "for") or (caps_first and b[4][:1].islower())
            return cont
        return False
    merged = True
    while merged:
        merged = False
        for i in range(len(boxes)):
            for j in range(len(boxes)):
                if i != j and joins(boxes[i], boxes[j]):
                    a, b = boxes[i], boxes[j]
                    text = (a[4][:-1] + b[4]) if a[4].endswith("-") else a[4] + " " + b[4]
                    boxes[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]), text]
                    del boxes[j]; merged = True
                    break
            if merged:
                break
    out, seen = [], set()
    for x0, y0, x1, y1, text in boxes:
        words = [w for w in re.findall(r"[a-z]+", text.lower()) if len(w) > 2]
        spot = (text.lower(), round(x0 / W, 1), round(y0 / H, 1))          # the same word twice in one figure ("Liver" in two views) is two labels
        if not words or len(text) < 3 or len(text) > 70 or spot in seen:
            continue
        if sum(w in known for w in words) / len(words) < 0.6:
            continue
        seen.add(spot)
        out.append({"t": text, "x": round(x0 / W, 4), "y": round(y0 / H, 4), "w": round((x1 - x0) / W, 4), "h": round((y1 - y0) / H, 4)})
    return sorted(out, key=lambda l: (l["y"], l["x"]))[:60]


async def read_pictures(doc_id: int) -> None:
    """Every figure in a PDF, titled with the book's own caption and annotated with the labels printed in it (text and position).
    No model describes the picture, so nothing here is a guess: a figure with neither a caption nor readable labels is left out."""
    d = store.q("SELECT * FROM kb_docs WHERE id=? AND kind='pdf' AND status='ready'", (doc_id,))
    if not d:
        return
    d = dict(d[0]); job = pic_jobs[doc_id] = {"done": 0, "total": 0, "added": 0, "step": "Finding the pictures", "finished": False, "error": ""}
    try:
        out = DIR / "img" / str(doc_id); out.mkdir(parents=True, exist_ok=True)
        pics, pages, layout, plain = await asyncio.gather(asyncio.to_thread(_extract_images, d["path"], out, job), asyncio.to_thread(_pdf_pages, d["path"]), asyncio.to_thread(_layout, d["path"]),
                                                          asyncio.to_thread(_pdf_pages_plain, d["path"]))
        used: set = set()
        job.update(total=len(pics), step=f"Labelling {len(pics)} pictures")
        vocab = _medical_words()
        by_page: dict[int, list[Path]] = {}
        for page, f in pics:
            by_page.setdefault(page, []).append(f)
        sem = asyncio.Semaphore(4)
        rows = []

        async def one(page: int, n: int, f: Path):
            ptext = pages[page - 1] if 0 < page <= len(pages) else ""
            st: dict = {}
            async with sem:
                labs = await asyncio.to_thread(_labels, f, vocab | set(re.findall(r"[a-z]+", ptext.lower())), st)
            job["done"] += 1
            if st.get("prose", 0) > max(6, 2 * len(labs)):              # a scan of a page of text, not a picture
                return
            caps = _captions(plain[page - 1] if 0 < page <= len(plain) else "")          # reading-order text first: its captions are clean
            nums = {re.sub(r"\W+", "", c.split(" ")[1] if " " in c else "") for c in caps}
            caps += [c for c in _captions(ptext) if re.sub(r"\W+", "", c.split(" ")[1] if " " in c else "") not in nums]
            cap = _pair(page, f, layout, caps, used, len(by_page[page]) == 1)
            if not cap and len(caps) == 1:
                cap = caps[0]                                              # several pictures and one caption on the page: they are its panels
            if not cap and not caps and len(by_page[page]) == 1 and len(labs) >= 3:
                cap = _plate_caption(ptext)                               # a whole-page atlas plate
            if not cap and len(labs) < 3:
                return
            text = f"Figure on page {page}: {cap or 'labelled diagram'}" + (" Labels read in the figure: " + "; ".join(l["t"] for l in labs) if labs else "")
            rows.append((page, f.name, text[:1500], json.dumps({"caption": cap, "labels": labs})))
        await asyncio.gather(*[one(p, n, f) for p, fs in by_page.items() for n, f in enumerate(fs)])
        rows.sort()
        mine = {r["img"]: (r["text"], r["ann"]) for r in store.q("SELECT img, text, ann FROM kb_chunks WHERE doc_id=? AND img!='' AND ann LIKE '%\"edited\": true%'", (doc_id,))}
        seen_names = {r[1] for r in rows}
        rows = [(p, n, *mine[n]) if n in mine else (p, n, t, a) for p, n, t, a in rows]          # what a person corrected is kept as they left it
        rows += [(_pagenum(n), n, *mine[n]) for n in mine if n not in seen_names and (out / n).exists()]
        rows.sort(key=lambda r: (r[0], r[1]))
        others = await asyncio.to_thread(_other_figure_hashes, d["subject"], doc_id)       # the same picture in a source this subject already has
        if others:
            oh = np.array(others, dtype=np.uint64)
            keep_rows, same = [], 0
            for r in rows:
                try:
                    h = np.uint64(_ahash(out / r[1]))
                    twin = r[1] not in mine and bool((np.array([bin(int(x)).count("1") for x in (oh ^ h)]) <= 2).any())
                except Exception:
                    twin = False
                same += twin
                if not twin:
                    keep_rows.append(r)
            rows = keep_rows
            rp = repeats(doc_id); rp["figures"] = same; store.kv_set(f"repeats:{doc_id}", rp)
        store.x("DELETE FROM kb_chunks WHERE doc_id=? AND img!=''", (doc_id,))
        job["step"] = f"Saving {len(rows)} figures"
        for i in range(0, len(rows), 32):
            batch = rows[i:i + 32]
            vecs = await llm.embed([r[2] for r in batch])
            for (page, name, text, ann), v in zip(batch, vecs):
                store.x("INSERT INTO kb_chunks(doc_id,subject,loc,loc_n,head,text,emb,img,ann) VALUES(?,?,?,?,?,?,?,?,?)",
                        (doc_id, d["subject"], f"p.{page}", float(page), "figure", text, np.asarray(v, dtype=np.float32).tobytes(), name, ann))
            job["added"] += len(batch)
        _cache.pop(d["subject"], None)
        _set(doc_id, chunks=store.q("SELECT COUNT(*) n FROM kb_chunks WHERE doc_id=?", (doc_id,))[0]["n"])
        job["step"] = f"{job['added']} figures labelled"
        store.kv_set(f"pics_done:{doc_id}", 1)
        store.kv_set(f"pics_upto:{doc_id}", 0)
    except Exception as e:
        job["error"] = f"{e.__class__.__name__}: {e}"[:200]
    job["finished"] = True


def figures(doc_id: int = 0, subject: str = "", q: str = "", limit: int = 60, offset: int = 0, verified_only: bool = False) -> dict:
    """The labelled figures, for the picture browser: caption, labels with positions, page, and where the image is."""
    where, args = ["c.img!=''"], []
    if verified_only:
        where.append("c.doc_id IN (SELECT id FROM kb_docs WHERE verified=1 AND status='ready')")
    if doc_id:
        where.append("c.doc_id=?"); args.append(doc_id)
    if subject:
        where.append("c.subject=?"); args.append(subject)
    if q.strip():
        where.append("c.text LIKE ?"); args.append(f"%{q.strip()}%")
    w = " AND ".join(where)
    total = store.q(f"SELECT COUNT(*) n FROM kb_chunks c WHERE {w}", args)[0]["n"]
    rows = store.q(f"SELECT c.id, c.doc_id, c.subject, c.loc, c.img, c.ann, c.text, d.name doc FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE {w} ORDER BY c.doc_id, c.loc_n, c.id LIMIT ? OFFSET ?", (*args, limit, offset))
    out = []
    for r in rows:
        try:
            ann = json.loads(r["ann"] or "{}")
        except ValueError:
            ann = {}
        out.append({"id": r["id"], "doc_id": r["doc_id"], "doc": r["doc"], "subject": r["subject"], "page": r["loc"], "image": f"/kbimg/{r['doc_id']}/{r['img']}",
                    "caption": ann.get("caption") or "", "description": ann.get("description") or "", "labels": ann.get("labels") or [], "edited": bool(ann.get("edited")), "text": r["text"][:300]})
    subs = [r["subject"] for r in store.q("SELECT DISTINCT c.subject FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.img!=''" + (" AND d.verified=1" if verified_only else "") + " ORDER BY 1")]
    return {"total": total, "items": out, "subjects": subs}


def _fig_text(page: str, caption: str, labels: list[dict], description: str) -> str:
    return (f"Figure on {page}: {caption.strip() or 'labelled diagram'}" + (f" {description.strip()}" if description.strip() else "")
            + (" Labels read in the figure: " + "; ".join(l["t"] for l in labels) if labels else ""))[:1800]


async def set_labels(chunk_id: int, caption: str, labels: list[dict], description: str = "") -> bool:
    """A person corrects a figure: its caption, a description in their own words, and its labels (edited, removed, or drawn by hand). Search follows the new words."""
    r = store.q("SELECT c.loc, c.subject FROM kb_chunks c WHERE c.id=? AND c.img!=''", (chunk_id,))
    if not r:
        return False
    clean = []
    for l in labels[:120]:
        t = str(l.get("t", "")).strip()[:70]
        if not t:
            continue
        try:
            box = {k: min(1.0, max(0.0, float(l.get(k, 0)))) for k in "xywh"}
        except (TypeError, ValueError):
            continue
        clean.append({"t": t, **box, **({"by": "hand"} if l.get("by") == "hand" else {})})
    text = _fig_text("page " + r[0]["loc"].replace("p.", "") if r[0]["loc"].startswith("p.") else r[0]["loc"], caption, clean, description)
    ann = json.dumps({"caption": caption.strip(), "description": description.strip()[:1200], "labels": clean, "edited": True})
    try:
        v = np.asarray((await llm.embed([text]))[0], dtype=np.float32).tobytes()
        store.x("UPDATE kb_chunks SET text=?, ann=?, emb=? WHERE id=?", (text, ann, v, chunk_id))
    except llm.LLMError:
        store.x("UPDATE kb_chunks SET text=?, ann=? WHERE id=?", (text, ann, chunk_id))
    _cache.pop(r[0]["subject"], None)
    return True


def remove_figure(chunk_id: int) -> bool:
    r = store.q("SELECT subject FROM kb_chunks WHERE id=? AND img!=''", (chunk_id,))
    if not r:
        return False
    store.x("DELETE FROM kb_chunks WHERE id=?", (chunk_id,))
    _cache.pop(r[0]["subject"], None)
    return True


async def ingest_album(doc_id: int) -> None:
    """A zip of pictures (an image dataset, a folder of slides): every picture becomes a figure, titled from its folder and file name,
    with the words printed in it read as labels. Pictures whose name says they are masks are skipped. A person adds descriptions and labels afterwards."""
    import zipfile
    from PIL import Image
    d = store.q("SELECT * FROM kb_docs WHERE id=?", (doc_id,))
    if not d:
        return
    d = dict(d[0]); subject = d["subject"]
    try:
        _set(doc_id, status="reading", step="Opening the pictures", progress=0.02)
        out = DIR / "img" / str(doc_id); out.mkdir(parents=True, exist_ok=True)

        def unpack() -> list[tuple[str, str]]:
            got = []
            with zipfile.ZipFile(d["path"]) as z:
                names = [n for n in z.namelist() if n.lower().rsplit(".", 1)[-1] in ("jpg", "jpeg", "png", "webp") and "mask" not in n.lower() and not Path(n).name.startswith(".") and "__MACOSX" not in n]
                for i, n in enumerate(sorted(names)[:4000]):
                    try:
                        with z.open(n) as fh:
                            im = Image.open(fh); im.load()
                        if im.width < 200 or im.height < 200:
                            continue
                        im = im.convert("RGB"); im.thumbnail((1400, 1400))
                        name = f"a{i:05d}.jpg"                           # our own file name: nothing from inside the zip decides where a file is written
                        im.save(out / name, "JPEG", quality=85)
                        parts = [re.sub(r"[_\-]+", " ", p).strip() for p in Path(n).with_suffix("").parts[-3:]]
                        got.append((name, " · ".join(p for p in parts if p)))
                    except Exception:
                        continue
            return got
        pics = await asyncio.to_thread(unpack)
        if not pics:
            raise ValueError("No pictures were found in this zip file.")
        vocab = _medical_words()
        sem = asyncio.Semaphore(4)
        rows = []

        async def one(i: int, name: str, title: str):
            async with sem:
                labs = await asyncio.to_thread(_labels, out / name, vocab)
            rows.append((i, name, _fig_text(f"picture {i + 1}", title, labs, ""), json.dumps({"caption": title, "labels": labs})))
            if len(rows) % 20 == 0:
                _set(doc_id, progress=0.05 + 0.6 * len(rows) / len(pics), step=f"Reading labels: {len(rows)} of {len(pics)}")
        await asyncio.gather(*[one(i, n, t) for i, (n, t) in enumerate(pics)])
        rows.sort()
        store.x("DELETE FROM kb_chunks WHERE doc_id=?", (doc_id,))
        for i in range(0, len(rows), 32):
            batch = rows[i:i + 32]
            vecs = await llm.embed([r[2] for r in batch])
            for (n, name, text, ann), v in zip(batch, vecs):
                store.x("INSERT INTO kb_chunks(doc_id,subject,loc,loc_n,head,text,emb,img,ann) VALUES(?,?,?,?,?,?,?,?,?)", (doc_id, subject, f"picture {n + 1}", float(n + 1), "figure", text, np.asarray(v, dtype=np.float32).tobytes(), name, ann))
            _set(doc_id, progress=0.65 + 0.34 * min(1.0, (i + 32) / len(rows)), step=f"Saving {min(len(rows), i + 32)} of {len(rows)}")
        _cache.pop(subject, None)
        _set(doc_id, status="ready", chunks=len(rows), units=len(rows), progress=1.0, step=f"{len(rows)} pictures")
    except Exception as e:
        _set(doc_id, status="failed", error=f"{e.__class__.__name__}: {e}"[:300])



def docs(subject: str = "") -> list[dict]:
    sql = "SELECT * FROM kb_docs" + (" WHERE subject=?" if subject else "") + " ORDER BY id DESC"
    return [dict(r) for r in store.q(sql, (subject,) if subject else ())]


def remove(doc_id: int) -> None:
    d = store.q("SELECT path, subject FROM kb_docs WHERE id=?", (doc_id,))
    if not d:
        return
    store.x("DELETE FROM kb_chunks WHERE doc_id=?", (doc_id,)); store.x("DELETE FROM kb_docs WHERE id=?", (doc_id,))
    kag.forget(doc_id)
    _cache.pop(d[0]["subject"], None)
    try:
        p = Path(d[0]["path"])
        if p.exists() and p.resolve().is_relative_to(DIR.resolve()):
            p.unlink()
    except OSError:
        pass


def verify(doc_ids: list[int], on: bool = True, reviewer: str = "") -> int:
    """Only a named person can verify a file: the name and the time are kept, like a reviewed module."""
    if on and len(reviewer.strip()) < 2:
        raise ValueError("Enter the reviewer's name: verifying records who checked the content.")
    for i in doc_ids:
        store.x("UPDATE kb_docs SET verified=?, verified_by=?, verified_at=? WHERE id=?", (1 if on else 0, reviewer.strip()[:80] if on else "", time.time() if on else 0, i))
    _cache.clear()
    try:
        asyncio.get_running_loop().create_task(recheck_gaps())
    except RuntimeError:
        pass
    return len(doc_ids)


def sample(doc_id: int, n: int = 12) -> dict:
    """An even spread through the file (not just the start), plus its pictures, so a reviewer sees the whole file's quality in a minute."""
    d = store.q("SELECT * FROM kb_docs WHERE id=?", (doc_id,))
    if not d:
        raise ValueError("No such file.")
    d = dict(d[0])
    rows = [dict(r) for r in store.q("SELECT id, loc, head, text, img FROM kb_chunks WHERE doc_id=? ORDER BY loc_n, id", (doc_id,))]
    text = [r for r in rows if not r["img"]]
    pick = [text[int(i * len(text) / n)] for i in range(min(n, len(text)))] if text else []
    figs = []
    for r in [r for r in rows if r["img"]][:8]:
        lab = r["text"].split("Labels read in the figure:", 1)[1].strip()[:220] if "Labels read in the figure:" in r["text"] else ""
        figs.append({"loc": r["loc"], "image": f"/kbimg/{doc_id}/{r['img']}", "labels": lab})
    fixes, unknown = [], []
    if d["kind"] == "video":
        from collections import Counter
        fixes = [{"heard": r["heard"], "correct": r["correct"], "n": r["n"]} for r in store.q("SELECT heard, correct, COUNT(*) n FROM kb_edits WHERE doc_id=? GROUP BY heard, correct ORDER BY n DESC", (doc_id,))]
        common = _medical_words()
        words = Counter(w for r in rows for w in re.findall(r"[A-Za-z]{4,}", r["text"]) if w.lower() not in common)
        unknown = [w for w, _ in words.most_common(40)]
    return {"fixes": fixes, "unrecognised": unknown, "doc": {k: d[k] for k in ("id", "name", "subject", "kind", "units", "chunks", "ocr", "verified", "verified_by")}, "passages": [{"loc": r["loc"], "text": r["text"][:700]} for r in pick],
            "figures": figs, "total_passages": len(text), "from_speech": d["kind"] == "video"}


def stats() -> dict:
    subs = {}
    for r in store.q("SELECT subject, COUNT(*) docs, SUM(units) units, SUM(chunks) chunks, SUM(verified) verified, SUM(kind='video') videos, SUM(kind='image') images FROM kb_docs WHERE status='ready' GROUP BY subject"):
        subs[r["subject"]] = {"docs": r["docs"], "units": r["units"] or 0, "chunks": r["chunks"] or 0, "verified": r["verified"] or 0, "videos": r["videos"] or 0, "images": r["images"] or 0}
    busy = store.q("SELECT COUNT(*) n FROM kb_docs WHERE status IN ('queued','reading','learning')")[0]["n"]
    return {"subjects": subs, "total_docs": sum(s["docs"] for s in subs.values()), "total_chunks": sum(s["chunks"] for s in subs.values()), "busy": busy}


# ------------------------------------------------------------------ retrieval and answers
def _matrix(subject: str):
    if subject not in _cache:
        rows = store.q("SELECT c.id, c.doc_id, c.loc, c.head, c.text, c.emb, c.img, c.ann, d.name, d.kind, d.verified FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.subject=? AND d.status='ready' ORDER BY c.id", (subject,))
        _cache[subject] = ([{"id": r["id"], "doc_id": r["doc_id"], "doc": r["name"], "kind": r["kind"], "loc": r["loc"], "head": r["head"], "text": r["text"], "img": r["img"], "ann": r["ann"], "verified": bool(r["verified"]), "subject": subject} for r in rows],
                           np.vstack([np.frombuffer(r["emb"], dtype=np.float32) for r in rows]) if rows else np.zeros((0, 768), dtype=np.float32))
    return _cache[subject]


_bm: dict[str, tuple[int, dict, np.ndarray, float]] = {}
_pos: dict[str, tuple[int, dict[int, int]]] = {}
_W = re.compile(r"[a-z0-9]+")


def _bm25(subject: str, items: list[dict]):
    """Keyword index for one subject, rebuilt only when its passages change. Meaning-search alone loses exact terms (a nerve, a drug, a number) once a subject is large."""
    hit = _bm.get(subject)
    if hit and hit[0] == id(items):
        return hit
    inv: dict[str, list[tuple[int, int]]] = {}
    lens = np.zeros(len(items), dtype=np.float32)
    for i, it in enumerate(items):
        words = _W.findall((it["head"] + " " + it["text"]).lower())
        lens[i] = len(words) or 1
        tf: dict[str, int] = {}
        for w in words:
            if len(w) > 2:
                tf[w] = tf.get(w, 0) + 1
        for w, n in tf.items():
            inv.setdefault(w, []).append((i, n))
    _bm[subject] = (id(items), inv, lens, float(lens.mean()) if len(lens) else 1.0)
    return _bm[subject]


def _bm25_scores(subject: str, items: list[dict], q: list[str]) -> np.ndarray:
    _, inv, lens, avg = _bm25(subject, items)
    out = np.zeros(len(items), dtype=np.float32)
    N = len(items)
    for w in q:
        post = inv.get(w)
        if not post:
            continue
        idf = np.log(1 + (N - len(post) + 0.5) / (len(post) + 0.5))
        for i, n in post:
            out[i] += idf * (n * 2.2) / (n + 1.2 * (0.25 + 0.75 * lens[i] / avg))
    return out


async def retrieve(question: str, subjects: list[str] | None = None, verified_only: bool = False, k: int = 8, graph_on: bool = True) -> list[dict]:
    names = subjects or [r["subject"] for r in store.q("SELECT DISTINCT subject FROM kb_docs WHERE status='ready'")]
    try:
        e = np.asarray((await llm.embed([question], query=True))[0], dtype=np.float32)
    except llm.LLMError:
        return []
    want = set(tokens(question))
    graph = kag.hits(question, names) if graph_on else {}           # passages reached through the knowledge graph from the things the question names
    gmax = max(graph.values(), default=0.0) or 1.0
    out = []
    for s in names:
        items, mat = _matrix(s)
        if not items or mat.shape[1] != e.shape[0]:
            continue
        sims = mat @ e
        bm = _bm25_scores(s, items, [w for w in _W.findall(question.lower()) if len(w) > 2 and w in want])
        top_bm = float(bm.max()) or 1.0
        pos = _pos.get(s)
        if not pos or pos[0] != id(items):
            pos = _pos[s] = (id(items), {it["id"]: i for i, it in enumerate(items)})
        g = {pos[1][c]: v for c, v in graph.items() if c in pos[1]}
        pool = dict.fromkeys([int(i) for i in np.argsort(-sims)[:k * 3]] + [int(i) for i in np.argsort(-bm)[:k * 3] if bm[int(i)] > 0] + sorted(g, key=lambda i: -g[i])[:k * 3])
        for i in pool:
            it = items[i]
            if verified_only and not it["verified"]:
                continue
            kw = len(want & set(tokens(it["text"][:1500]))) / max(1, len(want))
            out.append({**it, "score": round(float(sims[i]) + 0.25 * kw + 0.3 * float(bm[i]) / top_bm + 0.3 * g.get(i, 0.0) / gmax, 3), "via_graph": i in g})
    out.sort(key=lambda x: -x["score"])
    return out


GEN = """You answer a medical student's question using ONLY the numbered passages below. They come from the teacher's own books and lectures.
Rules:
- Every sentence must be stated in the passages. Do not add anything from your own knowledge, even if you know it is true.
- After each sentence give the number(s) of the passage(s) that state it.
- Keep numbers, names, doses, criteria and spellings exactly as written.
- If the question asks for more than one thing ("which two", "name the types", "list"), give every one that the passages state, not just the first.
- A passage that only tells the student to describe, learn or know something is a study instruction, not an answer. Do not answer by restating it.
- If the passages do not answer the question, set "found" to false and write no sentences.
- First answer the exact question that was asked, in full, then add the closely related facts from the passages. Write short, clear sentences for a student: at most 7.

QUESTION: {q}

PASSAGES:
{passages}"""
GEN_SCHEMA = {"type": "object", "properties": {"found": {"type": "boolean"}, "sentences": {"type": "array", "items": {"type": "object", "properties": {"text": {"type": "string"}, "cites": {"type": "array", "items": {"type": "integer"}}}, "required": ["text", "cites"]}}}, "required": ["found", "sentences"]}
JUDGE = """Check each SENTENCE against its EVIDENCE. A sentence is supported only if every fact, name, number and criterion in it is stated in the evidence or follows directly from it.
If anything in the sentence is not in the evidence, it is NOT supported. Be strict.

{items}"""
JUDGE_SCHEMA = {"type": "object", "properties": {"verdicts": {"type": "array", "items": {"type": "object", "properties": {"i": {"type": "integer"}, "supported": {"type": "boolean"}}, "required": ["i", "supported"]}}}, "required": ["verdicts"]}
NOT_FOUND = "This is not in the loaded material."


def _where(p: dict) -> str:
    return f"{p['doc']}, {'minute ' + p['loc'] if p['kind'] == 'video' else p['loc']}"


def _with_neighbours(p: dict) -> str:
    """The passage plus the text just before and after it in the same file: a fact often runs across the break between two passages."""
    near = {r["id"]: r["text"] for r in store.q("SELECT id, text FROM kb_chunks WHERE doc_id=? AND id IN (?, ?)", (p["doc_id"], p["id"] - 1, p["id"] + 1))}
    return (near.get(p["id"] - 1, "")[-350:] + " " + p["text"] + " " + near.get(p["id"] + 1, "")[:550]).strip()


store.x("CREATE TABLE IF NOT EXISTS kb_answers(id INTEGER PRIMARY KEY, qnorm TEXT, toks TEXT, scope TEXT, stamp TEXT, answer TEXT, hits INTEGER DEFAULT 0, at REAL)")
store.x("CREATE INDEX IF NOT EXISTS kb_answers_q ON kb_answers(scope, stamp, qnorm)")
ANSWER_VER = "4"            # raise when the way answers are made changes, so old ready-made answers are not reused
_ASK = {"explain", "describe", "tell", "define", "give", "list", "name", "briefly", "please", "detail", "details", "about", "short", "note", "write", "state", "mention", "discuss", "what", "which", "know", "want", "question",
        "does", "did", "can", "could", "would", "should", "tell", "me", "kindly", "simple", "simply", "words", "meaning", "mean", "meant", "called", "known", "exactly", "basically", "sir", "madam", "doubt"}
_NEG = {"not", "no", "never", "except", "without", "false", "incorrect", "least", "absent", "cannot", "unlike", "non"}


def _kb_version() -> str:
    """Changes whenever the taught text or what is verified changes; a ready-made answer is only reused while this is the same."""
    c = store.q("SELECT COUNT(*) n, COALESCE(MAX(id),0) m FROM kb_chunks WHERE img IS NULL OR img=''")[0]
    d = store.q("SELECT COALESCE(SUM(verified),0) v, COUNT(*) n FROM kb_docs WHERE status='ready'")[0]
    return f"{ANSWER_VER}:{c['n']}:{c['m']}:{d['v']}:{d['n']}:{store.kv_get('kb_edit_rev', 0)}"       # the last part moves when a person edits a passage


def _stem(w: str) -> str:
    """One form for the forms of a word, so a reworded question is recognised: supply, supplies, supplied and supplying; muscle and muscles;
    kidney, kidneys and kidney's. Deliberately light: it never merges different words (nerve / nervous, media / medial stay apart)."""
    w = re.sub(r"[^a-z0-9]", "", re.sub(r"['’]s$", "", w))
    if len(w) > 5:
        for suf in ("ing", "ied", "ies", "ed", "es"):
            if w.endswith(suf):
                w = w[:-len(suf)]; break
        else:
            if w.endswith("s") and not w.endswith("ss"):
                w = w[:-1]
    elif len(w) > 4 and w.endswith("s") and not w.endswith("ss"):
        w = w[:-1]
    return w[:-1] if len(w) > 4 and w[-1] in "ey" else w


def _q_key(question: str) -> tuple[str, str]:
    words = _W.findall(question.lower())
    # the same question asked in other words has the same content words; negations and numbers must match too, or it is a different question
    content = {_stem(t) for t in tokens(question) if t not in _ASK} - {_stem(w) for w in _ASK} - {""}
    sig = sorted(content | {"~" + w for w in words if w in _NEG} | {"#" + w for w in words if w.isdigit()}) if content else []
    return " ".join(words), " ".join(sig)


def _cached(question: str, scope: str) -> dict | None:
    qn, sig = _q_key(question)
    if not sig:
        return None
    ver = _kb_version()
    r = store.q("SELECT id, answer FROM kb_answers WHERE scope=? AND stamp=? AND (qnorm=? OR toks=?) ORDER BY id DESC LIMIT 1", (scope, ver, qn, sig))
    if not r:
        return None
    store.x("UPDATE kb_answers SET hits=hits+1 WHERE id=?", (r[0]["id"],))
    try:
        return {**json.loads(r[0]["answer"]), "cached": True}
    except ValueError:
        return None


def _remember(question: str, scope: str, result: dict) -> None:
    qn, sig = _q_key(question)
    if sig:
        store.x("DELETE FROM kb_answers WHERE scope=? AND qnorm=?", (scope, qn))
        store.x("INSERT INTO kb_answers(qnorm,toks,scope,stamp,answer,at) VALUES(?,?,?,?,?,?)", (qn, sig, scope, _kb_version(), json.dumps(result), time.time()))


def answer_cache(clear: bool = False) -> dict:
    if clear:
        store.x("DELETE FROM kb_answers")
    else:
        store.x("DELETE FROM kb_answers WHERE stamp!=?", (_kb_version(),))          # out-of-date answers are dropped, never served
    r = store.q("SELECT COUNT(*) n, COALESCE(SUM(hits),0) h FROM kb_answers")[0]
    return {"ready": r["n"], "served": r["h"]}


async def answer(question: str, subjects: list[str] | None = None, verified_only: bool = False, model: str | None = None, expand: bool = False, cache: bool = True) -> dict:
    """An answer from the books. One that was already worked out (and checked) for the same question is given at once,
    for as long as the taught material and what is verified have not changed."""
    scope = f"{int(verified_only)}|{','.join(sorted(subjects or []))}"
    use = cache and not expand
    if use:
        hit = _cached(question, scope)
        if hit:
            return hit
    from . import clincalc, reasoner
    calc = clincalc.solve(question)
    trace_only = None
    if reasoner.applies(question) and not (calc and calc["answer"]):
        # A question with options, or a clinical case: reasoned in steps from calculated results and the books, every option judged,
        # and checked before an answer letter is given. See reasoner.py.
        kag.hold(400); kag.asking(400)
        try:
            rs = await reasoner.solve(question, subjects, verified_only, model)
        except Exception as e:                                        # reasoning must never take the ordinary answer down with it
            rs = None
            store.emit("kb", "reasoner_error", f"{e.__class__.__name__}: {e}"[:200])
        finally:
            kag.hold(0); kag.asking(0)
        trace_only = rs.get("trace") if rs else None                  # kept when the ordinary answer is given instead, so every question shows which check stopped it
        if rs and (rs["decided"] or rs["steps"] or rs["calc"]):
            r = {"answer": reasoner.text(rs, clincalc.split(question)[1]), "abstained": not rs["decided"], "cites": rs["cites"], "related": [], "figures": [],
                 "reason": rs["reason"], "stats": {"reasoned": len(rs["steps"]), "calls": rs["calls"], "calculated": len((rs["calc"] or {}).get("steps", []))},
                 "reasoned": {k: rs[k] for k in ("decided", "answer", "steps", "options", "missing", "checks", "reason")}, "worked": rs["calc"], "trace": rs.get("trace")}
            if use and rs["decided"]:                                 # only an answer that passed its checks is remembered
                _remember(question, scope, r)
            return r
    if calc:
        # Laboratory values in the question: the numbers, the range checks and the choice between options are worked out by code.
        # The model is only asked what the books say about the condition, as a separate lookup, and never sees the options.
        book: dict = {}
        if calc["lookup"]:
            kag.hold(240)
            try:
                book = await _answer_fresh(calc["lookup"], subjects, verified_only, model, False)
            except Exception:
                book = {}
            finally:
                kag.hold(0)
        has = bool(book) and not book.get("abstained")
        r = {"answer": calc["text"] + "\n" + calc["note"] + ("\n\nFrom your books: " + book["answer"] if has else ""), "abstained": False, "cites": book.get("cites", []) if has else [],
             "related": [], "figures": [], "stats": {**(book.get("stats") or {}), "calculated": len(calc["steps"])}, "worked": calc}
        if use:
            _remember(question, scope, r)
        return r
    kag.hold(240)                                                     # the person asking goes before the background reading
    try:
        r = await _answer_fresh(question, subjects, verified_only, model, expand)
    finally:
        kag.hold(0)
    if trace_only:
        r["reasoner_trace"] = trace_only
    if not r.get("abstained") and _off_subject(question, r.get("answer", "")):
        # every sentence was supported by a passage, but the passage is about something else (asked: serratus anterior; answered: the pectoral
        # nerves). A supported answer to a different question is still a wrong answer, so it is withheld.
        r = {"answer": NOT_FOUND, "abstained": True, "reason": "The passages found were about something else than what was asked.", "cites": [], "related": r.get("related", []),
             "figures": r.get("figures", []), "stats": {**r.get("stats", {}), "off_subject": 1}}
    if use and r.get("stats") and not r.get("abstained"):             # a failure or a "not in the books" is not an answer: never remembered, so it is looked at again
        _remember(question, scope, r)
    return r


_COMMON_LONG = set("arterial venous nervous innervation supply supplied vascular anterior posterior superior inferior lateral medial proximal distal following describe explain difference between structure structures function functions "
                   "important clinical clinically features feature treatment management anatomy physiology different question questions muscles supplied supplies "
                   "happens because through including related relation relations formation contents content boundaries branches arteries nerves expected answer".split())


def _off_subject(question: str, answer: str) -> bool:
    """True when the question names something specific (a long, uncommon word such as "serratus" or "musculocutaneous") and the answer
    mentions none of the specific things the question named."""
    q = question.split(" The expected answer is")[0]
    terms = [w for w in dict.fromkeys(re.findall(r"[a-z]{7,}", q.lower())) if w not in _COMMON_LONG]
    if not terms:
        return False
    low = answer.lower()
    return not any(w[:5] in low for w in terms)            # five letters: "arterial" matches "artery" (a different word for the same thing)


async def _answer_fresh(question: str, subjects: list[str] | None = None, verified_only: bool = False, model: str | None = None, expand: bool = False, graph_on: bool = True, want_related: bool = False) -> dict:
    """want_related: also list passages from other subjects that connect to the answer. Off for the chat: that search is the slowest step and the answer does not wait for it."""
    model = model or CFG["reason_model"]
    everything = await retrieve(question, subjects, verified_only, graph_on=graph_on)
    cands = [c for c in everything if not c.get("img")]            # a picture is shown, never quoted: a model's description of a figure can be wrong, so it is not evidence
    if not cands:
        return {"answer": NOT_FOUND, "abstained": True, "reason": "No material loaded for this.", "cites": [], "related": [], "stats": {"retrieved": 0, "statements": 0, "kept": 0}}
    top = cands[:6]
    for p in top:
        p["ctx"] = _with_neighbours(p) if expand else p["text"]
    prompt = (GEN if expand else GEN.replace("- First answer the exact question that was asked, in full, then add the closely related facts from the passages. Write short", "- Write short")).format(q=question, passages="\n\n".join(f"[{i + 1}] ({p['subject']} · {_where(p)}) {p['ctx'][:1500]}" for i, p in enumerate(top)))
    try:
        g = await llm.chat_json(prompt, GEN_SCHEMA, model=model, temperature=0, max_tokens=900)
    except llm.LLMError as e:
        return {"answer": "", "abstained": True, "reason": str(e), "cites": [], "related": [], "stats": {}}
    sents = [s for s in (g.get("sentences") or []) if s.get("text", "").strip()] if g.get("found") else []
    for s in sents:
        s["cites"] = [c for c in dict.fromkeys(s.get("cites") or []) if 1 <= c <= len(top)] or []
    sents = [s for s in sents if s["cites"]]                         # a sentence that cites nothing is not allowed
    # the "also in other subjects" check does not depend on the verdict, so it runs at the same time as the verification
    rel = (asyncio.create_task(_related_judged(question, " ".join(s["text"] for s in sents), cands, {top[c - 1]["id"] for s in sents for c in s["cites"]},
                                              top[sents[0]["cites"][0] - 1]["subject"] if sents else cands[0]["subject"], model))) if want_related else None
    kept = []
    if sents:
        items = "\n\n".join(f"ITEM {i}\nSENTENCE: {s['text']}\nEVIDENCE: " + " ".join(top[c - 1]["ctx"][:1500] for c in s["cites"]) for i, s in enumerate(sents))
        try:
            v = await llm.chat_json(JUDGE.format(items=items), JUDGE_SCHEMA, model=model, temperature=0, max_tokens=500)
            ok = {x["i"] for x in v.get("verdicts", []) if x.get("supported")}
        except llm.LLMError:
            ok = set()
        kept = [s for i, s in enumerate(sents) if i in ok and _grounded(s["text"], " ".join(top[c - 1]["ctx"] for c in s["cites"]), question)]
    stats = {"retrieved": len(cands), "statements": len(sents), "kept": len(kept), "dropped": len(sents) - len(kept)}
    if not kept:
        return {"answer": NOT_FOUND, "abstained": True, "reason": "Nothing in the material answers this with support." if not sents else "Every statement failed the check against the sources.", "cites": [], "related": (await rel if rel else []), "figures": _figures(everything, [], question), "stats": stats}
    used = list(dict.fromkeys(c for s in kept for c in s["cites"]))
    renum = {c: n + 1 for n, c in enumerate(used)}
    text = " ".join(f"{s['text'].strip()} " + "".join(f"[{renum[c]}]" for c in s["cites"]) for s in kept)
    cites = [{"n": renum[c], "doc_id": top[c - 1]["doc_id"], "doc": top[c - 1]["doc"], "kind": top[c - 1]["kind"], "loc": top[c - 1]["loc"], "subject": top[c - 1]["subject"],
              "verified": top[c - 1]["verified"], "quote": top[c - 1]["text"][:420], "image": f"/kbimg/{top[c - 1]['doc_id']}/{top[c - 1]['img']}" if top[c - 1].get("img") else ""} for c in used]
    return {"answer": text, "abstained": False, "cites": cites, "related": (await rel if rel else []), "figures": _figures(everything, [top[c - 1] for c in used], question), "stats": stats}


PLAN = """A medical student gave a question or a clinical case. Do not answer it. Break it into the separate things that must be looked up in the textbooks to answer it well.
Write 2 to 4 short, self-contained lookup questions (each must make sense on its own, naming the disease or structure; never "it" or "the patient").
Cover, where relevant: what the findings point to, the criteria or features that confirm it, the next investigation, the management, and the important complication or differential.
If the question is a plain single fact, give just 1 or 2.

QUESTION / CASE: {q}"""
PLAN_SCHEMA = {"type": "object", "properties": {"kind": {"type": "string"}, "lookups": {"type": "array", "items": {"type": "string"}}}, "required": ["lookups"]}
THINK = """You are reasoning like a careful doctor, using ONLY the numbered FACTS below. They were found in the teacher's verified books, each already checked against its source.
Work out the answer to the CASE / QUESTION as a short chain of steps.
Rules:
- Each step is either "fact" (a FACT stated as written) or "inference" (a conclusion that follows from the case details plus one or more FACTS, for example "the findings match the criteria in fact 2, so the diagnosis is X").
- Every step lists the FACT numbers it rests on. A step that rests on no fact is not allowed. Never add medical knowledge that is not in the FACTS, even if you know it.
- Details from the CASE itself may be used, but only as the starting point of an inference.
- "decision" is the final answer or recommended action in one or two sentences, only if the steps support it. If the FACTS are not enough to decide, set "decided" to false and say in "missing" what could not be found.
- "missing" lists what a complete answer would need that the FACTS do not contain (empty if nothing).
Do not recommend a dose or drug unless a FACT states it.

CASE / QUESTION: {q}

FACTS:
{facts}"""
THINK_SCHEMA = {"type": "object", "properties": {"decided": {"type": "boolean"}, "decision": {"type": "string"}, "steps": {"type": "array", "items": {"type": "object", "properties": {"kind": {"type": "string"}, "text": {"type": "string"}, "facts": {"type": "array", "items": {"type": "integer"}}}, "required": ["kind", "text", "facts"]}}, "missing": {"type": "array", "items": {"type": "string"}}}, "required": ["decided", "decision", "steps", "missing"]}
JUDGE_THINK = """Check each STEP against the CASE and its FACTS. A "fact" step is supported only if the FACTS state it. An "inference" step is supported only if it follows directly and logically from the CASE details and the FACTS it cites, with nothing added.
If the step brings in anything not in the CASE or the FACTS, or the logic does not hold, it is NOT supported. Be strict.

CASE: {q}

{items}"""


async def reason(question: str, subjects: list[str] | None = None, verified_only: bool = True, model: str | None = None) -> dict:
    """Thinking on top of the books: plan what to look up, look each thing up (cited and checked), then reason from those facts only to a decision.
    Every step names the facts it rests on, is checked again, and says whether it is stated in the books or inferred; whatever the books lack is listed, not guessed."""
    model = model or CFG["reason_model"]
    try:
        plan = await llm.chat_json(PLAN.format(q=question), PLAN_SCHEMA, model=model, temperature=0, max_tokens=300)
    except llm.LLMError as e:
        return {"decided": False, "decision": "", "steps": [], "missing": [], "reason": str(e), "lookups": [], "cites": []}
    looks = [x.strip() for x in plan.get("lookups", []) if x.strip()][:4] or [question]
    sem = asyncio.Semaphore(2)

    async def one(lq):
        async with sem:
            return await answer(lq, subjects, verified_only, model)
    got = await asyncio.gather(*[one(x) for x in looks])
    facts, cites, key = [], [], {}                                     # facts: (text, [global cite ids]); one global numbering of sources
    for a in got:
        if a.get("abstained"):
            continue
        local = {c["n"]: c for c in a["cites"]}
        for m in re.finditer(r"(.+?)((?:\[\d+\])+)\s*", a["answer"], re.S):
            ids = []
            for n in map(int, re.findall(r"\d+", m.group(2))):
                c = local.get(n)
                if c:
                    k = (c["doc_id"], c["loc"])
                    if k not in key:
                        key[k] = len(cites) + 1; cites.append({**c, "n": key[k]})
                    ids.append(key[k])
            if ids:
                facts.append((m.group(1).strip(), ids))
    looked = [{"q": x, "found": not g.get("abstained")} for x, g in zip(looks, got)]
    if not facts:
        return {"decided": False, "decision": "", "steps": [], "missing": [x["q"] for x in looked], "lookups": looked, "cites": [], "stats": {"facts": 0},
                "reason": "None of what this needs is in the verified material."}
    ftext = "\n".join(f"{i + 1}. {t}" for i, (t, _) in enumerate(facts))
    try:
        g = await llm.chat_json(THINK.format(q=question, facts=ftext), THINK_SCHEMA, model=model, temperature=0, max_tokens=1100)
    except llm.LLMError as e:
        return {"decided": False, "decision": "", "steps": [], "missing": [], "lookups": looked, "cites": cites, "reason": str(e)}
    steps = []
    for s in g.get("steps", []):
        fs = [f for f in dict.fromkeys(s.get("facts") or []) if 1 <= f <= len(facts)]
        if fs and s.get("text", "").strip():
            steps.append({"kind": "inference" if s.get("kind") == "inference" else "fact", "text": s["text"].strip(), "facts": fs})
    kept = []
    if steps:
        items = "\n\n".join(f"STEP {i} ({s['kind']})\nSTEP TEXT: {s['text']}\nFACTS: " + " ".join(facts[f - 1][0] for f in s["facts"]) for i, s in enumerate(steps))
        try:
            v = await llm.chat_json(JUDGE_THINK.format(q=question, items=items), JUDGE_SCHEMA, model=model, temperature=0, max_tokens=500)
            ok = {x["i"] for x in v.get("verdicts", []) if x.get("supported")}
        except llm.LLMError:
            ok = set()
        kept = [s for i, s in enumerate(steps) if i in ok]
    decided = bool(g.get("decided") and g.get("decision", "").strip() and kept and len(kept) == len(steps))   # a decision stands only if every step under it passed
    for s in kept:
        s["cites"] = sorted({c for f in s["facts"] for c in facts[f - 1][1]})
    used = sorted({c for s in kept for c in s["cites"]})
    return {"decided": decided, "decision": g.get("decision", "").strip() if decided else "", "steps": kept, "missing": list(g.get("missing") or []) + [x["q"] for x in looked if not x["found"]],
            "lookups": looked, "cites": [c for c in cites if c["n"] in used], "stats": {"facts": len(facts), "steps": len(steps), "kept": len(kept)},
            "reason": "" if decided else ("Some steps failed the check, so no decision is given." if len(kept) != len(steps) else "The verified material does not contain enough to decide.")}


REL = """A student asked a question. For each PASSAGE below (each is from a DIFFERENT subject than the answer) decide whether it gives closely connected information about the SAME structure, condition, process or drug,
so that a student who read the answer would learn something genuinely linked from it (for example the disease that affects the structure, or the structure a disease involves).
Be strict: sharing a general word such as "nerve", "pain" or "membrane" is NOT enough. If in doubt, answer false.

QUESTION: {q}
ANSWER GIVEN: {a}

{items}"""
REL_SCHEMA = {"type": "object", "properties": {"verdicts": {"type": "array", "items": {"type": "object", "properties": {"i": {"type": "integer"}, "related": {"type": "boolean"}}, "required": ["i", "related"]}}}, "required": ["verdicts"]}


async def _related_judged(question: str, answer_text: str, cands: list[dict], used: set[int], primary: str, model: str) -> list[dict]:
    """The same topic as it appears in OTHER subjects, keeping only passages a strict check says are really connected (scores alone cannot tell)."""
    pool, per = [], {}
    for c in cands:
        if c["id"] in used or c["subject"] == primary or per.get(c["subject"], 0) >= 4:
            continue
        per[c["subject"]] = per.get(c["subject"], 0) + 1
        pool.append(c)
    pool = pool[:12]
    if not pool:
        return []
    items = "\n\n".join(f"PASSAGE {i} ({c['subject']}): {c['text'][:520]}" for i, c in enumerate(pool))
    try:
        v = await llm.chat_json(REL.format(q=question, a=answer_text[:500] or "(no answer was found)", items=items), REL_SCHEMA, model=model, temperature=0, max_tokens=300)
    except llm.LLMError:
        return []
    ok = {x["i"] for x in v.get("verdicts", []) if x.get("related")}
    out, seen = [], {}
    for i, c in enumerate(pool):
        if i in ok and seen.get(c["subject"], 0) < 2:
            seen[c["subject"]] = seen.get(c["subject"], 0) + 1
            out.append({"subject": c["subject"], "doc": c["doc"], "where": _where(c), "snippet": c["text"][:260], "score": c["score"]})
    return out[:6]


_NUM = re.compile(r"\d+(?:[.,]\d+)?")


def _grounded(sentence: str, evidence: str, question: str) -> bool:
    """A sentence may not contain a number, or a long technical word, that is not in the passages it cites (or in the question). Checked in code, so a lenient model cannot wave it through."""
    ev = re.sub(r"[^a-z0-9. ]+", " ", (evidence + " " + question).lower())
    for n in _NUM.findall(sentence):
        if n.replace(",", ".") not in ev.replace(",", "."):
            return False
    for w in _W.findall(sentence.lower()):
        if len(w) >= 9 and not w.isdigit() and w[:7] not in ev:
            return False
    return True


def _pagenum(loc: str) -> int:
    m = re.search(r"\d+", loc or "")
    return int(m.group(0)) if m else -1


def _fig_out(c: dict) -> dict:
    try:
        ann = json.loads(c.get("ann") or "{}")
    except ValueError:
        ann = {}
    labels = ann.get("labels") or []
    lab = "; ".join(l["t"] for l in labels) or (c["text"].split("Labels read in the figure:", 1)[1].strip()[:240] if "Labels read in the figure:" in c["text"] else "")
    cap = ann.get("caption") or ""
    return {"id": c["id"], "doc": c["doc"], "subject": c["subject"], "loc": c["loc"], "image": f"/kbimg/{c['doc_id']}/{c['img']}", "caption": cap or lab or "Figure", "description": ann.get("description") or "", "labels": lab, "boxes": labels,
            "ai_description": "", "verified": c["verified"]}


def _figures(cands: list[dict], cited: list[dict], question: str = "") -> list[dict]:
    """The pictures that go with an answer: first the figures printed on the pages the answer cites (or the page beside them),
    then figures whose own caption or labels name what was asked. At most three."""
    pages = {(c["doc_id"], _pagenum(c["loc"])) for c in cited if c["kind"] == "pdf"}
    want = set(tokens(question))
    near, named = [], []
    for c in cands[:120]:
        if not c.get("img"):
            continue
        if any(c["doc_id"] == d and abs(_pagenum(c["loc"]) - p) <= 1 for d, p in pages):
            near.append(c)
        elif want:
            try:
                title = (json.loads(c.get("ann") or "{}").get("caption") or "") + " " + (json.loads(c.get("ann") or "{}").get("description") or "")
            except ValueError:
                title = ""
            hit = len(want & set(tokens(title)))                      # the book's caption (or the teacher's description), not the loose words read inside the picture
            if title.strip() and hit >= min(2, len(want)) and hit / len(want) >= 0.75:      # the figure must name nearly everything that was asked
                named.append((hit, c))
    # among figures near the cited pages, the ones that also name the topic come first
    near.sort(key=lambda c: -len(want & set(tokens(c["text"]))))
    out, seen = [], set()
    for c in near[:2] + [c for _, c in sorted(named, key=lambda x: -x[0])]:
        if c["id"] not in seen:
            seen.add(c["id"]); out.append(_fig_out(c))
        if len(out) >= 3:
            break
    return out


def _related(cands: list[dict], used: set[int], primary: str = "") -> list[dict]:
    """The same topic as it appears in OTHER subjects: this is how the models correlate."""
    if not cands:
        return []
    best = cands[0]["score"]
    primary = primary or cands[0]["subject"]
    out, seen = [], {}
    for c in cands:
        if c["id"] in used or c["subject"] == primary or c["score"] < max(0.45, best * 0.72) or seen.get(c["subject"], 0) >= 2:
            continue
        seen[c["subject"]] = seen.get(c["subject"], 0) + 1
        out.append({"subject": c["subject"], "doc": c["doc"], "where": _where(c), "snippet": c["text"][:260], "score": c["score"]})
    return out[:6]


# ------------------------------------------------------------------ self-test: how well does it answer from its own sources?
QG = """From this passage, write ONE specific exam-style question that can be answered only from it, and the answer in at most 20 words using the passage's own facts.
Do not mention "the passage" or "the text".

PASSAGE: {text}"""
QG_SCHEMA = {"type": "object", "properties": {"question": {"type": "string"}, "answer": {"type": "string"}}, "required": ["question", "answer"]}
SAME = """QUESTION: {q}
GOLD ANSWER: {gold}
CANDIDATE ANSWER: {cand}

Does the candidate give the same key fact(s) as the gold answer, with nothing in it that contradicts the gold answer? Extra detail is fine."""
SAME_SCHEMA = {"type": "object", "properties": {"correct": {"type": "boolean"}}, "required": ["correct"]}
tests: dict[int, dict] = {}


async def start_selftest(n: int, subject: str = "", expand: bool = False, replay: bool = False) -> dict:
    if any(not t["finished"] for t in tests.values()):
        raise ValueError("A self-test is already running.")
    if replay:                                           # the same questions as last time, against whatever is learned now
        saved = store.kv_get("kb_testset") or []
        if not saved:
            raise ValueError("No saved question set yet: run a normal check first.")
        tid = int(time.time())
        tests[tid] = {"id": tid, "expand": expand, "replay": True, "n": len(saved), "done": 0, "retrieved": 0, "correct": 0, "abstained": 0, "wrong": 0, "finished": False, "items": [], "error": "", "set": []}
        asyncio.create_task(_selftest(tid, saved, expand, True))
        return {"id": tid}
    rows = store.q("SELECT c.id, c.subject, c.text, c.loc, d.name FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE d.status='ready' AND length(c.text)>350 AND c.head!='from speech'"
                   + (" AND c.subject=?" if subject else "") + " ORDER BY ((c.id * 2654435761) % 4294967296) LIMIT ?", ((subject, n) if subject else (n,)))   # the same sample every time, so two versions can be compared
    if not rows:
        raise ValueError("Nothing to test yet: add some documents first.")
    tid = int(time.time())
    tests[tid] = {"id": tid, "expand": expand, "n": len(rows), "done": 0, "retrieved": 0, "correct": 0, "abstained": 0, "wrong": 0, "finished": False, "items": [], "error": "", "set": []}
    asyncio.create_task(_selftest(tid, [dict(r) for r in rows], expand))
    return {"id": tid}


async def _selftest(tid: int, rows: list[dict], expand: bool = False, replay: bool = False) -> None:
    t = tests[tid]
    try:
        for r in rows:
            try:
                if replay:
                    q, gold = r["q"], r["gold"]
                    cands = await retrieve(q)
                    hit = any(c["doc"] == r["doc"] and c["loc"] == r["loc"] for c in cands[:6])
                    where = f"{r['doc']}, {r['loc']}"
                else:
                    qg = await llm.chat_json(QG.format(text=r["text"][:1200]), QG_SCHEMA, model=CFG["reason_model"], temperature=0, max_tokens=200)
                    q, gold = qg["question"].strip(), qg["answer"].strip()
                    cands = await retrieve(q)
                    hit = any(c["id"] == r["id"] for c in cands[:6])
                    where = f"{r['name']}, {r['loc']}"
                    t["set"].append({"q": q, "gold": gold, "doc": r["name"], "loc": r["loc"]})
                a = await answer(q, expand=expand, cache=False)                      # a test must measure the engine, not replay old answers
                if a["abstained"]:
                    t["abstained"] += 1; verdict = "abstained"
                else:
                    v = await llm.chat_json(SAME.format(q=q, gold=gold, cand=a["answer"]), SAME_SCHEMA, model=CFG["reason_model"], temperature=0, max_tokens=20)
                    verdict = "correct" if v.get("correct") else "wrong"
                    t["correct" if verdict == "correct" else "wrong"] += 1
                t["retrieved"] += 1 if hit else 0
                t["items"].append({"q": q, "gold": gold, "got": a["answer"][:300], "verdict": verdict, "found_source": hit, "where": where})
            except (llm.LLMError, KeyError, ValueError):
                t["n"] -= 1
            t["done"] += 1
    except Exception as e:
        t["error"] = f"{e.__class__.__name__}: {e}"[:200]
    t["finished"] = True
    if not replay and t["set"]:
        store.kv_set("kb_testset", t["set"])
    store.kv_set("kb_selftest", {k: t[k] for k in ("id", "n", "retrieved", "correct", "abstained", "wrong", "expand")} | {"at": time.time()})


# ------------------------------------------------------------------ the loop: what students asked that the books could not answer
store.x("""CREATE TABLE IF NOT EXISTS kb_gaps(id INTEGER PRIMARY KEY, qnorm TEXT UNIQUE, question TEXT, asked INTEGER DEFAULT 1, first REAL, last REAL,
  status TEXT DEFAULT 'open', checked REAL DEFAULT 0, tries INTEGER DEFAULT 0)""")
gap_job = {"running": False, "done": 0, "total": 0, "resolved": 0, "at": 0.0}


def log_gap(question: str) -> None:
    """A student asked something and the verified books had no supported answer. Kept so a teacher sees what is missing, and so it is tried again when material is added."""
    qn = " ".join(_W.findall(question.lower()))[:300]
    if len(qn) < 8 or len(qn.split()) < 2:
        return
    now = time.time()
    if store.q("SELECT 1 FROM kb_gaps WHERE qnorm=?", (qn,)):
        store.x("UPDATE kb_gaps SET asked=asked+1, last=?, status=CASE WHEN status='dismissed' THEN status ELSE 'open' END WHERE qnorm=?", (now, qn))
    else:
        store.x("INSERT INTO kb_gaps(qnorm,question,first,last) VALUES(?,?,?,?)", (qn, question.strip()[:400], now, now))


def gaps() -> dict:
    rows = [dict(r) for r in store.q("SELECT id, question, asked, last, status, checked, tries FROM kb_gaps WHERE status!='dismissed' ORDER BY (status='open') DESC, asked DESC, last DESC LIMIT 200")]
    return {"open": [r for r in rows if r["status"] == "open"], "resolved": [r for r in rows if r["status"] == "resolved"][:50], "job": gap_job}


def gap_dismiss(gid: int) -> None:
    store.x("UPDATE kb_gaps SET status='dismissed' WHERE id=?", (gid,))


async def recheck_gaps(limit: int = 40) -> None:
    """Ask the open questions again. One that can now be answered from the verified books is marked resolved, and its answer is ready at once for the next student."""
    if gap_job["running"]:
        return
    rows = store.q("SELECT id, question FROM kb_gaps WHERE status='open' ORDER BY asked DESC, last DESC LIMIT ?", (limit,))
    if not rows:
        return
    gap_job.update(running=True, done=0, total=len(rows), resolved=0, at=time.time())
    try:
        for r in rows:
            try:
                a = await answer(r["question"], verified_only=True)
            except Exception:
                a = None
            ok = bool(a and not a.get("abstained"))
            store.x("UPDATE kb_gaps SET status=?, checked=?, tries=tries+1 WHERE id=?", ("resolved" if ok else "open", time.time(), r["id"]))
            gap_job["done"] += 1; gap_job["resolved"] += int(ok)
    finally:
        gap_job["running"] = False


# ------------------------------------------------------------------ measured against real exam questions (never used for teaching)
EXAM_JUDGE = """A student's question has options. An ANSWER was written from textbooks (without seeing the options). Decide which option the ANSWER supports.
Choose a letter only if the ANSWER clearly states or directly implies that option. If it does not settle the question, choose "none".

QUESTION: {q}
OPTIONS:
{o}

ANSWER: {a}"""
exam_job: dict = {"running": False}


async def start_examcheck(subject: str, n: int = 30, seed: int = 7) -> dict:
    if exam_job.get("running"):
        raise ValueError("An exam check is already running.")
    import random
    rows = [dict(r) for r in store.q("SELECT id, stem, options, answer FROM questions WHERE kind='mcq' AND subject=? AND exam='NEET PG' AND (quality IS NULL OR quality='') AND length(stem) BETWEEN 40 AND 400", (subject,))]
    if len(rows) < 5:
        raise ValueError(f"There are not enough exam questions for {subject} in the question bank.")
    random.Random(seed).shuffle(rows)                               # the same questions every time, so two runs can be compared
    rows = rows[:max(5, min(n, 100))]
    exam_job.clear(); exam_job.update(running=True, subject=subject, n=len(rows), done=0, right=0, wrong=0, unanswered=0, started=time.time(), items=[], error="")
    asyncio.create_task(_examcheck(subject, rows))
    return {"ok": True, "n": len(rows)}


async def _examcheck(subject: str, rows: list[dict]) -> None:
    schema = {"type": "object", "properties": {"choice": {"type": "string"}}, "required": ["choice"]}
    try:
        for r in rows:
            if not exam_job.get("running"):
                break
            try:
                opts = json.loads(r["options"])
                a = await answer(r["stem"], [subject], True, cache=False)
                if a.get("abstained") or not a.get("answer"):
                    verdict, chose = "unanswered", ""
                else:
                    j = await llm.chat_json(EXAM_JUDGE.format(q=r["stem"], o="\n".join(f"{k}. {v}" for k, v in opts), a=a["answer"]), schema, model=CFG["reason_model"], temperature=0, max_tokens=60)
                    chose = (j.get("choice") or "").strip().upper()[:1]
                    verdict = "right" if chose == r["answer"] else ("unanswered" if chose not in ("A", "B", "C", "D") else "wrong")
            except Exception as e:
                verdict, chose, a = "unanswered", "", {"answer": f"(failed: {e})"}
            exam_job["done"] += 1; exam_job[verdict] += 1
            exam_job["items"].append({"q": r["stem"][:300], "verdict": verdict, "gold": r["answer"], "chose": chose, "answer": (a.get("answer") or "")[:400]})
    finally:
        exam_job["running"] = False; exam_job["finished"] = time.time()
        hist = store.kv_get("kb_examchecks", []) or []
        hist.append({k: exam_job.get(k) for k in ("subject", "n", "done", "right", "wrong", "unanswered", "started", "finished")})
        store.kv_set("kb_examchecks", hist[-30:])


def examcheck_status() -> dict:
    return {"current": exam_job, "history": (store.kv_get("kb_examchecks", []) or [])[::-1][:10]}
