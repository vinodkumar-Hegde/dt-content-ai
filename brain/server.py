"""HTTP API and web UI for the brain. Run with:  ./run.sh"""
from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import atlas3d, kag, models3d, motion, sources as srcmem
from . import vizcache, chats, imaging, diagram_lib, tests as tst
from . import aiengine, kb, trainer, sim, simcases, bank, cases, diagrams, exam, formulas, learning, library, llm, medboard, mind, mnemonics, modules, senses, sources, studio, syllabus, validated, webdraft
from .config import CFG, MEMORY, ROOT
from .memory import store

WEB = ROOT / "web"
MAX_FILE = 40 * 1024 * 1024


def _backup_db() -> None:
    """A consistent copy of the database every 30 minutes (the last 8 are kept), so a bad moment never costs a day's work."""
    import sqlite3
    d = MEMORY / "backups"
    d.mkdir(exist_ok=True)
    dest = d / time.strftime("brain-%Y%m%d-%H%M.db")
    src = sqlite3.connect(str(MEMORY / "brain.db"))
    try:
        if src.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] < 5:
            return                                           # never replace good backups with an empty database
        out = sqlite3.connect(str(dest))
        src.backup(out)
        out.close()
    finally:
        src.close()
    for old in sorted(d.glob("brain-*.db"))[:-8]:
        old.unlink()


async def _backup_loop():
    while True:
        try:
            await asyncio.get_running_loop().run_in_executor(None, _backup_db)
        except Exception as e:  # noqa: BLE001
            print("backup failed:", e)
        await asyncio.sleep(1800)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if store.kv_get("embed_model") is None:
        store.kv_set("embed_model", CFG["embed_model"])
    if store.q("SELECT 1 FROM memories WHERE source='dialogue' LIMIT 1"):
        store.delete_source("dialogue")   # older versions stored the brain's own replies as memories; they polluted recall
    asyncio.get_running_loop().run_in_executor(None, lambda: bank.search("heart failure diabetes anaemia fracture"))   # warm the question-bank index
    for d in store.q("SELECT id FROM kb_docs WHERE status IN ('queued','reading','learning')"):   # a restart must not strand a file half-read
        store.x("DELETE FROM kb_chunks WHERE doc_id=?", (d["id"],)); kb._set(d["id"], status="queued", progress=0, step="Restarting the read", error="")
        asyncio.create_task(kb.ingest(d["id"]))
    models3d.seed()
    try:
        atlas3d.seed()                                             # prepared open models not yet listed in the 3-D atlas
    except Exception as e:                                         # a bad catalogue must not stop the app from starting
        print("atlas3d seed failed:", e)
    if not store.kv_get("adaptive_labels_built"):
        asyncio.create_task(adaptive.build_labels())                 # first run: sort the question bank into syllabus topics
    asyncio.get_running_loop().run_in_executor(None, lambda: [adaptive.pool(k) for k in list(adaptive.tree()["skills"])])   # load each topic's questions now, so the first student does not wait for it
    kag.kick()                                                     # go on reading the books into the knowledge graph where it stopped
    kb.resume_pictures()                                           # and reading the pictures of any book that was cut short
    from . import autopilot                                        # sees to everything a source needs after it is added, with nothing to press
    tasks = [asyncio.create_task(autopilot.keeper()), asyncio.create_task(_backup_loop()), asyncio.create_task(llm.warm_up()), asyncio.create_task(senses.preload()), asyncio.create_task(mind.enrichment_worker()), asyncio.create_task(mind.reflection_loop())]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Brain", lifespan=lifespan)
@app.middleware("http")
async def lan_guard(request: Request, call_next):
    """Students can use the app from an iPad on the same network. The admin pages and their data stay on the computer that runs the server."""
    p = request.url.path
    if (p.startswith("/admin") or p.startswith("/api/admin")) and (request.client.host if request.client else "") not in ("127.0.0.1", "::1", "localhost"):
        return JSONResponse({"detail": "The admin portal can only be opened on the computer that runs the tutor."}, status_code=403)
    return await call_next(request)


@app.get("/sw.js")
async def service_worker():
    return FileResponse(WEB / "sw.js", media_type="application/javascript", headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"})


@app.middleware("http")
async def no_stale(request: Request, call_next):
    """The browser must check for a newer page and script every time, so a changed screen never runs on old code."""
    r = await call_next(request)
    p = request.url.path
    if p == "/" or p.startswith("/static/") or p.startswith("/admin"):
        r.headers["Cache-Control"] = "no-cache"
    return r


app.mount("/static", StaticFiles(directory=WEB), name="static")
app.mount("/media", StaticFiles(directory=modules.MEDIA), name="media")
app.mount("/motion", StaticFiles(directory=motion.DIR), name="motion")     # the built pages and films of "Anatomy in motion"


@app.exception_handler(llm.LLMError)
async def llm_error(_: Request, e: llm.LLMError):
    return JSONResponse({"detail": str(e)}, status_code=503)


@app.exception_handler(ValueError)
async def value_error(_: Request, e: ValueError):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.get("/")
async def index():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/media/{name}")
async def media(name: str):
    path = (MEMORY / "media" / name).resolve()
    if path.parent != (MEMORY / "media").resolve() or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path)


# ------------------------------------------------------------------------ state
@app.get("/api/state")
async def state():
    return {
        "stats": store.stats(),
        "ollama": await llm.health(),
        "speech": senses.status(),
        "models": {k: CFG[k] for k in ("reason_model", "answer_model", "fast_model", "vision_model", "embed_model")},
        "reindex_needed": store.kv_get("embed_model") != CFG["embed_model"],
        "last_sleep": store.kv_get("last_sleep", 0),
        "learning": learning.status(),
    }


@app.get("/api/graph")
async def graph():
    return store.graph()


@app.get("/api/events")
async def events(request: Request):
    q = store.bus.subscribe()

    async def gen():
        try:
            yield "retry: 2000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {json.dumps(ev)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            store.bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-store"})


@app.get("/api/activity")
async def activity(limit: int = 60):
    return [dict(r) for r in store.q("SELECT ts, region, type, detail FROM events ORDER BY id DESC LIMIT ?", (min(limit, 300),))]


# ------------------------------------------------------------------------ think
class ThinkIn(BaseModel):
    message: str
    session: str = "default"
    deep: bool = False
    lang: str = "en"
    context: str = ""
    source: str = ""


@app.post("/api/think")
async def think(body: ThinkIn):
    if not body.message.strip():
        raise HTTPException(400, "Empty message.")

    async def gen():
        try:
            async for ev in mind.think(body.message.strip(), body.session, body.deep, body.lang, body.source, body.context):
                yield json.dumps(ev) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"
        except Exception as e:  # surface, don't swallow
            yield json.dumps({"type": "error", "text": f"{e.__class__.__name__}: {e}"}) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


@app.post("/api/lesson")
async def lesson(body: ThinkIn):
    if not body.message.strip():
        raise HTTPException(400, "Empty message.")

    async def gen():
        try:
            async for ev in mind.lesson(body.message.strip(), body.session, body.lang, body.context, body.source):
                yield json.dumps(ev) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"
        except Exception as e:
            yield json.dumps({"type": "error", "text": f"{e.__class__.__name__}: {e}"}) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


def _ndjson(agen):
    async def gen():
        try:
            async for ev in agen:
                yield json.dumps(ev) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"
        except Exception as e:
            yield json.dumps({"type": "error", "text": f"{e.__class__.__name__}: {e}"}) + "\n"
    return StreamingResponse(gen(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------------- exam
class SolveIn(BaseModel):
    text: str = ""
    question_id: int = 0
    lang: str = "en"
    session: str = "default"


@app.post("/api/solve")
async def solve(body: SolveIn):
    if body.question_id:
        rows = store.q("SELECT * FROM questions WHERE id=? AND kind='mcq'", (body.question_id,))
        if not rows:
            raise HTTPException(404, "That question is no longer in the bank.")
        q = exam.row(rows[0])
    else:
        q = exam.parse_mcq(body.text)
        if not q:
            raise HTTPException(400, "I could not find a question with options (A, B, C, D) in that text.")
    return _ndjson(exam.solve(q, body.lang, body.session))


class EssayIn(BaseModel):
    question: str


@app.post("/api/essay")
async def essay(body: EssayIn):
    if len(body.question.strip()) < 8:
        raise HTTPException(400, "Enter the essay question.")
    return _ndjson(exam.essay(body.question.strip()))


@app.get("/api/exam/meta")
async def exam_meta():
    counts = {f"{r['exam']}|{r['kind']}": r["c"] for r in store.q("SELECT exam, kind, COUNT(*) c FROM questions GROUP BY exam, kind")}
    return {"subjects": exam.SUBJECTS, "exams": exam.EXAMS, "counts": counts, "tutors": CFG.get("tutors") or {}, "bank": bank.counts()}


@app.post("/api/admin/bank/audit")
async def bank_audit():
    """Re-check the question bank and hold back wrong-keyed, duplicate, solution-less and non-MBBS questions (nothing is deleted)."""
    return bank.audit()


@app.post("/api/admin/bank/repair-hyphens")
async def bank_repair_hyphens(apply: bool = False):
    """Join words that the source PDFs split at line ends. Without apply=true it only reports what it would change."""
    return bank.repair_hyphens(apply)


@app.get("/api/pyq")
async def pyq(subject: str = "", topic: str = "", q: str = "", real: bool = True, limit: int = 20, offset: int = 0):
    """Previous-year questions with the solution ready. real=true: only questions from actual NEET PG papers; false: also test-series questions."""
    limit, offset = max(1, min(limit, 100)), max(0, offset)
    where, args = "kind='mcq' AND quality=''", []
    if real:
        where += " AND source LIKE 'NEET PG exam%'"
    if subject:
        where += " AND subject=?"; args.append(subject)
    if topic:
        where += " AND topic=?"; args.append(topic)
    if q.strip():
        ids = [r["id"] for r in bank.search(q, 200, subject=subject)]
        if not ids:
            return {"total": 0, "items": [], "subjects": [], "topics": []}
        where += f" AND id IN ({','.join('?' * len(ids))})"; args += ids
    total = store.q(f"SELECT COUNT(*) FROM questions WHERE {where}", args)[0][0]
    items = [exam.row(r) for r in store.q(f"SELECT * FROM questions WHERE {where} ORDER BY id LIMIT ? OFFSET ?", (*args, limit, offset))]
    base = "kind='mcq' AND quality=''" + (" AND source LIKE 'NEET PG exam%'" if real else "")
    subjects = [{"subject": r["subject"], "n": r["n"]} for r in store.q(f"SELECT subject, COUNT(*) n FROM questions WHERE {base} GROUP BY subject ORDER BY n DESC")]
    topics = [{"topic": r["topic"], "n": r["n"]} for r in store.q(f"SELECT topic, COUNT(*) n FROM questions WHERE {base}{' AND subject=?' if subject else ''} AND topic!='' GROUP BY topic ORDER BY n DESC LIMIT 200", ((subject,) if subject else ()))]
    return {"total": total, "items": items, "subjects": subjects, "topics": topics}


@app.get("/api/questions")
async def questions(exam_name: str = "", subject: str = "", kind: str = "", q: str = ""):
    return exam.list_questions(exam_name, subject, kind, q)


class ImportIn(BaseModel):
    text: str
    exam: str = "NEET PG"
    subject: str = ""
    year: str = ""
    kind: str = "mcq"


@app.post("/api/questions/import")
async def questions_import(body: ImportIn):
    if len(body.text.strip()) < 15:
        raise HTTPException(400, "Paste the questions first.")
    return exam.import_questions(body.text, body.exam, body.subject, body.year.strip()[:12], body.kind)


@app.post("/api/questions/import-file")
async def questions_import_file(file: UploadFile = File(...), exam_name: str = Form("NEET PG"), subject: str = Form(""),
                                year: str = Form(""), kind: str = Form("mcq")):
    text = senses.read_text(file.filename or "questions.txt", await file.read())
    return exam.import_questions(text, exam_name, subject, year.strip()[:12], kind)


class GenIn(BaseModel):
    exam: str = "NEET PG"
    subject: str = "Medicine"
    topic: str = ""
    kind: str = "mcq"


@app.post("/api/questions/generate")
async def questions_generate(body: GenIn):
    return await exam.generate(body.exam, body.subject, body.topic.strip()[:80], body.kind)


@app.delete("/api/questions/{qid}")
async def questions_delete(qid: int):
    store.x("DELETE FROM questions WHERE id=?", (qid,))
    return {"ok": True}


# ---------------------------------------------------------------- image library and 3D atlas
@app.get("/library/{name}")
async def library_file(name: str):
    path = (library.DIR / name).resolve()
    if path.parent != library.DIR.resolve() or not path.is_file():
        raise HTTPException(404)
    return FileResponse(path, headers={"Cache-Control": "max-age=86400"})


@app.get("/api/library")
async def library_list(q: str = "", kind: str = "", subject: str = "", status: str = "", limit: int = 150):
    return {"images": library.listing(q, kind, subject, status, max(1, min(limit, 5000))), "summary": library.summary()}


@app.get("/api/library/outline")
async def library_outline():
    """Subject > Topic > Subtopic, with how many images each holds."""
    return {"subjects": library.outline()}


class PlaceIn(BaseModel):
    subject: str
    section: str = ""
    topic: str


@app.put("/api/admin/library/{image_id}/place")
async def library_place(image_id: int, body: PlaceIn):
    """Move an image to another Subject > Topic > Subtopic."""
    if not body.subject.strip() or not body.topic.strip():
        raise HTTPException(400, "Give the subject and the subtopic.")
    library.place(image_id, body.subject, body.section, body.topic)
    return {"ok": True}


@app.get("/api/library/find")
async def library_find(q: str, n: int = 3):
    return library.find(q, max(1, min(n, 8)))


@app.get("/api/admin/library/uploads")
def library_uploads():
    return [dict(r) for r in library.store.q("SELECT id, topic, caption, file FROM images WHERE source_url LIKE 'upload:%' ORDER BY id DESC")]


@app.post("/api/admin/library/upload")
async def library_upload(files: list[UploadFile] = File(...), topic: str = Form(""), description: str = Form(""), subject: str = Form("")):
    """Faculty pictures for the board: each is filed under the name of what it shows (Brain, Skull, Liver...)."""
    topic = topic.strip()[:80]
    if not topic:
        raise HTTPException(400, "Say what the picture shows first, for example: Brain, or Skull lateral view.")
    library.DIR.mkdir(parents=True, exist_ok=True)
    n = 0
    for f in files[:30]:
        raw = await f.read()
        ext = Path(f.filename or "").suffix.lower()
        if ext not in (".jpg", ".jpeg", ".png", ".webp") or not raw or len(raw) > 15_000_000:
            continue
        name = f"up-{uuid.uuid4().hex[:10]}{ext}"
        (library.DIR / name).write_bytes(raw)
        library.store.x("INSERT INTO images(kind,subject,section,topic,title,caption,licence,author,source_url,file,status,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                        ("photo", subject.strip()[:60], "", topic, topic, description.strip()[:400], "Added by faculty", "", "upload:" + name, name, "approved", time.time()))
        n += 1
    if not n:
        raise HTTPException(400, "No usable pictures. Use JPG, PNG or WebP files under 15 MB.")
    return {"added": n, "topic": topic}


@app.delete("/api/admin/library/uploads/{image_id}")
def library_upload_delete(image_id: int):
    rows = library.store.q("SELECT file FROM images WHERE id=? AND source_url LIKE 'upload:%'", (image_id,))
    if not rows:
        raise HTTPException(404, "Not found.")
    try:
        (library.DIR / rows[0]["file"]).unlink(missing_ok=True)
    except OSError:
        pass
    library.store.x("DELETE FROM images WHERE id=?", (image_id,))
    return {"ok": True}


class ReviewIn(BaseModel):
    status: str
    note: str = ""


@app.post("/api/library/{image_id}")
async def library_review(image_id: int, body: ReviewIn):
    if body.status not in ("unreviewed", "approved", "rejected"):
        raise HTTPException(400)
    library.review(image_id, body.status, body.note)
    return {"ok": True}


@app.get("/api/mnemonics")
async def mnemonics_list(subject: str = "", q: str = ""):
    """Published mnemonics, subject by subject."""
    return {"subjects": mnemonics.subjects(), "items": mnemonics.listing(subject, q)}


@app.get("/api/admin/mnemonics")
async def admin_mnemonics(subject: str = "", status: str = ""):
    rows = mnemonics.listing(subject, "", published_only=False)
    return {"subjects": mnemonics.subjects(False), "items": [r for r in rows if not status or r["status"] == status]}


class MnemonicIn(BaseModel):
    subject: str = ""
    topic: str = ""
    title: str = ""
    phrase: str = ""
    items: list[list[str]] = []
    note: str = ""
    status: str = "draft"
    reviewer: str = ""


@app.post("/api/admin/mnemonics")
async def admin_mnemonic_add(body: MnemonicIn):
    try:
        return mnemonics.save(body.model_dump(), 0, body.reviewer)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/admin/mnemonics/{mid}")
async def admin_mnemonic_edit(mid: int, body: MnemonicIn):
    try:
        return mnemonics.save(body.model_dump(), mid, body.reviewer)
    except KeyError:
        raise HTTPException(404)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/admin/mnemonics/{mid}")
async def admin_mnemonic_delete(mid: int):
    mnemonics.remove(mid)
    return {"ok": True}


class MnemonicGen(BaseModel):
    subject: str
    topic: str
    count: int = 2
    module_id: int = 0


@app.post("/api/admin/mnemonics/generate")
async def admin_mnemonic_generate(body: MnemonicGen):
    """Builds mnemonics from the topic's own text. Each is checked by the program; the results are drafts for a person to review."""
    try:
        return await mnemonics.generate(body.subject, body.topic, max(1, min(body.count, 4)), body.module_id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))


@app.get("/api/formulas")
async def formulas_list(subject: str = "", q: str = ""):
    return formulas.listing(subject, q)


@app.get("/api/lookup")
async def lookup(q: str, course: str = ""):
    """Instant, model-free material for a question: a validated topic first, then a formula, and matching library images.
    Every real search is logged so the admin can see what students ask for that has no validated content yet."""
    topic = await validated.find(q)
    if not mind._SMALLTALK.match(q) and not mind._SMALLTALK_HI.match(q):
        validated.log_search(q, topic["id"] if topic else 0)
    return {"topic": topic, "module": None if topic else studio.find(q, course), "formula": formulas.find(q), "images": library.find(q, 6)}


# ------------------------------------------------------------------ validated topics (students)
@app.get("/api/topics")
async def topics(subject: str = ""):
    return validated.list_topics("approved", subject)


@app.get("/api/topics/{topic_id}")
async def topic(topic_id: int):
    t = validated.view(topic_id)
    if not t:
        raise HTTPException(404, "That topic is not available.")
    return t


# ------------------------------------------------------------------ admin portal
@app.get("/admin")
async def admin_page():
    return FileResponse(WEB / "studio.html", headers={"Cache-Control": "no-store"})


@app.get("/admin/classic")
async def admin_classic():
    return FileResponse(WEB / "admin.html", headers={"Cache-Control": "no-store"})


# ---- Content Studio: upload -> process -> map -> review -> publish -> train
@app.get("/api/admin/map")
async def studio_map(course: str = "mbbs"):
    return studio.course_map(course)


class NewSub(BaseModel):
    subject: str
    topic: str
    name: str


@app.get("/api/admin/studio")
async def studio_overview():
    return studio.overview()


@app.post("/api/admin/studio/upload")
async def studio_upload(files: list[UploadFile] = File(...), subject: str = Form(""), topic: str = Form(""), course: str = Form("mbbs")):
    out = []
    for file in files[:40]:
        raw = await file.read()
        name = file.filename or "file"
        try:
            if len(raw) > 200 * 1024 * 1024:
                raise ValueError("larger than 200 MB")
            if name.lower().rsplit(".", 1)[-1] in ("png", "jpg", "jpeg", "webp", "gif", "svg", "mp4", "webm", "mov", "m4v"):
                # a picture or clip: kept as a draft module of its own under the chosen topic, ready to annotate
                if not (subject and topic):
                    raise ValueError("choose the subject and topic for pictures and videos")
                m = modules.save_media(name, raw)
                sub = modules.create(subject, topic, name.rsplit(".", 1)[0][:80], course)
                modules.save(sub["id"], blocks=[{"kind": m["kind"], "file": m["file"], "caption": "", "credit": ""}])
                out.append({"name": name, "kind": m["kind"]})
                continue
            text = senses.read_text(name, raw)
            if len(text) < 200:
                raise ValueError("too little readable text")
        except ValueError as e:
            out.append({"name": name, "error": str(e)})
            continue
        asyncio.create_task(studio.ingest(name, text, subject, topic, course))
        out.append({"name": name, "characters": len(text)})
    return out


class IdsIn(BaseModel):
    ids: list[int]
    status: str = "published"
    reviewer: str = ""


@app.post("/api/admin/studio/publish")
async def studio_publish(body: IdsIn):
    if body.status == "published" and not body.reviewer.strip():
        raise HTTPException(400, "Enter the reviewer's name: publishing records who verified it.")
    for i in body.ids:
        modules.save(i, status="published" if body.status == "published" else "draft", reviewer=body.reviewer)
    return studio.overview()


class MoveIn(BaseModel):
    subject: str
    topic: str


@app.post("/api/admin/studio/{sub_id}/move")
async def studio_move(sub_id: int, body: MoveIn):
    studio.move(sub_id, body.subject, body.topic)
    return {"ok": True}


@app.post("/api/admin/studio/train")
async def studio_train():
    with mind.attention():
        return await studio.train()


@app.post("/api/admin/materials")
async def admin_upload(files: list[UploadFile] = File(...), subject: str = Form(""), by: str = Form(""), topic: str = Form("")):
    """Accepts several files at once. Each becomes a job in the processing queue."""
    out = []
    for file in files[:40]:
        raw = await file.read()
        name = file.filename or "material.txt"
        try:
            if len(raw) > MAX_FILE:
                raise ValueError("larger than 40 MB")
            text = senses.read_text(name, raw)
            if len(text) < 200:
                raise ValueError("too little readable text")
        except ValueError as e:
            out.append({"name": name, "error": str(e)})
            continue
        mid = validated.add_material(name, text, subject, by)
        validated.jobs[mid] = {"id": mid, "name": name, "stage": "Waiting in the queue", "done": 0, "total": 0, "topics": 0, "skipped": 0, "finished": False, "error": ""}
        asyncio.create_task(validated.process(mid, topic))      # filed under the chosen syllabus topic
        out.append({"name": name, "id": mid, "characters": len(text)})
    return out


@app.get("/api/admin/jobs")
async def admin_jobs():
    return list(validated.jobs.values())[-40:]


@app.post("/api/admin/train")
async def admin_train():
    with mind.attention():
        return await validated.train()


@app.get("/api/admin/training")
async def admin_training():
    return validated.training_status()


@app.get("/api/admin/jobs/{material_id}")
async def admin_job(material_id: int):
    return validated.jobs.get(material_id) or {"finished": True, "stage": "No job running", "done": 0, "total": 0, "topics": 0}


@app.get("/api/admin/overview")
async def admin_overview():
    return validated.overview()


@app.get("/api/admin/topics")
async def admin_topics(status: str = "in_review"):
    return validated.list_topics(status)


@app.get("/api/admin/topics/{topic_id}")
async def admin_topic(topic_id: int):
    t = validated.get_topic(topic_id)
    if not t:
        raise HTTPException(404)
    return t


class TopicIn(BaseModel):
    title: str
    subject: str = ""
    content: dict
    images: list[int] = []
    chapter: str | None = None
    mcqs: list[int] | None = None


@app.put("/api/admin/topics/{topic_id}")
async def admin_save(topic_id: int, body: TopicIn):
    validated.save_topic(topic_id, body.title, body.subject, body.content, body.images, body.chapter, body.mcqs)
    return validated.get_topic(topic_id)


@app.post("/api/admin/topics/{topic_id}/relink")
async def admin_relink(topic_id: int):
    """Find the real exam questions for this topic again, e.g. after its title was edited."""
    t = validated.get_topic(topic_id)
    if not t:
        raise HTTPException(404)
    validated.store.x("UPDATE topics SET mcqs=? WHERE id=?", (json.dumps(validated.link_mcqs(t["title"])), topic_id))
    return validated.get_topic(topic_id)


class DecisionIn(BaseModel):
    action: str
    reviewer: str = ""


@app.post("/api/admin/topics/{topic_id}/decision")
async def admin_decide(topic_id: int, body: DecisionIn):
    if body.action == "approve":
        if not body.reviewer.strip():
            raise HTTPException(400, "Enter the reviewer's name before approving.")
        await validated.approve(topic_id, body.reviewer)
    elif body.action == "reject":
        validated.reject(topic_id, body.reviewer)
    else:
        raise HTTPException(400)
    return {"ok": True}


@app.get("/api/syllabus")
async def syllabus_tree(course: str = "mbbs"):
    return syllabus.tree(course)


@app.get("/api/courses")
async def course_list():
    return syllabus.courses()


# ---- the admin builds the structure: courses, years, subjects, topics
class CourseIn(BaseModel):
    name: str
    level1: str = "Year"
    blurb: str = ""


class CourseEdit(BaseModel):
    name: str | None = None
    level1: str | None = None
    blurb: str | None = None


class NodeIn(BaseModel):
    course: str
    kind: str
    parent: int = 0
    name: str
    sub: str = ""


class NodeEdit(BaseModel):
    name: str
    sub: str | None = None


def _structure(fn, *a):
    try:
        return fn(*a)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/admin/courses")
async def admin_course_add(body: CourseIn):
    return {"slug": _structure(syllabus.add_course, body.name, body.level1, body.blurb)}


@app.put("/api/admin/courses/{slug}")
async def admin_course_edit(slug: str, body: CourseEdit):
    syllabus.edit_course(slug, body.name, body.level1, body.blurb)
    return {"ok": True}


@app.delete("/api/admin/courses/{slug}")
async def admin_course_delete(slug: str):
    _structure(syllabus.delete_course, slug)
    return {"ok": True}


@app.post("/api/admin/nodes")
async def admin_node_add(body: NodeIn):
    return {"id": _structure(syllabus.add_node, body.course, body.kind, body.parent, body.name, body.sub)}


@app.put("/api/admin/nodes/{nid}")
async def admin_node_edit(nid: int, body: NodeEdit):
    _structure(syllabus.rename_node, nid, body.name, body.sub)
    return {"ok": True}


@app.delete("/api/admin/nodes/{nid}")
async def admin_node_delete(nid: int):
    _structure(syllabus.delete_node, nid)
    return {"ok": True}


# ---- study modules: subtopics and their content blocks
@app.get("/api/modules")
async def module_list(subject: str = "", topic: str = "", course: str = ""):
    return modules.listing(subject, topic, published_only=True, course=course)


@app.get("/api/modules/{sub_id}")
async def module_get(sub_id: int, preview: bool = False):
    m = modules.get(sub_id, published_only=not preview)
    if not m:
        raise HTTPException(404, "That module is not published.")
    return m


@app.get("/admin/content")
async def content_page():
    return FileResponse(WEB / "content.html")


@app.get("/api/admin/modules")
async def admin_modules(subject: str = "", topic: str = "", course: str = ""):
    return modules.listing(subject, topic, published_only=False, course=course)


@app.get("/api/admin/modules/{sub_id}")
async def admin_module(sub_id: int):
    m = modules.get(sub_id)
    if not m:
        raise HTTPException(404)
    return m


class SubIn(BaseModel):
    subject: str
    topic: str
    name: str
    course: str = "mbbs"


@app.post("/api/admin/modules")
async def admin_module_create(body: SubIn):
    if not body.name.strip():
        raise HTTPException(400, "Give the subtopic a name.")
    return modules.create(body.subject, body.topic, body.name, body.course)


class SubSave(BaseModel):
    name: str | None = None
    status: str | None = None
    pos: int | None = None
    blocks: list[dict] | None = None
    sources: list | None = None
    reviewer: str | None = None


@app.put("/api/admin/modules/{sub_id}")
async def admin_module_save(sub_id: int, body: SubSave):
    if body.status == "published" and not (body.reviewer or "").strip():
        raise HTTPException(400, "Enter the reviewer's name: publishing records who verified it.")
    m = modules.save(sub_id, body.name, body.status, body.pos, body.blocks, body.sources, body.reviewer)
    if not m:
        raise HTTPException(404)
    return m


@app.delete("/api/admin/modules/{sub_id}")
async def admin_module_delete(sub_id: int):
    modules.remove(sub_id)
    return {"ok": True}


@app.post("/api/admin/modules/{sub_id}/autodraft")
async def admin_autodraft(sub_id: int):
    """Starts a first draft from open-licensed sources. The editor watches the job list and reloads when it is ready."""
    if not modules.get(sub_id):
        raise HTTPException(404)
    asyncio.create_task(webdraft.draft(sub_id))
    return {"job": f"draft-{sub_id}"}


@app.get("/api/admin/commons")
async def admin_commons(q: str):
    try:
        return await webdraft.commons_search(q)
    except Exception as e:
        raise HTTPException(502, f"Wikimedia Commons could not be reached ({e.__class__.__name__}).")


class TitleIn(BaseModel):
    title: str


@app.post("/api/admin/commons/import")
async def admin_commons_import(body: TitleIn):
    try:
        return await webdraft.commons_import(body.title)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception as e:
        raise HTTPException(502, f"Wikimedia Commons could not be reached ({e.__class__.__name__}).")


class LabelsIn(BaseModel):
    caption: str = ""
    context: str = ""


@app.post("/api/admin/labels")
async def admin_labels(body: LabelsIn):
    return await webdraft.labels(body.caption, body.context)


# ---- source memory (per subject), pictures, diagrams, questions
@app.get("/api/admin/sources")
async def admin_sources(subject: str = "", course: str = ""):
    return {"sources": srcmem.listing(course, subject), "counts": srcmem.counts()}


@app.get("/api/admin/memory")
async def admin_memory(course: str = "mbbs"):
    rows = srcmem.listing(course)
    st = {k: sum(1 for r in rows if r["state"] == k) for k in ("unmapped", "mapped", "verified", "trained")}
    return {"sources": rows, "summary": {"total": len(rows), "passages": sum(r["chunks"] for r in rows), "pictures": sum(1 for r in rows if r["kind"] == "image"), **st}}


@app.post("/api/admin/memory")
async def admin_memory_add(files: list[UploadFile] = File(...), course: str = Form("mbbs"), subject: str = Form(""), topic: str = Form("")):
    """Upload sources. Leave subject empty to have each file mapped automatically; pictures are mapped from their name."""
    out = []
    for f in files[:60]:
        raw, name = await f.read(), f.filename or "file"
        ext = name.lower().rsplit(".", 1)[-1]
        try:
            if len(raw) > 200 * 1024 * 1024:
                raise ValueError("larger than 200 MB")
            if ext in ("png", "jpg", "jpeg", "webp", "gif", "svg"):
                await srcmem.add_picture(course, subject, topic, name, raw)
            elif ext in ("mp4", "webm", "mov", "m4v"):
                raise ValueError("videos are added inside a module")
            else:
                asyncio.create_task(srcmem.add(course, subject, topic, name, raw))
        except ValueError as e:
            out.append({"name": name, "error": str(e)})
            continue
        out.append({"name": name})
    return out


class MemEdit(BaseModel):
    subject: str | None = None
    topic: str | None = None
    caption: str | None = None
    annotations: list[dict] | None = None


@app.put("/api/admin/memory/{source_id}")
async def admin_memory_edit(source_id: int, body: MemEdit):
    try:
        return srcmem.update(source_id, body.subject, body.topic, body.caption, body.annotations)
    except ValueError as e:
        raise HTTPException(404, str(e))


class VerifyIn(BaseModel):
    ids: list[int]
    verified: bool = True


@app.post("/api/admin/memory/verify")
async def admin_memory_verify(body: VerifyIn):
    try:
        return {"changed": srcmem.verify(body.ids, body.verified)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/admin/memory/train")
async def admin_memory_train():
    with mind.attention():
        return await srcmem.train()


@app.get("/api/admin/training/review")
async def admin_training_review():
    return {**srcmem.review(), "recall": learning.status(), "drawings": vizcache.stats()}


@app.get("/api/admin/assets")
async def admin_assets(course: str = ""):
    """Everything an admin has added, by kind: pictures, videos, text and picture annotations, with where each one is used."""
    imgs, vids, txts, anns = [], [], [], []
    mods = {m["id"]: m for m in modules.listing(published_only=False, course=course)}
    for r in store.q("SELECT subtopic_id, kind, data FROM blocks ORDER BY subtopic_id, pos"):
        m = mods.get(r["subtopic_id"])
        if not m:
            continue
        d = json.loads(r["data"] or "{}")
        where = f"{m['subject']} › {m['topic']} › {m['name']}"
        if r["kind"] == "image" and d.get("file"):
            n = len(d.get("annotations") or [])
            imgs.append({"origin": "module", "file": d["file"], "caption": d.get("caption", ""), "labels": n, "where": where, "sub_id": m["id"], "status": m["status"]})
            if n:
                anns.append({"file": d["file"], "caption": d.get("caption", ""), "where": where, "sub_id": m["id"], "annotations": d["annotations"]})
        elif r["kind"] == "video" and d.get("file"):
            vids.append({"file": d["file"], "caption": d.get("caption", ""), "where": where, "sub_id": m["id"], "status": m["status"]})
        elif r["kind"] == "text":
            body = d.get("body", "")
            if body:
                txts.append({"origin": "module", "title": d.get("title") or m["name"], "chars": len(body), "preview": body[:200], "where": where, "sub_id": m["id"], "status": m["status"]})
    for r in srcmem.listing(course):
        where = " › ".join(x for x in (r["subject"], r["topic"]) if x) or "not mapped yet"
        if r["kind"] == "image":
            imgs.append({"origin": "memory", "file": r["file"], "caption": r.get("caption") or r["name"], "labels": len(r["annotations"]), "where": where, "source_id": r["id"], "status": r["state"]})
            if r["annotations"]:
                anns.append({"file": r["file"], "caption": r.get("caption") or r["name"], "where": where, "source_id": r["id"], "annotations": r["annotations"]})
        else:
            txts.append({"origin": "memory", "title": r["name"], "chars": r.get("chars", 0), "preview": "", "where": where, "source_id": r["id"], "status": r["state"]})
    return {"images": imgs, "videos": vids, "texts": txts, "annotations": anns}


@app.get("/api/admin/memory/export")
async def admin_memory_export(bank: int = 0):
    import itertools
    return StreamingResponse(itertools.chain(srcmem.export_lines(), srcmem.bank_lines(min(bank, 20000)) if bank else ()), media_type="application/x-ndjson", headers={"Content-Disposition": 'attachment; filename="training-data.jsonl"'})


@app.delete("/api/admin/sources/{source_id}")
async def admin_sources_delete(source_id: int):
    srcmem.remove(source_id)
    return {"ok": True}


@app.get("/api/admin/sources/search")
async def admin_sources_search(subject: str, q: str):
    return await srcmem.search(subject, q, 6)


@app.get("/api/admin/pictures")
async def admin_pictures(q: str, subject: str = ""):
    return {"mine": srcmem.pictures(subject, q), "library": webdraft.library_pictures(q)}


class PicIn(BaseModel):
    id: int


@app.post("/api/admin/pictures/import")
async def admin_pictures_import(body: PicIn):
    try:
        return webdraft.import_library_picture(body.id)
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e))


class DiagramIn(BaseModel):
    kind: str = "flow"
    subject: str
    name: str
    topic: str = ""
    context: str = ""


class VizIn(BaseModel):
    kind: str = "mind"
    topic: str
    context: str = ""
    course: str = ""
    module_id: int = 0


async def _verified_context(topic: str, course: str) -> tuple[str, str]:
    """What the tutor may draw from when the student has nothing open: only verified material."""
    def about(text: str) -> bool:                       # most of the topic's key words must really be in the material
        keys = [w for w in bank.tokens(topic) if len(w) > 3]
        low = text.lower()
        return not keys or sum(1 for w in keys if w in low) / len(keys) >= 0.6

    vt = await mind._validated_card(topic)
    if vt and about(vt):
        return vt, "validated"
    hit = studio.find(topic, course)
    if hit:
        m = modules.get(hit["id"], published_only=True)
        if m and m.get("reviewed_by"):
            return "\n".join(f"{b['title']}: {b['body']}" for b in m["blocks"] if b["kind"] == "text"), "module"
    try:                   # then the verified books: the passages that best match, when they really are about this topic
        hits = [h for h in await kb.retrieve(topic, None, verified_only=True) if not h.get("img")][:5]
    except Exception:
        hits = []
    text = "\n\n".join(f"[{h['doc']}, {h['loc']}] {h['text'][:900]}" for h in hits)
    if hits and about(text):
        return text, "sources"
    return "", ""          # exam questions are not teaching material: nothing verified means nothing is drawn


NOT_VERIFIED_LINE = "This is not in the verified material yet. It has been sent to the faculty."


def _stated(line: str, ctx: str, topic: str, basis: str) -> bool:
    """For a board, drawing or essay written from book passages: may this line be shown? A heading always; any other line only if every
    number and long technical word in it is in those passages. The model is told to use only the passages; this is the check that it did."""
    if basis != "sources":
        return True
    plain = re.sub(r"[*_`#>]+", "", line).strip(" -•\t")
    return len(plain) < 4 or line.lstrip().startswith("#") or kb._grounded(plain, ctx, topic)


class _Sheet:
    """Passes on the lines of a board, drawing or essay that the verified material supports.
    A line that fails takes its sub-points with it (a sub-point under the wrong parent would say something false),
    and a heading is only sent once a line under it has passed, so no empty headings are left behind."""

    def __init__(self, ctx: str, topic: str, basis: str):
        self.ctx, self.topic, self.on = ctx, topic, basis in ("sources", "validated", "module") and len(ctx) > 150
        self.heads: list[str] = []
        self.cut = -1                                   # indent of the last dropped line; deeper lines after it are dropped too
        self.dropped = 0

    def note(self) -> str:
        return (f"> Shown: only what the verified material states. {self.dropped} line{'s' if self.dropped != 1 else ''} the AI added beyond it "
                f"{'were' if self.dropped != 1 else 'was'} removed, so parts of this may be brief.") if self.dropped else ""

    def feed(self, line: str) -> list[str]:
        if not self.on:
            return [line]
        if line.lstrip().startswith("#"):
            level = len(line.lstrip()) - len(line.lstrip().lstrip("#"))
            self.heads = [h for h in self.heads if (len(h.lstrip()) - len(h.lstrip().lstrip("#"))) < level] + [line]
            self.cut = -1
            return []
        indent = len(line) - len(line.lstrip(" "))
        if self.cut >= 0 and indent > self.cut:
            self.dropped += 1
            return []
        if not _stated(line, self.ctx, self.topic, "sources"):
            self.cut = indent
            self.dropped += 1
            return []
        self.cut = -1
        out, self.heads = self.heads + [line], []
        return out


def _ai_fallback() -> bool:
    """The admin's choice (Tuning): when verified material does not cover a request, may the model answer from general knowledge with a warning?"""
    return bool(CFG.get("ai_fallback", True))


def _declined(topic: str) -> list[str]:
    kb.log_gap(topic)
    return [json.dumps({"type": "start", "basis": "unverified", "caution": ""}) + "\n", json.dumps({"type": "line", "text": NOT_VERIFIED_LINE}) + "\n", json.dumps({"type": "done"}) + "\n"]


class BoardIn(BaseModel):
    topic: str
    context: str = ""
    course: str = ""
    module_id: int = 0


def _board_visual(topic: str, course: str, module_id: int, library_ok: bool = True) -> dict | None:
    """The picture the tutor draws on: the open module's labelled picture, else a reviewed module's, else a library image."""
    m = None
    if module_id:
        m = modules.get(module_id)
    else:
        hit = studio.find(topic, course)
        if hit:
            cand = modules.get(hit["id"], published_only=True)
            m = cand if cand and cand.get("reviewed_by") else None
    if m:
        imgs = [b for b in m["blocks"] if b["kind"] == "image"]
        imgs.sort(key=lambda b: -len(b.get("annotations") or []))
        if imgs:
            b = imgs[0]
            return {"url": "/media/" + b["file"], "caption": b.get("caption") or m["name"], "pins": b.get("annotations") or []}
    lib = library.find(topic, 1) if library_ok else None
    if lib and library.score(topic, lib[0]) >= 1:
        return {"url": "/library/" + lib[0]["file"], "caption": lib[0]["caption"] or lib[0]["topic"], "pins": []}
    return None


class ChatIn(BaseModel):
    owner: str
    messages: list[dict] = []
    project_id: str | None = None
    title: str = ""


class ChatPatch(BaseModel):
    owner: str
    title: str | None = None
    project_id: str | None = None


class ProjectIn(BaseModel):
    owner: str
    name: str
    notes: str = ""


def _chat_guard(fn, *a, **k):
    try:
        return fn(*a, **k)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except PermissionError as e:
        raise HTTPException(403, str(e))


@app.get("/api/chats")
def chats_list(owner: str, q: str = "", project: str | None = None):
    return {"chats": _chat_guard(chats.listing, owner, q, project), "projects": _chat_guard(chats.projects, owner)}


@app.put("/api/chats/{chat_id}")
def chats_save(chat_id: str, body: ChatIn):
    return _chat_guard(chats.save, body.owner, chat_id, body.messages, body.project_id, body.title)


@app.get("/api/chats/{chat_id}")
def chats_get(chat_id: str, owner: str):
    c = _chat_guard(chats.get, owner, chat_id)
    if not c:
        raise HTTPException(404)
    return c


@app.patch("/api/chats/{chat_id}")
def chats_patch(chat_id: str, body: ChatPatch):
    return {"ok": _chat_guard(chats.patch, body.owner, chat_id, body.title, body.project_id)}


@app.delete("/api/chats/{chat_id}")
def chats_delete(chat_id: str, owner: str):
    _chat_guard(chats.remove, owner, chat_id)
    return {"ok": True}


@app.post("/api/projects")
def projects_add(body: ProjectIn):
    return _chat_guard(chats.add_project, body.owner, body.name, body.notes)


@app.put("/api/projects/{pid}")
def projects_edit(pid: str, body: ProjectIn):
    _chat_guard(chats.edit_project, body.owner, pid, body.name, body.notes)
    return {"ok": True}


@app.delete("/api/projects/{pid}")
def projects_delete(pid: str, owner: str):
    _chat_guard(chats.remove_project, owner, pid)
    return {"ok": True}


@app.post("/api/image/analyze")
async def image_analyze(file: UploadFile = File(None), library: str = Form(""), hint: str = Form("")):
    """Reads a teaching picture: type, organ, structures, purpose and measured properties."""
    if library:
        path = (MEMORY / "library" / Path(library).name)
        if not path.is_file():
            raise HTTPException(404, "Picture not found.")
        data, name = path.read_bytes(), path.name
    elif file is not None:
        data, name = await file.read(), file.filename or "picture"
        if len(data) > 25_000_000:
            raise HTTPException(413, "That picture is larger than 25 MB.")
    else:
        raise HTTPException(400, "Choose a picture.")
    with mind.attention():
        return await imaging.analyze(data, name, hint)


class TestIn(BaseModel):
    owner: str
    kind: str
    subjects: list[str] = []
    topic: str = ""
    count: int = 0
    minutes: int = 0
    marking: str = "neet"
    mode: str = "exam"


class SubmitIn(BaseModel):
    owner: str
    answers: dict = {}
    seconds: int = 0


def _tguard(fn, *a):
    try:
        return fn(*a)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:
        raise HTTPException(403, str(e))


@app.get("/api/tests/meta")
def tests_meta():
    return {"kinds": tst.KINDS, "subjects": tst.bank_subjects()}


@app.post("/api/tests")
def tests_build(body: TestIn):
    return _tguard(tst.build, body.owner, body.kind, body.subjects, body.topic, body.count, body.minutes, body.marking, body.mode)


@app.get("/api/tests")
def tests_history(owner: str):
    return _tguard(tst.history, owner)


@app.get("/api/tests/{tid}")
def tests_get(tid: str, owner: str):
    return _tguard(tst.public, tid, owner)


@app.get("/api/tests/{tid}/result")
def tests_result(tid: str, owner: str):
    r = _tguard(tst.result, tid, owner)
    if not r:
        raise HTTPException(404, "Not submitted yet.")
    return r


@app.get("/api/tests/{tid}/check")
def tests_check(tid: str, owner: str, qid: int, pick: str):
    return _tguard(tst.check, tid, owner, qid, pick)


@app.post("/api/tests/{tid}/submit")
def tests_submit(tid: str, body: SubmitIn):
    return _tguard(tst.submit, tid, body.owner, body.answers, body.seconds)


class DiagramEdit(BaseModel):
    title: str = ""
    system: str = ""
    keywords: list[str] = []
    parts: list[dict] = []


@app.get("/api/admin/diagrams")
def admin_diagrams():
    return {"systems": diagram_lib.SYSTEMS, "diagrams": diagram_lib.full()}


@app.put("/api/admin/diagrams/{diagram_id}")
def admin_diagram_edit(diagram_id: str, body: DiagramEdit):
    try:
        return diagram_lib.save_edit(diagram_id, body.title, body.system, body.keywords, body.parts)
    except LookupError as e:
        raise HTTPException(404, str(e))


@app.post("/api/admin/diagrams/upload")
async def admin_diagram_upload(file: UploadFile = File(...)):
    try:
        raw = json.loads((await file.read()).decode("utf-8"))
        return diagram_lib.import_json(raw)
    except (ValueError, UnicodeDecodeError) as e:
        raise HTTPException(400, str(e))


@app.get("/api/diagrams/match")
def diagrams_match(topic: str = ""):
    d = diagram_lib.match(topic)
    return {"match": bool(d), "title": d["title"] if d else "", "parts": [{"name": p["name"], "note": p.get("note", "")} for p in d["parts"]] if d else []}


@app.get("/api/diagrams")
def diagrams_list():
    return diagram_lib.listing()


@app.get("/api/viz/jobs")
def viz_jobs():
    return {"jobs": vizcache.running(), **vizcache.stats()}


@app.post("/api/board")
async def board(body: BoardIn):
    """Explains on the board: the picture appears and its parts are drawn on one by one while the answer sheet is written line by line."""
    async def gen():
        ctx, basis = body.context.strip(), "screen"
        if len(ctx) < 150:
            ctx, basis = await _verified_context(body.topic, body.course)
        if not ctx:
            if not _ai_fallback():
                for line in _declined(body.topic):
                    yield line
                return
            basis = "ai"                               # nothing verified exists: draw from standard textbook knowledge, and say so
        await medboard.refresh()
        yield json.dumps({"type": "start", "basis": basis, "caution": medboard.caution() if basis == "ai" else ""}) + "\n"
        vis = _board_visual(body.topic, body.course, body.module_id, library_ok=False)      # only a faculty-labelled module picture; no drawings, no stock photos
        if vis:
            yield json.dumps({"type": "visual", **vis}) + "\n"
        try:
            with mind.attention():
                sheet = _Sheet(ctx, body.topic, basis)
                async for line in diagrams.stream_sheet(body.topic, ctx, [p["label"] for p in (vis or {}).get("pins", [])][:10]):
                    for ok in sheet.feed(line):
                        yield json.dumps({"type": "line", "text": ok}) + "\n"
                if sheet.note():
                    yield json.dumps({"type": "line", "text": sheet.note()}) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"

    async def with_pictures():
        ups = library.find_uploads(body.topic)              # looked up live, so a picture uploaded a minute ago appears at once, even on a saved board
        yield (json.dumps({"type": "images", "items": [{"url": "/library/" + u["file"], "topic": u["topic"], "caption": u["caption"] or ""} for u in ups]}) + "\n").encode()
        async for chunk in vizcache.serve("board", body.topic, body.course, body.module_id, gen):
            yield chunk

    return StreamingResponse(with_pictures(), media_type="application/x-ndjson")


class ExplainIn(BaseModel):
    topic: str
    board: str = ""
    marked: list[str] = []
    question: str = ""


@app.post("/api/board/explain")
async def board_explain(body: ExplainIn):
    """The student marked part of the board and/or asked a question: the teacher writes the explanation on the board, line by line."""
    async def gen():
        try:
            with mind.attention():
                async for line in diagrams.stream_explain(body.topic, body.board, body.marked, body.question):
                    yield json.dumps({"type": "line", "text": line}) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson")


class McqBoardIn(BaseModel):
    text: str = ""
    question_id: int = 0
    exam: str = "neetpg"


@app.post("/api/board/mcq")
async def board_mcq(body: McqBoardIn):
    """An MCQ explained on the board: the answer key is used when the bank has one; otherwise the medical model answers, with a caution."""
    if body.question_id:
        rows = store.q("SELECT * FROM questions WHERE id=? AND kind='mcq'", (body.question_id,))
        if not rows:
            raise HTTPException(404, "That question is no longer in the bank.")
        q = exam.row(rows[0])
    else:
        q = exam.parse_mcq(body.text)
        if not q:
            raise HTTPException(400, "I could not find a question with options (A, B, C, D) in that text.")

    async def gen():
        try:
            with mind.attention():
                async for ev in medboard.mcq(q, body.exam):
                    yield json.dumps(ev) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"

    return StreamingResponse(gen(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})


class EssayBoardIn(BaseModel):
    question: str
    style: str = "long10"
    exam: str = "neetpg"
    course: str = ""


@app.post("/api/board/essay")
async def board_essay(body: EssayBoardIn):
    """A model answer written on the board in the chosen style and exam. Saved, so the next student gets it instantly."""
    topic, style, ex = body.question.strip()[:300], body.style if body.style in medboard.STYLE else "long10", medboard.exam_key(body.exam)
    if len(topic) < 4:
        raise HTTPException(400, "Type the essay question or the topic first.")

    async def gen():
        ctx, basis = await _verified_context(topic, body.course)
        if len(ctx) <= 150 and not _ai_fallback():
            for line in _declined(topic):
                yield line
            return
        try:
            with mind.attention():
                sheet = _Sheet(ctx, topic, basis)
                async for ev in medboard.essay(topic, style, ex, ctx):
                    if ev.get("type") == "start" and basis == "sources" and len(ctx) > 150:
                        ev = {**ev, "basis": "sources"}
                    if ev.get("type") == "done" and sheet.note():
                        yield json.dumps({"type": "line", "text": sheet.note()}) + "\n"
                    if ev.get("type") != "line":
                        yield json.dumps(ev) + "\n"
                        continue
                    for ok in sheet.feed(ev.get("text", "")):
                        yield json.dumps({"type": "line", "text": ok}) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"

    async def with_pictures():
        ups = library.find_uploads(topic)
        yield (json.dumps({"type": "images", "items": [{"url": "/library/" + u["file"], "topic": u["topic"], "caption": u["caption"] or ""} for u in ups]}) + "\n").encode()
        async for chunk in vizcache.serve(f"essay-{style}-{ex}", topic, body.course, 0, gen):
            yield chunk

    return StreamingResponse(with_pictures(), media_type="application/x-ndjson")


class SimilarIn(BaseModel):
    about: str
    exam: str = "neetpg"
    n: int = 3


@app.post("/api/board/similar")
async def board_similar(body: SimilarIn):
    if not _ai_fallback():                                 # no model-written questions: real ones from the bank on the same idea, with their keys
        qs = []
        for r in bank.search(body.about, max(1, min(body.n, 8)) * 4, need_explanation=True):
            if len(r["options"]) == 4 and r["answer"]:
                qs.append({"stem": r["stem"], "options": [o[1] for o in r["options"]], "answer": r["answer"].strip().upper()[:1], "why": (r.get("explanation") or "")[:400], "explain": []})
            if len(qs) >= max(1, min(body.n, 8)):
                break
        if not qs:
            raise HTTPException(404, "The question bank has no similar questions for this.")
        return {"questions": qs, "caution": "", "basis": "bank"}
    try:
        with mind.attention():
            qs = await medboard.similar(body.about, body.exam, body.n)
    except llm.LLMError as e:
        raise HTTPException(502, str(e))
    if not qs:
        raise HTTPException(502, "The tutor could not make practice questions just now. Try again.")
    return {"questions": qs, "caution": medboard.caution()}


class NodeExplainIn(BaseModel):
    topic: str = ""
    node: str
    path: list[str] = []
    exam: str = "mbbs"


@app.post("/api/node/explain")
async def node_explain(body: NodeExplainIn):
    """A short card for one box of a mind map or flowchart."""
    from . import nodes
    try:
        text = await nodes.explain(body.topic, body.node, body.path, body.exam)
    except Exception:
        raise HTTPException(502, "The tutor could not explain this just now. Try again.")
    if not text:
        raise HTTPException(502, "The tutor could not explain this just now. Try again.")
    return {"text": text}


from .admin_simcases import router as _simcases_router  # Admin: author clinical scenarios
app.include_router(_simcases_router)
from . import adaptive  # the learning engine: what each student knows and what they should do next
app.include_router(adaptive.router)
from . import teach  # the teaching engine: explanations from verified books, personal revision, essay marking
app.include_router(teach.router)
from . import srcmap  # sources by Subject → Topic → Sub-topic, and sources added from a web address
app.include_router(srcmap.router)
from . import mastery  # knowledge-point lessons, quizzes and weighted links, after The Math Academy Way
app.include_router(mastery.router)
from . import imageq  # picture questions from the labelled figures of the verified books
app.include_router(imageq.router)
from . import structure  # the course map (Subject → Topic → Sub-topic) and the cycle from adding a source to students
app.include_router(structure.router)
from . import sysimages  # 2-D diagrams of every body system, from openly licensed sources, into the picture library for review
app.include_router(sysimages.router)
from . import mapq  # mind map, flowchart and table questions built from the verified books
app.include_router(mapq.router)
from . import clincalc  # noqa: E402
app.include_router(clincalc.router)
from . import figlab  # the image analyser: what each figure is and shows, and image questions that ask the student to analyse it
app.include_router(figlab.router)


@app.post("/api/visualize")
async def visualize(body: VizIn):
    """Draws the same information as a mind map, flowchart or table, streaming one line at a time so the student watches it build.
    The finished drawing is saved; the next student who asks for it gets it instantly."""
    if body.kind not in ("mind", "flow", "table"):
        raise HTTPException(400, "Unknown kind.")

    async def gen():
        ctx, basis = body.context.strip(), "screen"
        if len(ctx) < 150:
            ctx, basis = await _verified_context(body.topic, body.course)
        if not ctx:
            if not _ai_fallback():
                for line in _declined(body.topic):
                    yield line
                return
            basis = "ai"
        yield json.dumps({"type": "start", "basis": basis, "caution": medboard.caution() if basis == "ai" else ""}) + "\n"
        try:
            with mind.attention():
                sheet = _Sheet(ctx, body.topic, basis if body.kind != "table" else "")       # a table's rows are not outline lines: left as written
                async for line in diagrams.stream(body.kind, body.topic, ctx):
                    for ok in sheet.feed(line):
                        yield json.dumps({"type": "line", "text": ok}) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "text": str(e)}) + "\n"
        yield json.dumps({"type": "done"}) + "\n"

    return StreamingResponse(vizcache.serve(body.kind, body.topic, body.course, body.module_id, gen), media_type="application/x-ndjson")


@app.post("/api/admin/diagram")
async def admin_diagram(body: DiagramIn):
    try:
        with mind.attention():
            return await diagrams.make(body.kind, body.subject, body.name, body.topic, body.context)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))


@app.get("/api/admin/modules/{sub_id}/questions")
async def admin_module_questions(sub_id: int):
    m = modules.get(sub_id)
    if not m:
        raise HTTPException(404)
    return webdraft.question_blocks(m["name"], 4)


@app.post("/api/admin/media")
async def admin_media(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > 200 * 1024 * 1024:
        raise HTTPException(400, "Larger than 200 MB.")
    try:
        return modules.save_media(file.filename or "file", raw)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---- patient simulator
@app.get("/api/sim/catalog")
async def sim_catalog():
    """Subject > disease, merging faculty cases, generated cases and the built-in list."""
    subs: dict[str, dict[str, dict]] = {}
    gen = sim.cached_diseases()
    norm = lambda s: " ".join(re.findall(r"[a-z0-9]+", s.lower()))
    for g in simcases.catalog():
        for d in g["diseases"]:
            subs.setdefault(g["subject"], {})[norm(d["disease"])] = {"disease": d["disease"], "speciality": (d["cases"][0].get("speciality") if d["cases"] else ""),
                "authored": [{"id": c["id"], "title": c["title"], "verified": c["verified"]} for c in d["cases"]], "generated": norm(d["disease"]) in gen}
    for sub, spec, ds in sim.CATALOG:
        for d in ds:
            subs.setdefault(sub, {}).setdefault(norm(d), {"disease": d, "speciality": spec, "authored": [], "generated": norm(d) in gen})
    order = sim.SUBJECT_ORDER
    names = sorted(subs, key=lambda n: (order.index(n) if n in order else 99, n))
    return {"subjects": [{"subject": n, "diseases": sorted(subs[n].values(), key=lambda x: x["disease"])} for n in names]}


@app.get("/api/sim")
async def sim_get(disease: str = "", case_id: str = "", course: str = "", practice: bool = False):
    disease = disease.strip()[:160]
    case = None
    if case_id:
        case = simcases.get(case_id, published_only=True)
    if not case and disease and not practice:
        found = simcases.find(disease)
        case = found[0] if found else None
    if case:
        case.setdefault("caution", "")
        if not case.get("verified"):
            case["caution"] = sim.CAUTION
        return case
    if not disease:
        raise HTTPException(400, "Choose a disease.")
    try:
        with mind.attention():
            return simcases.deidentify(await sim.generate_case(disease))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))


# ---- clinical cases
@app.get("/api/cases")
async def case_list(speciality: str = ""):
    return {"specialities": cases.SPECIALITIES, "stages": cases.STAGES, "cases": cases.listing("approved", speciality)}


@app.get("/api/cases/{case_id}")
async def case_view(case_id: int):
    c = cases.view(case_id)
    if not c:
        raise HTTPException(404, "That case is not published.")
    return c


@app.get("/api/cases/{case_id}/synthesis")
async def case_synthesis(case_id: int):
    """An at-a-glance summary of a case and more library pictures. The summary is written once by the model from the case alone, then kept."""
    import hashlib
    c = cases.view(case_id)
    if not c:
        raise HTTPException(404, "That case is not published.")
    key = f"v2|casesyn|{case_id}"
    stamp_ = hashlib.sha1(json.dumps(c["content"], sort_keys=True).encode()).hexdigest()[:16]
    row = store.q("SELECT events, stamp FROM viz_cache WHERE key=?", (key,))
    if row and row[0]["stamp"] == stamp_:
        syn = json.loads(row[0]["events"])[0]
    else:
        try:
            with mind.attention():
                syn = await cases.synthesis(c)
        except llm.LLMError as e:
            raise HTTPException(502, str(e))
        store.x("INSERT OR REPLACE INTO viz_cache(key,kind,topic,course,module_id,events,stamp,created,hits,last_used) VALUES(?,?,?,?,?,?,?,?,0,?)",
                (key, "casesyn", c["title"][:160], "", 0, json.dumps([syn]), stamp_, time.time(), time.time()))
    return {"summary": syn, "images": cases.related_images(c)}


@app.post("/api/admin/cases")
async def admin_case_upload(files: list[UploadFile] = File(...), speciality: str = Form(""), by: str = Form("")):
    """Each uploaded file is one case write-up. They join the same processing queue as topic material."""
    out = []
    for file in files[:40]:
        raw = await file.read()
        name = file.filename or "case.txt"
        try:
            if len(raw) > MAX_FILE:
                raise ValueError("larger than 40 MB")
            text = senses.read_text(name, raw)
            if len(text) < 200:
                raise ValueError("too little readable text")
        except ValueError as e:
            out.append({"name": name, "error": str(e)})
            continue
        asyncio.create_task(cases.process(name, text, speciality, by))
        out.append({"name": name, "characters": len(text)})
    return out


@app.get("/api/admin/cases")
async def admin_cases(status: str = "in_review"):
    return {"specialities": cases.SPECIALITIES, "stages": cases.STAGES, "summary": cases.summary(), "cases": cases.listing(status)}


@app.get("/api/admin/cases/{case_id}")
async def admin_case(case_id: int):
    c = cases.get(case_id)
    if not c:
        raise HTTPException(404)
    return c


class CaseIn(BaseModel):
    title: str
    disease: str = ""
    speciality: str = ""
    content: dict
    images: list[int] = []


@app.put("/api/admin/cases/{case_id}")
async def admin_case_save(case_id: int, body: CaseIn):
    cases.save(case_id, body.title, body.disease, body.speciality, body.content, body.images)
    return cases.get(case_id)


@app.post("/api/admin/cases/{case_id}/decision")
async def admin_case_decide(case_id: int, body: DecisionIn):
    if body.action not in ("approve", "reject"):
        raise HTTPException(400)
    if body.action == "approve" and not body.reviewer.strip():
        raise HTTPException(400, "Enter the reviewer's name before approving.")
    cases.decide(case_id, body.action, body.reviewer)
    return {"ok": True}


# ---- AI engine: models, speed, accuracy, tuning, fine-tuning data, overview
@app.get("/api/admin/ai/overview")
async def ai_overview():
    return aiengine.overview()


@app.get("/api/admin/ai/models")
async def ai_models():
    return await aiengine.models()


class RolesIn(BaseModel):
    roles: dict[str, str]


@app.put("/api/admin/ai/models")
async def ai_set_models(body: RolesIn):
    try:
        return await aiengine.set_models(body.roles)
    except ValueError as e:
        raise HTTPException(400, str(e))


class ModelIn(BaseModel):
    model: str
    n: int = 50
    refs: bool = False
    mode: str = ""
    subject: str = ""
    per: int = 0


@app.post("/api/admin/ai/speed")
async def ai_speed(body: ModelIn):
    try:
        return await aiengine.speed(body.model)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))


@app.post("/api/admin/ai/eval/stop")
async def ai_eval_stop():
    return aiengine.stop_eval()


@app.get("/api/admin/ai/eval")
async def ai_eval_runs():
    return {"runs": aiengine.runs(), "modes": {k: v[0] for k, v in aiengine.MODES.items()}, "subjects": aiengine._subject_counts()}


@app.post("/api/admin/ai/eval")
async def ai_eval_start(body: ModelIn):
    try:
        return await aiengine.start_eval(body.model, body.n, body.refs, body.mode, body.subject, body.per)
    except ValueError as e:
        raise HTTPException(400, str(e))


class PullIn(BaseModel):
    name: str


@app.post("/api/admin/ai/pull")
async def ai_pull(body: PullIn):
    try:
        return await aiengine.start_pull(body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/admin/ai/pull")
async def ai_pull_status():
    return {"pulls": aiengine.pulls}


@app.post("/api/admin/ai/remove")
async def ai_remove(body: PullIn):
    try:
        return await aiengine.remove(body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))


class PlayIn(BaseModel):
    model: str
    prompt: str
    system: str = ""
    temperature: float = 0.3
    max_tokens: int = 400


@app.post("/api/admin/ai/play")
async def ai_play(body: PlayIn):
    if not body.prompt.strip():
        raise HTTPException(400, "Type a prompt.")
    return _ndjson(aiengine.play(body.model, body.system, body.prompt, body.temperature, body.max_tokens))


class TutorIn(BaseModel):
    name: str = "doctutorials-tutor"
    base: str
    system: str
    temperature: float = 0.3
    top_p: float = 0.9
    ctx: int = 8192


@app.get("/api/admin/ai/persona")
async def ai_persona():
    return {"system": aiengine.TUTOR_SYSTEM}


@app.post("/api/admin/ai/persona")
async def ai_create_persona(body: TutorIn):
    try:
        return await aiengine.create_tutor(body.name, body.base, body.system, body.temperature, body.top_p, body.ctx)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except llm.LLMError as e:
        raise HTTPException(502, str(e))


# ---- training lab: data -> train -> evaluate -> deploy
@app.get("/api/admin/train/env")
async def train_env():
    return trainer.env(True)


class DatasetIn(BaseModel):
    name: str
    course: bool = True
    bank: bool = True
    bank_n: int = 3000
    subjects: list[str] = []


@app.get("/api/admin/train/datasets")
async def train_datasets():
    return {"datasets": trainer.datasets(), "finetune": aiengine.finetune_stats()}


@app.post("/api/admin/train/datasets")
def train_build(body: DatasetIn):
    try:
        return trainer.build_dataset(body.name, body.course, body.bank, body.bank_n, body.subjects or None)
    except ValueError as e:
        raise HTTPException(400, str(e))


class TrainIn(BaseModel):
    name: str = "run"
    base: str
    dataset: str
    iters: int = 200
    batch: int = 2
    layers: int = 8
    lr: float = 1e-5


@app.post("/api/admin/train/start")
async def train_start(body: TrainIn):
    try:
        return await trainer.start_train(body.name, body.base, body.dataset, body.iters, body.batch, body.layers, body.lr)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/admin/train/runs")
async def train_runs():
    return {"runs": trainer.runs()}


@app.get("/api/admin/train/runs/{rid}")
async def train_run(rid: int):
    r = trainer.get_run(rid)
    if not r:
        raise HTTPException(404)
    return r


@app.post("/api/admin/train/stop/{rid}")
async def train_stop(rid: int):
    try:
        return trainer.stop(rid)
    except ValueError as e:
        raise HTTPException(400, str(e))


class TrainEvalIn(BaseModel):
    run_id: int = 0
    base: str = ""
    n: int = 50


@app.post("/api/admin/train/eval")
async def train_eval(body: TrainEvalIn):
    try:
        return await trainer.start_eval(body.run_id, body.base, body.n)
    except ValueError as e:
        raise HTTPException(400, str(e))


class DeployIn(BaseModel):
    run_id: int
    name: str


@app.post("/api/admin/train/deploy")
async def train_deploy(body: DeployIn):
    try:
        return await trainer.start_deploy(body.run_id, body.name)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/admin/train/runs/{rid}")
async def train_delete_run(rid: int):
    try:
        return trainer.delete_run(rid)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/admin/train/datasets/{name}")
async def train_delete_dataset(name: str):
    try:
        return trainer.delete_dataset(name)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---- knowledge engine: subject data models from the teacher's own books, scans, pictures and lectures
@app.post("/api/admin/kb/upload")
async def kb_upload(files: list[UploadFile] = File(...), subject: str = Form(...)):
    """Streams each file to disk (any size), then reads it in the background. Nothing is held in memory."""
    subject = subject.strip()
    if not subject:
        raise HTTPException(400, "Choose the subject these files belong to.")
    out = []
    for f in files[:40]:
        name = Path(f.filename or "file").name
        if not kb.kind_of(name):
            out.append({"name": name, "error": "This file type is not supported (PDF, video, audio, picture or text)."}); continue
        dest = kb.DIR / f"{uuid.uuid4().hex[:10]}_{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[:80]}"
        size = 0
        h = hashlib.sha256()
        with dest.open("wb") as fh:
            while chunk := await f.read(1 << 20):
                fh.write(chunk); h.update(chunk); size += len(chunk)
        dup = kb.same_file(h.hexdigest())
        if dup:
            dest.unlink(missing_ok=True)
            out.append({"name": name, "error": f"This exact file is already added (as “{dup['name']}”, {dup['subject']})."}); continue
        doc = kb.register(subject, name, str(dest), size, h.hexdigest())
        asyncio.create_task(kb.ingest(doc))
        out.append({"name": name, "id": doc, "mb": round(size / 1e6, 1)})
    return out


@app.get("/api/admin/kb/docs")
async def kb_docs(subject: str = ""):
    return {"docs": kb.docs(subject), "stats": kb.stats(), "pics": kb.pic_jobs}


@app.post("/api/admin/kb/pictures/{doc_id}")
async def kb_pictures(doc_id: int):
    """Reads the pictures inside one PDF (figures, diagrams) so answers can cite and show them. Takes a while: it runs in the background."""
    if doc_id in kb.pic_jobs and not kb.pic_jobs[doc_id]["finished"]:
        raise HTTPException(400, "Already reading this PDF's pictures.")
    asyncio.create_task(kb.read_pictures(doc_id))
    return {"ok": True}


@app.get("/kbimg/{doc_id}/{name}")
async def kb_image(doc_id: int, name: str):
    p = (kb.DIR / "img" / str(int(doc_id)) / Path(name).name)
    if not p.exists() or not p.resolve().is_relative_to((kb.DIR / "img").resolve()):
        raise HTTPException(404)
    return FileResponse(p)


@app.delete("/api/admin/kb/docs/{doc_id}")
async def kb_delete(doc_id: int):
    kb.remove(doc_id)
    return {"ok": True}


class KbVerifyIn(BaseModel):
    ids: list[int]
    on: bool = True
    reviewer: str = ""


@app.post("/api/admin/kb/verify")
async def kb_verify(body: KbVerifyIn):
    try:
        return {"verified": kb.verify(body.ids, body.on, body.reviewer)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/admin/kb/clean/{doc_id}")
async def kb_clean(doc_id: int):
    """Fix misheard medical terms in a lecture transcript (only with words that really occur in medical text) and log every change."""
    try:
        return await kb.clean_speech(doc_id)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/admin/kb/docs/{doc_id}/sample")
async def kb_sample(doc_id: int, n: int = 12):
    try:
        return kb.sample(doc_id, max(4, min(n, 30)))
    except ValueError as e:
        raise HTTPException(404, str(e))


class KbAskIn(BaseModel):
    question: str
    subjects: list[str] = []
    verified_only: bool = False
    fresh: bool = False


@app.post("/api/admin/kb/ask")
async def kb_ask(body: KbAskIn):
    if not body.question.strip():
        raise HTTPException(400, "Type a question.")
    return await kb.answer(body.question.strip(), body.subjects or None, body.verified_only, cache=not body.fresh)


class ExamIn(BaseModel):
    subject: str
    n: int = 30


@app.post("/api/admin/kb/examcheck")
async def kb_examcheck(body: ExamIn):
    try:
        return await kb.start_examcheck(body.subject.strip(), body.n)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/admin/kb/examcheck")
async def kb_examcheck_status():
    return kb.examcheck_status()


@app.delete("/api/admin/kb/examcheck")
async def kb_examcheck_stop():
    kb.exam_job["running"] = False
    return {"ok": True}


@app.get("/api/admin/kb/gaps")
async def kb_gaps():
    return kb.gaps()


@app.post("/api/admin/kb/gaps/recheck")
async def kb_gaps_recheck():
    asyncio.create_task(kb.recheck_gaps())
    return {"ok": True}


@app.delete("/api/admin/kb/gaps/{gid}")
async def kb_gap_dismiss(gid: int):
    kb.gap_dismiss(gid)
    return {"ok": True}


@app.get("/api/admin/kb/jobs")
async def admin_kb_jobs():
    """Everything working in the background, in one list, in plain words."""
    out = []
    for d in kb.docs():
        if d["status"] in ("queued", "reading", "learning"):
            out.append({"what": f"Reading {d['name']}", "detail": d["step"] or d["status"], "pct": round((d["progress"] or 0) * 100)})
    for doc_id, j in kb.pic_jobs.items():
        if not j["finished"]:
            out.append({"what": "Reading pictures from a book", "detail": j["step"], "pct": round(100 * j["done"] / j["total"]) if j["total"] else 0})
    g = kag.status()
    if g["running"] or g["left"]:
        tot = g["read"] + g["left"]
        out.append({"what": "Building the knowledge map", "detail": ("paused" if g["paused"] else f"{g['read']:,} of {tot:,} passages") + (f", about {round(g['eta_min'] / 60, 1)} hours left" if g.get("eta_min") else ""), "pct": round(100 * g["read"] / tot) if tot else 0, "pausable": True, "paused": g["paused"]})
    t = max(kb.tests.values(), key=lambda t: t["id"], default=None)
    if t and not t.get("finished"):
        out.append({"what": "Accuracy test (own questions)", "detail": f"{t['done']} of {t['n']}", "pct": round(100 * t["done"] / max(1, t["n"]))})
    e = kb.exam_job
    if e.get("running"):
        out.append({"what": f"Real exam questions: {e['subject']}", "detail": f"{e['done']} of {e['n']}", "pct": round(100 * e["done"] / max(1, e["n"]))})
    if kb.gap_job["running"]:
        out.append({"what": "Trying unanswered questions again", "detail": f"{kb.gap_job['done']} of {kb.gap_job['total']}", "pct": round(100 * kb.gap_job["done"] / max(1, kb.gap_job["total"]))})
    return {"jobs": out, "ready_answers": kb.answer_cache()}


@app.get("/api/admin/kb/cache")
async def kb_cache():
    return kb.answer_cache()


@app.delete("/api/admin/kb/cache")
async def kb_cache_clear():
    return kb.answer_cache(clear=True)


@app.get("/api/models3d")
async def student_models(q: str = "", subject: str = ""):
    """3-D models the student can open (hidden ones are left out)."""
    return models3d.listing(q, subject, live_only=True)


@app.get("/kb3d/{name}")
async def model_file(name: str):
    p = models3d.DIR / Path(name).name
    if not p.exists() or p.suffix.lower().lstrip(".") not in models3d.KINDS:
        raise HTTPException(404)
    return FileResponse(p, headers={"Cache-Control": "public, max-age=86400"})


@app.get("/api/admin/models3d")
async def admin_models():
    return models3d.listing(live_only=False)


@app.post("/api/admin/models3d/upload")
async def admin_models_upload(files: list[UploadFile] = File(...), subject: str = Form("Anatomy")):
    out = []
    for f in files[:40]:
        name = Path(f.filename or "model").name
        ext = name.lower().rsplit(".", 1)[-1]
        if ext not in models3d.KINDS:
            out.append({"name": name, "error": "Use a .stl, .glb, .gltf or .obj file."}); continue
        dest = models3d.DIR / f"u{int(time.time() * 1000)}_{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[-80:]}"
        size = 0
        with dest.open("wb") as fh:
            while chunk := await f.read(1 << 20):
                fh.write(chunk); size += len(chunk)
        title = re.sub(r"[_\-]+", " ", Path(name).stem).strip().capitalize()
        out.append({"name": name, "id": models3d.add(subject.strip() or "Anatomy", title, dest.name, size)})
    return out


class ModelIn(BaseModel):
    name: str | None = None
    description: str | None = None
    status: str | None = None
    credit: str | None = None


@app.post("/api/admin/models3d/{mid}")
async def admin_model_edit(mid: int, body: ModelIn):
    if not models3d.update(mid, body.name, body.description, body.status, body.credit):
        raise HTTPException(404, "No such model.")
    return {"ok": True}


@app.delete("/api/admin/models3d/{mid}")
async def admin_model_delete(mid: int):
    if not models3d.remove(mid):
        raise HTTPException(404, "No such model.")
    return {"ok": True}


@app.get("/api/figures")
async def student_figures(subject: str = "", q: str = "", limit: int = 48, offset: int = 0):
    """Labelled figures from the verified books, for the student's Images page."""
    return kb.figures(0, subject, q, min(limit, 96), offset, verified_only=True)


@app.get("/api/admin/kb/figures")
async def kb_figures(doc_id: int = 0, subject: str = "", q: str = "", limit: int = 60, offset: int = 0):
    return kb.figures(doc_id, subject, q, min(limit, 200), offset)


class FigIn(BaseModel):
    caption: str = ""
    description: str = ""
    labels: list[dict] = []


@app.post("/api/admin/kb/figures/{chunk_id}")
async def kb_figure_edit(chunk_id: int, body: FigIn):
    if not await kb.set_labels(chunk_id, body.caption, body.labels, body.description):
        raise HTTPException(404, "No such figure.")
    return {"ok": True}


@app.delete("/api/admin/kb/figures/{chunk_id}")
async def kb_figure_delete(chunk_id: int):
    if not kb.remove_figure(chunk_id):
        raise HTTPException(404, "No such figure.")
    return {"ok": True}


@app.get("/api/admin/kag")
async def kag_status():
    return kag.status()


class KagIn(BaseModel):
    pause: bool = False


@app.post("/api/admin/kag")
async def kag_control(body: KagIn):
    kag.pause(body.pause)
    return kag.status()


@app.get("/api/admin/kag/about")
async def kag_about(q: str):
    return kag.about(q)


@app.post("/api/admin/kb/reason")
async def kb_reason(body: KbAskIn):
    if not body.question.strip():
        raise HTTPException(400, "Type a question or describe a case.")
    return await kb.reason(body.question.strip(), body.subjects or None, body.verified_only)


class KbTestIn(BaseModel):
    n: int = 10
    subject: str = ""
    expand: bool = False
    replay: bool = False


@app.post("/api/admin/kb/selftest")
async def kb_selftest(body: KbTestIn):
    try:
        return await kb.start_selftest(max(3, min(body.n, 60)), body.subject, body.expand, body.replay)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/admin/kb/selftest")
async def kb_selftest_status():
    last = max(kb.tests.values(), key=lambda t: t["id"], default=None)
    return {"current": last, "last": store.kv_get("kb_selftest")}


class AiServerIn(BaseModel):
    backend: str
    url: str = ""
    key: str | None = None
    embed: bool = False


@app.get("/api/admin/ai/server")
def admin_ai_server():
    return aiengine.server()


@app.post("/api/admin/ai/server")
async def admin_ai_server_set(body: AiServerIn):
    try:
        return await aiengine.set_server(body.backend, body.url, body.key, body.embed)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/admin/ai/tuning")
async def ai_tuning():
    return aiengine.tuning()


class TuneIn(BaseModel):
    values: dict


@app.put("/api/admin/ai/tuning")
async def ai_set_tuning(body: TuneIn):
    try:
        return aiengine.set_tuning(body.values)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))


@app.post("/api/admin/ai/finetune-export")
async def ai_finetune_export():
    return aiengine.export_finetune()


@app.get("/api/admin/demand")
async def admin_demand():
    return validated.demand()


@app.get("/api/spotter")
async def spotter(subject: str = "", kind: str = ""):
    """A random library image for identification practice."""
    sql, args = "SELECT * FROM images WHERE status!='rejected'", []
    for col, val in (("subject", subject), ("kind", kind)):
        if val:
            sql += f" AND {col}=?"
            args.append(val)
    rows = store.q(sql + " ORDER BY RANDOM() LIMIT 1", args)
    if not rows:
        raise HTTPException(404, "No images for that filter yet.")
    return dict(rows[0])


@app.get("/api/atlas")
async def atlas():
    return mind.ANATOMY


# ---------------------------------------------------------------- Anatomy in motion (AI-drawn specimen films; published only after a person checks them)
@app.get("/api/motion")
async def motion_list():
    return motion.learner()


@app.get("/api/admin/motion")
async def admin_motion_list():
    return motion.admin_list()


@app.post("/api/admin/motion/create")
async def admin_motion_create(file: UploadFile = File(...), title: str = Form(""), region: str = Form("")):
    """A new film from a clip uploaded in the admin. It arrives as a draft with nothing marked on it yet."""
    name = Path(file.filename or "clip.mp4").name
    if name.lower().rsplit(".", 1)[-1] not in ("mp4", "mov", "m4v", "webm", "mkv"):
        raise HTTPException(400, "Upload a video clip (MP4 or MOV).")
    tmp = motion.DIR / f".upload-{int(time.time() * 1000)}-{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[-60:]}"
    try:
        with tmp.open("wb") as fh:
            while chunk := await file.read(1 << 20):
                fh.write(chunk)
        mid = await asyncio.to_thread(motion.create_from_video, title, region, tmp)
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        tmp.unlink(missing_ok=True)
    return {"id": mid}


@app.get("/api/admin/motion/{mid}/frame")
async def admin_motion_frame(mid: int, f: int = 0):
    try:
        jpg = await asyncio.to_thread(motion.frame_jpeg, mid, f)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return Response(jpg, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=300"})


class MotionTrackIn(BaseModel):
    frame: int = 0
    points: list[dict]
    pivot: int
    a: int
    b: int
    angle_label: str = ""


@app.post("/api/admin/motion/{mid}/track")
async def admin_motion_track(mid: int, body: MotionTrackIn):
    try:
        return await asyncio.to_thread(motion.track, mid, body.frame, body.points, body.pivot, body.a, body.b, body.angle_label)
    except ValueError as e:
        raise HTTPException(400, str(e))


class MotionImportIn(BaseModel):
    slug: str
    title: str
    path: str
    poster: str = ""
    region: str = ""
    description: str = ""
    source: str = ""


@app.post("/api/admin/motion/import")
async def admin_motion_import(body: MotionImportIn):
    try:
        mid = await asyncio.to_thread(motion.import_built, body.slug, body.title, Path(body.path), Path(body.poster) if body.poster else None, body.region, body.description, body.source)
    except (ValueError, OSError) as e:
        raise HTTPException(400, str(e))
    return {"id": mid}


class MotionIn(BaseModel):
    title: str | None = None
    region: str | None = None
    subject: str | None = None
    topic: str | None = None
    description: str | None = None
    review_note: str | None = None
    angle_label: str | None = None
    structures: list[dict] | None = None
    chapters: list[dict] | None = None
    measures: list[dict] | None = None


@app.get("/api/admin/motion/{mid}")
async def admin_motion_one(mid: int):
    m = motion.get(mid)
    if not m:
        raise HTTPException(404, "No such item.")
    return m


@app.post("/api/admin/motion/{mid}")
async def admin_motion_update(mid: int, body: MotionIn):
    if not motion.update(mid, body.model_dump(exclude_none=True)):
        raise HTTPException(404, "No such item.")
    return {"ok": True}


class MotionStatusIn(BaseModel):
    status: str
    reviewer: str = ""


@app.post("/api/admin/motion/{mid}/status")
async def admin_motion_status(mid: int, body: MotionStatusIn):
    try:
        motion.set_status(mid, body.status, body.reviewer)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.delete("/api/admin/motion/{mid}")
async def admin_motion_delete(mid: int):
    if not motion.remove(mid):
        raise HTTPException(404, "No such item.")
    return {"ok": True}


# ---------------------------------------------------------------- 3-D Anatomy Atlas (CMS-managed)
@app.get("/api/anatomy3d")
async def anatomy3d():
    """The published atlas for the learner app: bodies, systems, models, every named structure with its material."""
    return atlas3d.learner()


@app.get("/api/anatomy3d/find")
async def anatomy3d_find(q: str):
    return atlas3d.find(q)


@app.get("/anatomy3d/{name}")
async def anatomy3d_file(name: str):
    p = atlas3d.DIR / Path(name).name
    if not p.exists() or p.suffix.lower() != ".glb":
        raise HTTPException(404)
    return FileResponse(p, media_type="model/gltf-binary", headers={"Cache-Control": "public, max-age=31536000, immutable"})     # the address carries the version, so a new file is a new address


@app.get("/api/admin/anatomy3d")
async def admin_anatomy3d():
    return atlas3d.admin_list()


@app.get("/api/admin/anatomy3d/{mid}")
async def admin_anatomy3d_one(mid: int):
    m = atlas3d.get(mid)
    if not m:
        raise HTTPException(404, "No such model.")
    return {"model": m, "materials": atlas3d.MATERIALS, "collections": {k: v["title"] for k, v in atlas3d.COLLECTIONS.items()}}


async def _save_upload(f: UploadFile) -> Path:
    name = Path(f.filename or "model.glb").name
    if name.lower().rsplit(".", 1)[-1] not in ("glb", "obj"):
        raise HTTPException(400, f"{name}: use a GLB file (or OBJ, which is converted).")
    tmp = atlas3d.DIR / f".upload-{int(time.time() * 1000)}-{re.sub(r'[^A-Za-z0-9._-]+', '_', name)[-60:]}"
    with tmp.open("wb") as fh:
        while chunk := await f.read(1 << 20):
            fh.write(chunk)
    return tmp


@app.post("/api/admin/anatomy3d/upload")
async def admin_anatomy3d_upload(files: list[UploadFile] = File(...), subject: str = Form("Anatomy")):
    out = []
    for f in files[:20]:
        tmp = None
        try:
            tmp = await _save_upload(f)
            mid = await asyncio.to_thread(atlas3d.add_upload, tmp, f.filename or "model.glb", subject.strip() or "Anatomy")
            out.append({"name": f.filename, "id": mid})
        except (ValueError, HTTPException) as e:
            out.append({"name": f.filename, "error": getattr(e, "detail", None) or str(e)})
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
    return out


@app.post("/api/admin/anatomy3d/{mid}/replace")
async def admin_anatomy3d_replace(mid: int, file: UploadFile = File(...)):
    tmp = await _save_upload(file)
    try:
        return await asyncio.to_thread(atlas3d.replace_file, mid, tmp, file.filename or "model.glb")
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        tmp.unlink(missing_ok=True)


class AtlasModelIn(BaseModel):
    title: str | None = None
    organ: str | None = None
    sex: str | None = None
    system: str | None = None
    collection: str | None = None
    subject: str | None = None
    topic: str | None = None
    subtopic: str | None = None
    description: str | None = None
    credit: str | None = None
    source: str | None = None
    source_url: str | None = None
    license: str | None = None
    license_url: str | None = None
    sort: int | None = None


@app.post("/api/admin/anatomy3d/{mid}")
async def admin_anatomy3d_update(mid: int, body: AtlasModelIn):
    if not atlas3d.update(mid, body.model_dump(exclude_none=True)):
        raise HTTPException(404, "No such model.")
    return {"ok": True}


class AtlasStatusIn(BaseModel):
    status: str
    reviewer: str = ""


@app.post("/api/admin/anatomy3d/{mid}/status")
async def admin_anatomy3d_status(mid: int, body: AtlasStatusIn):
    try:
        atlas3d.set_status(mid, body.status, body.reviewer)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.delete("/api/admin/anatomy3d/{mid}")
async def admin_anatomy3d_delete(mid: int):
    if not atlas3d.remove(mid):
        raise HTTPException(404, "No such model.")
    return {"ok": True}


class AtlasPartIn(BaseModel):
    label: str | None = None
    description: str | None = None
    synonyms: str | None = None
    material: str | None = None
    color: str | None = None
    opacity: float | None = None
    hidden: bool | None = None


@app.post("/api/admin/anatomy3d/parts/{pid}")
async def admin_anatomy3d_part(pid: int, body: AtlasPartIn):
    if not atlas3d.set_part(pid, body.model_dump(exclude_none=True)):
        raise HTTPException(404, "No such structure.")
    return {"ok": True}


@app.get("/api/atlas3d")
async def atlas3d_legacy_manifest():
    """The assembled 3-D atlases for the interactive explorer (independent of the whiteboard's 3-D setting)."""
    return models3d.ATLAS


@app.get("/api/atlas/about")
async def atlas_about(name: str):
    """What the verified books say about one structure of the 3-D atlas: facts from the knowledge graph (each with its page) and the book figures that show it."""
    n = re.sub(r"\s+", " ", name.strip().lower())[:80]
    plain = re.sub(r"^(right|left) ", "", n)
    # The graph only tells us WHERE the books talk about this structure. What the student reads is the book's own sentence, word for word:
    # a fact rewritten by a model can come out reversed ("A lies in front of B"), and that must never be shown as the book's statement.
    chunks = []
    for c in dict.fromkeys([n, plain]):
        for f in kag.about(c, 80).get("facts", []):
            if f["verified"] and f["chunk_id"] not in chunks:
                chunks.append(f["chunk_id"])
    quotes, seen = [], set()
    for cid in chunks[:40]:
        r = store.q("SELECT c.text, c.loc, c.subject, d.name doc FROM kb_chunks c JOIN kb_docs d ON d.id=c.doc_id WHERE c.id=? AND d.verified=1", (cid,))
        if not r:
            continue
        for sent in re.split(r"(?<=[.!?])\s+(?=[A-Z(])", re.sub(r"\s+", " ", r[0]["text"])):
            low = sent.lower()
            if plain in low and 40 <= len(sent) <= 320 and low not in seen:
                seen.add(low); quotes.append({"text": sent.strip(), "subject": r[0]["subject"], "doc": r[0]["doc"], "loc": r[0]["loc"]})
                break
        if len(quotes) >= 5:
            break
    return {"quotes": quotes, "figures": kb.figures(q=plain, limit=3, verified_only=True)["items"]}


@app.get("/api/coverage")
async def coverage():
    """What the tutor has for each subject: keyed exam questions, images, and 3D models overall."""
    mcq = {r["subject"]: r["c"] for r in store.q("SELECT subject, COUNT(*) c FROM questions WHERE kind='mcq' GROUP BY subject")}
    img = {r["subject"]: r["c"] for r in store.q("SELECT subject, COUNT(*) c FROM images WHERE status!='rejected' GROUP BY subject")}
    ok = {r["subject"]: r["c"] for r in store.q("SELECT subject, COUNT(*) c FROM images WHERE status='approved' GROUP BY subject")}
    fcount: dict = {}
    for f in formulas.FORMULAS:
        fcount[f["subject"]] = fcount.get(f["subject"], 0) + 1
    return {"subjects": [{"subject": s, "mcqs": mcq.get(s, 0), "images": img.get(s, 0), "approved": ok.get(s, 0), "formulas": fcount.get(s, 0)} for s in exam.SUBJECTS],
            "models": len(mind.ANATOMY), "structures": sum(len(v["parts"]) for v in mind.ANATOMY.values()), "library": library.summary()}


@app.post("/api/explain-image")
async def explain_image(file: UploadFile = File(...), question: str = Form(""), lang: str = Form("en")):
    raw = await file.read()
    if len(raw) > MAX_FILE:
        raise HTTPException(413, "Image is larger than 40 MB.")
    with mind.attention():
        store.emit("visual", "see", f"studying {file.filename}")
        seen = await senses.explain_image(raw, question.strip())
        name = f"{uuid.uuid4().hex[:12]}{Path(file.filename or 'image.jpg').suffix.lower() or '.jpg'}"
        (MEMORY / "media" / name).write_bytes(raw)
        findings = [f for f in seen.get("findings", []) if f.get("say")][:6]
        text = (f"Saw a {seen.get('image_type', 'image')}: {seen.get('title', '')}. "
                + " ".join(f"{f['label']}: {f['say']}" for f in findings) + f" {seen.get('takeaway', '')}")
        if mind.STRICT:                                    # a model's reading of a student's upload is not verified teaching: it is shown to that student and not kept as shared memory
            res = {"new": [], "reinforced": []}
        else:
            res = await mind.perceive(text, modality="vision", source=file.filename or "image", importance=0.55,
                                      meta={"image": name}, split=False, gist=seen.get("title", "")[:200])
        if lang == "hi":
            for f in findings:
                f["say"] = (await mind._to_hindi([f["say"]]))[0]
            seen["takeaway_say"] = (await mind._to_hindi([seen.get("takeaway", "")]))[0] if seen.get("takeaway") else ""
        return {**seen, "findings": findings, "image": name, "memory": (res["new"] or res["reinforced"] or [None])[0]}


class FeedbackIn(BaseModel):
    memory_ids: list[int]
    good: bool


@app.get("/api/greet")
async def greet(lang: str = "en"):
    return {"text": mind.greeting(lang)}


@app.post("/api/feedback")
async def feedback(body: FeedbackIn):
    mind.feedback(body.memory_ids, body.good)
    return {"ok": True}


@app.post("/api/session/reset")
async def reset_session(session: str = "default"):
    mind.sessions.pop(session, None)
    return {"ok": True}


# ------------------------------------------------------------------------ teach
class TeachIn(BaseModel):
    text: str
    source: str = ""
    importance: float = 0.6


@app.post("/api/teach")
async def teach(body: TeachIn):
    if len(body.text.strip()) < 3:
        raise HTTPException(400, "Nothing to learn.")
    long = len(body.text) > 1500
    with mind.attention():
        res = await mind.perceive(body.text, modality="document" if long else "text",
                                  source=body.source.strip() or ("pasted text" if long else "note"),
                                  importance=max(0.1, min(1.0, body.importance)))
    return res


async def _ingest(filename: str, raw: bytes, note: str = "") -> dict:
    kind = senses.kind_of(filename)
    if kind == "image":
        store.emit("visual", "see", f"looking at {filename}")
        seen = await senses.see(raw, note)
        name = f"{uuid.uuid4().hex[:12]}{Path(filename).suffix.lower()}"
        (MEMORY / "media" / name).write_bytes(raw)
        text = senses.describe_sight(seen, note)
        res = await mind.perceive(text, modality="vision", source=filename, importance=0.55,
                                  meta={"image": name}, split=False, gist=seen.get("description", "")[:200])
        return {**res, "kind": "image", "seen": seen, "image": name, "text": text}
    if kind == "audio":
        store.emit("auditory", "hear", f"listening to {filename}")
        heard = await senses.hear(raw, Path(filename).suffix or ".webm")
        if not heard["text"]:
            raise ValueError(f"No speech was detected in {filename}.")
        res = await mind.perceive(heard["text"], modality="audio", source=filename, importance=0.55,
                                  meta={"language": heard["language"], "duration": heard["duration"]})
        return {**res, "kind": "audio", "heard": heard}
    if kind == "text":
        text = senses.read_text(filename, raw)
        if len(text) < 3:
            raise ValueError(f"{filename} is empty.")
        res = await mind.perceive(text, modality="document", source=filename, importance=0.5)
        return {**res, "kind": "document", "characters": len(text)}
    raise ValueError(f"Unsupported file type: {filename}")


@app.post("/api/teach/file")
async def teach_file(file: UploadFile = File(...), note: str = Form("")):
    raw = await file.read()
    if len(raw) > MAX_FILE:
        raise HTTPException(413, "File is larger than 40 MB.")
    with mind.attention():
        return {"filename": file.filename, **(await _ingest(file.filename or "upload", raw, note))}


class FolderIn(BaseModel):
    path: str


_folder_jobs: dict[str, dict] = {}


@app.post("/api/teach/folder")
async def teach_folder(body: FolderIn):
    root = Path(body.path).expanduser()
    if not root.is_dir():
        raise HTTPException(400, f"Not a folder: {root}")
    files = [p for p in sorted(root.rglob("*")) if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts)
             and senses.kind_of(p.name) != "unknown" and p.suffix and p.stat().st_size <= MAX_FILE
             and not any(part in ("node_modules", "__pycache__", ".venv", "venv") for part in p.parts)][:400]
    job = {"id": uuid.uuid4().hex[:8], "total": len(files), "done": 0, "learned": 0, "errors": [], "finished": False}
    _folder_jobs[job["id"]] = job

    async def run():
        for p in files:
            try:
                res = await _ingest(str(p.relative_to(root)), p.read_bytes())
                job["learned"] += len(res["new"])
            except Exception as e:
                job["errors"].append(f"{p.name}: {e}"[:200])
            job["done"] += 1
            store.emit("thalamus", "progress", f"folder: {job['done']}/{job['total']} files read")
        job["finished"] = True

    asyncio.create_task(run())
    return job


@app.get("/api/teach/folder/{job_id}")
async def folder_job(job_id: str):
    if job_id not in _folder_jobs:
        raise HTTPException(404)
    return _folder_jobs[job_id]


# ----------------------------------------------------------------------- speech
@app.post("/api/hear")
async def hear(file: UploadFile = File(...), lang: str = Form("en")):
    raw = await file.read()
    store.emit("auditory", "hear", "listening")
    with mind.attention():
        heard = await senses.hear(raw, Path(file.filename or "a.webm").suffix or ".webm", lang)
    store.emit("wernicke", "comprehend", f"heard: {heard['text'][:100]}")
    return heard


class SpeakIn(BaseModel):
    text: str
    lang: str = "en"
    gender: str = "female"


@app.post("/api/speak")
async def speak(body: SpeakIn):
    store.emit("broca", "speak", "speaking")
    wav = await senses.speak(body.text, body.lang, body.gender)
    return Response(wav, media_type="audio/wav")


# ----------------------------------------------------------- decide / check / etc
class DecideIn(BaseModel):
    question: str
    options: list[str] = []


@app.post("/api/decide")
async def decide(body: DecideIn):
    if len(body.question.strip()) < 5:
        raise HTTPException(400, "Describe the decision.")
    return await mind.decide(body.question.strip(), [o.strip() for o in body.options if o.strip()] or None)


@app.get("/api/decisions")
async def decisions():
    out = []
    for r in store.q("SELECT * FROM decisions ORDER BY id DESC LIMIT 30"):
        res = json.loads(r["result"])
        out.append({"id": r["id"], "ts": r["ts"], "question": r["question"], "outcome": r["outcome"],
                    "recommendation": res["verdict"]["recommendation"], "confidence": res["confidence"], "result": res})
    return out


class OutcomeIn(BaseModel):
    outcome: str


@app.post("/api/decisions/{decision_id}/outcome")
async def outcome(decision_id: int, body: OutcomeIn):
    try:
        await mind.record_outcome(decision_id, body.outcome.strip())
    except KeyError:
        raise HTTPException(404)
    return {"ok": True}


class CheckIn(BaseModel):
    text: str


@app.post("/api/check")
async def check(body: CheckIn):
    if len(body.text.strip()) < 5:
        raise HTTPException(400, "Enter a statement to check.")
    return await mind.check(body.text.strip())


@app.get("/api/detections")
async def detections(all: bool = False):
    rows = store.q(f"SELECT * FROM detections {'' if all else 'WHERE resolved=0'} ORDER BY id DESC LIMIT 100")
    out = []
    for r in rows:
        d = dict(r)
        d["memory_ids"] = json.loads(d["memory_ids"])
        d["memories"] = [mind._brief(m) for m in store.get_many(d["memory_ids"][:4])]
        out.append(d)
    return out


@app.post("/api/detections/{det_id}/resolve")
async def resolve(det_id: int):
    store.x("UPDATE detections SET resolved=1 WHERE id=?", (det_id,))
    return {"ok": True}


@app.get("/api/analyze/memory")
async def analyze_memory():
    return await mind.analyze_memory()


@app.post("/api/analyze/data")
async def analyze_data(file: UploadFile = File(...), question: str = Form("")):
    raw = await file.read()
    if len(raw) > MAX_FILE:
        raise HTTPException(413, "File is larger than 40 MB.")
    return await mind.analyze_data(raw, file.filename or "data.csv", question.strip())


@app.get("/api/suggestions")
async def suggestions():
    out = []
    for r in store.q("SELECT * FROM suggestions WHERE status='open' ORDER BY priority DESC, id DESC LIMIT 40"):
        d = dict(r)
        d["based_on"] = json.loads(d["based_on"])
        out.append(d)
    return out


class SuggestIn(BaseModel):
    focus: str = ""


@app.post("/api/suggest")
async def suggest(body: SuggestIn):
    return await mind.suggest(body.focus.strip())


class StatusIn(BaseModel):
    status: str


@app.post("/api/suggestions/{sid}")
async def suggestion_status(sid: int, body: StatusIn):
    if body.status not in ("open", "done", "dismissed"):
        raise HTTPException(400)
    row = store.q("SELECT based_on FROM suggestions WHERE id=?", (sid,))
    if not row:
        raise HTTPException(404)
    store.x("UPDATE suggestions SET status=? WHERE id=?", (body.status, sid))
    if body.status in ("done", "dismissed"):  # acting on a suggestion is a reward signal
        mind.feedback(json.loads(row[0]["based_on"]), body.status == "done")
    return {"ok": True}


@app.post("/api/sleep")
async def sleep():
    return await mind.sleep()


@app.post("/api/train")
async def train():
    with mind.attention():
        return await learning.train()


@app.post("/api/reindex")
async def reindex():
    return {"reindexed": await mind.reindex()}


# --------------------------------------------------------------------- memories
@app.get("/api/memories")
async def memories(q: str = "", region: str = "", limit: int = 60):
    limit = max(1, min(limit, 300))
    if q.strip():
        mems = await mind.recall([q.strip()], k=min(limit, 30), reinforce=False)
        store.emit("hippocampus", "search", f"searched memory for: {q[:70]}", [m["id"] for m in mems])
    else:
        mems = [store._row(r) for r in store.q("SELECT * FROM memories WHERE archived=0 ORDER BY id DESC LIMIT ?", (limit * 3,))]
    if region:
        mems = [m for m in mems if m["region"] == region]
    return [mind._brief(m) for m in mems[:limit]]


@app.get("/api/memories/{mid}")
async def memory(mid: int):
    m = store.get(mid)
    if not m:
        raise HTTPException(404)
    neigh = store.neighbors(mid, 10)
    by_id = {n["id"]: n for n in store.get_many([n for n, _, _ in neigh])}
    return {**m, "concepts": store.concepts_of(mid),
            "relations": [dict(r) for r in store.q("SELECT src, rel, dst FROM relations WHERE memory_id=?", (mid,))],
            "links": [{"id": n, "weight": round(w, 3), "kind": k, "gist": by_id[n]["gist"] or by_id[n]["content"][:120]}
                      for n, w, k in neigh if n in by_id]}


@app.delete("/api/memories/{mid}")
async def forget(mid: int):
    m = store.get(mid)
    if not m:
        raise HTTPException(404)
    img = m["meta"].get("image")
    if img:
        (MEMORY / "media" / img).unlink(missing_ok=True)
    store.delete(mid)
    store.emit("hippocampus", "forget", f"forgot memory #{mid}")
    return {"ok": True}


class StudyIn(BaseModel):
    source: str
    lang: str = "en"


@app.post("/api/source/study")
async def source_study(body: StudyIn):
    return await mind.study_source(body.source, body.lang)


@app.get("/api/sources")
async def sources():
    return [dict(r) for r in store.q(
        "SELECT source, modality, COUNT(*) n, MAX(created) last FROM memories WHERE archived=0 AND source!='' "
        "GROUP BY source, modality ORDER BY last DESC LIMIT 200")]


@app.delete("/api/sources")
async def forget_source(source: str):
    for r in store.q("SELECT meta FROM memories WHERE source=?", (source,)):
        img = json.loads(r["meta"] or "{}").get("image")
        if img:
            (MEMORY / "media" / img).unlink(missing_ok=True)
    n = store.delete_source(source)
    store.emit("hippocampus", "forget", f"forgot {n} memories from {source}")
    return {"forgotten": n}


def main() -> None:
    import uvicorn
    import os
    import socket
    host = os.environ.get("BRAIN_HOST", CFG["host"])
    print(f"\n  Brain is waking up → http://{CFG['host']}:{CFG['port']}\n  Memory lives in     → {MEMORY}")
    if host not in ("127.0.0.1", "localhost"):
        try:
            sk = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sk.connect(("8.8.8.8", 80))
            print(f"  iPad (same Wi-Fi)   → http://{sk.getsockname()[0]}:{CFG['port']}   (the admin portal stays on this computer)")
        except OSError:
            pass
    print()
    uvicorn.run(app, host=host, port=int(os.environ.get("BRAIN_PORT", CFG["port"])), log_level="warning")


if __name__ == "__main__":
    main()
