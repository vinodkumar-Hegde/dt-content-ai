"""Anatomy in motion: a photoreal "specimen" clip of one movement, played in our own player.

What we take from outside is small: the clip of the joint moving and, for every frame, where each structure is and what the joint angle is
(made with the open "anatomy" skill, github.com/Nyxera0x/anatomy, MIT: an image model draws the specimen, a video model moves it, the frames are
measured). Everything a student sees around it is ours and is edited in the admin: the names on the structures, the note on each, the steps of the
guided tour, the names and units of the measurements. The player adds what the app already knows: sentences from the verified books, the tutor,
the same structure in the 3-D atlas, a self-test.

The pictures are DRAWN BY AN AI MODEL. They can be wrong in ways a student cannot see, so an item is a draft until a named person who knows the
anatomy has checked it and published it. Only published items reach students.

An item is a folder: memory/motion/<slug>/ with clip.mp4, data.json (per-frame angle, structure positions, measurements) and poster.jpg.
"""
from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path

from .config import MEMORY
from .memory import store

DIR = Path(MEMORY) / "motion"
DIR.mkdir(parents=True, exist_ok=True)

store.x("""CREATE TABLE IF NOT EXISTS motion_items(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, title TEXT, region TEXT DEFAULT '', subject TEXT DEFAULT 'Anatomy', topic TEXT DEFAULT '',
  description TEXT DEFAULT '', page TEXT DEFAULT '', film TEXT DEFAULT '', poster TEXT DEFAULT '', source TEXT DEFAULT '', status TEXT DEFAULT 'draft',
  reviewed_by TEXT DEFAULT '', reviewed_at REAL DEFAULT 0, review_note TEXT DEFAULT '', added REAL, updated REAL)""")
for _c, _t in (("clip", "TEXT DEFAULT ''"), ("data", "TEXT DEFAULT ''"), ("structures", "TEXT DEFAULT '[]'"), ("chapters", "TEXT DEFAULT '[]'"), ("measures", "TEXT DEFAULT '[]'"), ("angle_label", "TEXT DEFAULT 'Joint angle'")):
    if not any(r["name"] == _c for r in store.q("PRAGMA table_info(motion_items)")):
        store.x(f"ALTER TABLE motion_items ADD COLUMN {_c} {_t}")

# First names for the tracked points. They are a starting point for the reviewer, who can change any of them.
NAMES = {"biceps": "Biceps brachii", "bic_up": "Biceps brachii (upper part)", "tendon": "Biceps tendon", "brachialis": "Brachialis", "artery": "Brachial artery", "humerus": "Humerus",
         "head": "Head of humerus", "triceps": "Triceps brachii", "elbow": "Elbow joint", "insertion": "Tendon insertion", "radius": "Radius", "ulna": "Ulna", "hand": "Hand",
         "olecranon": "Olecranon", "tri_tendon": "Triceps tendon", "tri_far": "Triceps brachii (far end)", "tri_mid": "Triceps brachii (middle)", "achilles": "Calcaneal (Achilles) tendon",
         "calcaneus": "Calcaneus", "tibia": "Tibia", "fibula": "Fibula", "talus": "Talus", "ankle": "Ankle joint", "gastrocnemius": "Gastrocnemius", "soleus": "Soleus", "heel": "Heel", "toes": "Toes"}
HELPERS = {"bic_up", "tri_far", "tri_mid", "tend_up", "tibia_lo", "unit_top"}                 # points the tracker needs but a student does not: hidden to start with
MEASURES = {"unit": ("Muscle shortening", "mm", 1), "ratio": ("Muscle force for each unit of load", "times", 1), "armA": ("Muscle's lever arm", "cm", 2), "armB": ("Load's lever arm", "cm", 1),
            "heel": ("Heel rise", "mm", 0), "lever": ("Muscle's lever arm", "cm", 2)}


def _j(text: str, default):
    try:
        return json.loads(text) if text else default
    except ValueError:
        return default


def _row(r, full: bool = True) -> dict:
    d = dict(r)
    base = f"/motion/{d['slug']}/"
    d["clip_url"] = base + d["clip"] + f"?v={int(d['updated'] or 0)}" if d.get("clip") else ""
    d["data_url"] = base + d["data"] + f"?v={int(d['updated'] or 0)}" if d.get("data") else ""
    d["poster_url"] = base + d["poster"] if d["poster"] else ""
    what = "Illustration drawn by an AI model, measured frame by frame" if "anatomy skill" in (d.get("source") or "") else "Clip added by your teachers, measured frame by frame"
    d["made"] = f"{what}. Checked by {d['reviewed_by']}." if d["status"] == "published" and d["reviewed_by"] else f"{what}. Not yet checked by a person."
    for k, dflt in (("structures", []), ("chapters", []), ("measures", [])):
        d[k] = _j(d.get(k) or "", dflt) if full else None
    d["marks"] = _j(d.get("marks") or "", None)
    return d


def learner() -> list[dict]:
    out = []
    for r in store.q("SELECT * FROM motion_items WHERE status='published' ORDER BY title"):
        d = _row(r)
        d["structures"] = [s for s in d["structures"] if not s.get("hidden")]
        out.append({k: d[k] for k in ("id", "slug", "title", "region", "subject", "topic", "description", "clip_url", "data_url", "poster_url", "made", "source", "structures", "chapters", "measures", "angle_label")})
    return out


def admin_list() -> list[dict]:
    return [_row(r) for r in store.q("SELECT * FROM motion_items ORDER BY status='published', title")]


def _pretty(key: str) -> str:
    return NAMES.get(key) or key.replace("_", " ").strip().capitalize()


def import_built(slug: str, title: str, built: Path, poster: Path | None = None, region: str = "", description: str = "", source: str = "") -> int:
    """Bring in one movement built by the skill (`built` is its output folder). We keep the clip and the measurements only, and make our own record of names, notes and steps. Arrives as a draft."""
    slug = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")
    web = built / "web"
    datas = [f for f in sorted(web.glob("*.json"))] if web.is_dir() else []
    clips = [f for f in sorted(web.glob("*.mp4"))] if web.is_dir() else []
    if not datas or not clips:
        raise ValueError("No built clip and measurements were found in that folder.")
    raw = json.loads(datas[0].read_text())
    anchors = raw.get("anchors") or {}
    n = int(raw.get("n") or 0)
    angle = raw.get("theta") or raw.get("ang") or []
    if not anchors or not n or len(angle) != n:
        raise ValueError("The measurements in that folder are not in a form this app understands.")
    series = {k: v for k, v in raw.items() if k not in ("theta", "ang") and isinstance(v, list) and len(v) == n and v and isinstance(v[0], (int, float))}
    series = {k: v for k, v in series.items() if max(v) - min(v) > 1e-6}                    # a measurement that never changes tells the student nothing
    data = {"w": raw["sw"], "h": raw["sh"], "fps": raw.get("fps", 24), "n": n, "angle": [round(float(a), 2) for a in angle],
            "anchors": {k: [[round(float(p[0]), 1), round(float(p[1]), 1)] for p in v] for k, v in anchors.items()},
            "measures": {k: [round(float(x), 3) for x in v] for k, v in series.items()}}
    dest = DIR / slug
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy(clips[0], dest / "clip.mp4")
    (dest / "data.json").write_text(json.dumps(data, separators=(",", ":")))
    pname = ""
    if poster and poster.exists():
        shutil.copy(poster, dest / "poster.jpg"); pname = "poster.jpg"
    for stale in list(dest.glob("*.html")) + list(dest.glob("*.webp")) + [dest / "film.mp4"]:        # the third-party page and film are not used: ours replaces them
        if stale.exists() and stale.name not in ("clip.mp4",):
            stale.unlink()
    for f in dest.glob("*.mp4"):
        if f.name != "clip.mp4":
            f.unlink()
    for f in dest.glob("*.json"):
        if f.name != "data.json":
            f.unlink()
    structures = [{"key": k, "label": _pretty(k), "note": "", "hidden": k in HELPERS} for k in anchors]
    chapters = [{"title": str(c.get("title", "")).strip(), "text": str(c.get("text", "")).strip(), "focus": ""} for c in (raw.get("chapters") or []) if c.get("title") or c.get("text")]
    measures = [{"key": k, "label": MEASURES.get(k, (k.replace("_", " ").capitalize(), "", 1))[0], "unit": MEASURES.get(k, ("", "", 1))[1], "decimals": MEASURES.get(k, ("", "", 1))[2]} for k in series]
    now = time.time()
    vals = (title, region, description, pname, source, "clip.mp4", "data.json", json.dumps(structures), json.dumps(chapters), json.dumps(measures), now)
    old = store.q("SELECT id FROM motion_items WHERE slug=?", (slug,))
    if old:                                                              # rebuilt: back to draft, it must be looked at again
        store.x("UPDATE motion_items SET title=?, region=?, description=?, poster=?, source=?, clip=?, data=?, structures=?, chapters=?, measures=?, page='', film='', status='draft', reviewed_by='', reviewed_at=0, updated=? WHERE id=?", (*vals, old[0]["id"]))
        return old[0]["id"]
    return store.x("INSERT INTO motion_items(slug,title,region,description,poster,source,clip,data,structures,chapters,measures,updated,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", (slug, *vals, now)).lastrowid


def update(mid: int, fields: dict) -> bool:
    if not store.q("SELECT 1 FROM motion_items WHERE id=?", (mid,)):
        return False
    for k in ("title", "region", "subject", "topic", "description", "review_note", "angle_label"):
        if fields.get(k) is not None:
            store.x(f"UPDATE motion_items SET {k}=?, updated=? WHERE id=?", (str(fields[k]).strip()[:2000], time.time(), mid))
    if isinstance(fields.get("structures"), list):
        clean = [{"key": str(s.get("key", ""))[:40], "label": str(s.get("label", "")).strip()[:80], "note": str(s.get("note", "")).strip()[:600], "hidden": bool(s.get("hidden"))} for s in fields["structures"] if s.get("key")]
        store.x("UPDATE motion_items SET structures=?, updated=? WHERE id=?", (json.dumps(clean), time.time(), mid))
    if isinstance(fields.get("chapters"), list):
        clean = [{"title": str(c.get("title", "")).strip()[:120], "text": str(c.get("text", "")).strip()[:700], "focus": str(c.get("focus", ""))[:40]} for c in fields["chapters"] if str(c.get("title", "")).strip() or str(c.get("text", "")).strip()]
        store.x("UPDATE motion_items SET chapters=?, updated=? WHERE id=?", (json.dumps(clean), time.time(), mid))
    if isinstance(fields.get("measures"), list):
        clean = [{"key": str(m.get("key", ""))[:40], "label": str(m.get("label", "")).strip()[:80], "unit": str(m.get("unit", "")).strip()[:16], "decimals": max(0, min(3, int(m.get("decimals", 1) or 0))), "hidden": bool(m.get("hidden"))} for m in fields["measures"] if m.get("key")]
        store.x("UPDATE motion_items SET measures=?, updated=? WHERE id=?", (json.dumps(clean), time.time(), mid))
    return True


def get(mid: int) -> dict | None:
    r = store.q("SELECT * FROM motion_items WHERE id=?", (mid,))
    return _row(r[0]) if r else None


def set_status(mid: int, status: str, reviewer: str = "") -> None:
    if not store.q("SELECT 1 FROM motion_items WHERE id=?", (mid,)):
        raise ValueError("No such item.")
    if status == "published":
        if len(reviewer.strip()) < 2:
            raise ValueError("Enter the name of the person who checked the anatomy in this film: an AI model drew it, so it is published only on a person's word.")
        store.x("UPDATE motion_items SET status='published', reviewed_by=?, reviewed_at=?, updated=? WHERE id=?", (reviewer.strip()[:80], time.time(), time.time(), mid))
    elif status == "draft":
        store.x("UPDATE motion_items SET status='draft', updated=? WHERE id=?", (time.time(), mid))
    else:
        raise ValueError("Unknown state.")


def remove(mid: int) -> bool:
    r = store.q("SELECT slug FROM motion_items WHERE id=?", (mid,))
    if not r:
        return False
    store.x("DELETE FROM motion_items WHERE id=?", (mid,))
    d = DIR / r[0]["slug"]
    if d.is_dir() and d.resolve().parent == DIR.resolve():
        shutil.rmtree(d)
    return True


# ------------------------------------------------------------------ made in the admin: upload a clip, tap the structures, the app follows them
# No outside tool and no script: ffmpeg reads the frames, and each tapped dot is followed from frame to frame by matching the small patch of
# picture around it (numpy). The joint angle is the angle at the pivot dot between the two bone dots, measured on every frame.
import subprocess

import numpy as np

if not any(r["name"] == "marks" for r in store.q("PRAGMA table_info(motion_items)")):
    store.x("ALTER TABLE motion_items ADD COLUMN marks TEXT DEFAULT ''")
FPS = 24
TRACK_W = 480                 # tracking runs on a smaller copy of each frame: faster, and steadier against film grain


def _probe(path: Path) -> tuple[int, int, float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,duration", "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=120).stdout.strip().split(",")
    return int(out[0]), int(out[1]), float(out[2]) if len(out) > 2 and out[2] not in ("", "N/A") else 0.0


def create_from_video(title: str, region: str, src: Path) -> int:
    """A new film from an uploaded clip. The clip is re-encoded (no sound, 24 frames a second, at most 1080 wide, 20 s) so every browser plays it and frames can be counted exactly."""
    title = title.strip() or "Untitled movement"
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48] or "film"
    if store.q("SELECT 1 FROM motion_items WHERE slug=?", (slug,)):
        slug = f"{slug}-{int(time.time()) % 100000}"
    dest = DIR / slug
    dest.mkdir(parents=True, exist_ok=True)
    clip = dest / "clip.mp4"
    r = subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-t", "20", "-an", "-map_metadata", "-1", "-vf", f"scale='min(1080,iw)':-2,fps={FPS}", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-g", "12", "-movflags", "+faststart", str(clip)],
                       capture_output=True, text=True, timeout=1800)
    if r.returncode or not clip.exists():
        shutil.rmtree(dest, ignore_errors=True)
        raise ValueError("This file could not be read as a video. Use an MP4 or MOV clip.")
    w, h, dur = _probe(clip)
    n = int(subprocess.run(["ffprobe", "-v", "error", "-count_frames", "-select_streams", "v:0", "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(clip)], capture_output=True, text=True, timeout=600).stdout.strip() or 0)
    if n < 12:
        shutil.rmtree(dest, ignore_errors=True)
        raise ValueError("The clip is too short. It needs at least half a second of movement.")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-frames:v", "1", "-q:v", "3", str(dest / "poster.jpg")], capture_output=True, timeout=120)
    (dest / "data.json").write_text(json.dumps({"w": w, "h": h, "fps": FPS, "n": n, "angle": [0.0] * n, "anchors": {}, "measures": {}}, separators=(",", ":")))
    now = time.time()
    return store.x("INSERT INTO motion_items(slug,title,region,poster,source,clip,data,structures,chapters,measures,updated,added) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                   (slug, title, region.strip(), "poster.jpg", "Clip uploaded in the admin", "clip.mp4", "data.json", "[]", "[]", "[]", now, now)).lastrowid


def frame_jpeg(mid: int, f: int) -> bytes:
    r = store.q("SELECT slug, clip FROM motion_items WHERE id=?", (mid,))
    if not r:
        raise ValueError("No such item.")
    clip = DIR / r[0]["slug"] / r[0]["clip"]
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", f"select=eq(n\\,{max(0, int(f))})", "-frames:v", "1", "-q:v", "3", "-f", "image2pipe", "-vcodec", "mjpeg", "-"], capture_output=True, timeout=120).stdout
    if not out:
        raise ValueError("That frame could not be read.")
    return out


def _gray_frames(clip: Path, w: int, h: int) -> np.ndarray:
    tw = TRACK_W
    th = int(round(h * tw / w / 2)) * 2
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(clip), "-vf", f"scale={tw}:{th},format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=1800).stdout
    n = len(raw) // (tw * th)
    return np.frombuffer(raw[:n * tw * th], dtype=np.uint8).reshape(n, th, tw).astype(np.float32)


def _follow(frames: np.ndarray, start: np.ndarray, f0: int, half: int = 11, reach: int = 13) -> tuple[np.ndarray, np.ndarray]:
    """Follow each dot through the clip, forwards and backwards from the frame it was tapped on.
    For every step the patch around the dot in the previous frame is searched for in the next one (smallest difference wins, refined below one pixel).
    Returns the positions [frame, dot, xy] and, per dot, how well the last match held (lower is steadier)."""
    n, H, W = frames.shape
    k = len(start)
    out = np.zeros((n, k, 2), dtype=np.float32)
    out[f0] = start
    worst = np.zeros(k, dtype=np.float32)
    from numpy.lib.stride_tricks import sliding_window_view
    for step in (1, -1):
        pos = start.astype(np.float32).copy()
        f = f0 + step
        while 0 <= f < n:
            prev, cur = frames[f - step], frames[f]
            for i in range(k):
                cx, cy = int(round(float(pos[i, 0]))), int(round(float(pos[i, 1])))
                if cx - half - reach < 0 or cy - half - reach < 0 or cx + half + reach >= W or cy + half + reach >= H:
                    continue                                              # at the edge of the picture: the dot stays where it was
                tpl = prev[cy - half:cy + half + 1, cx - half:cx + half + 1]
                tpl = tpl - tpl.mean()
                area = cur[cy - half - reach:cy + half + reach + 1, cx - half - reach:cx + half + reach + 1]
                win = sliding_window_view(area, (2 * half + 1, 2 * half + 1))
                win = win - win.mean(axis=(2, 3), keepdims=True)
                cost = ((win - tpl) ** 2).sum(axis=(2, 3))
                j = int(cost.argmin())
                dy, dx = divmod(j, cost.shape[1])
                sub = [0.0, 0.0]
                if 0 < dx < cost.shape[1] - 1:                             # fit a parabola through the best match and its neighbours for the fraction of a pixel
                    a, b, c = cost[dy, dx - 1], cost[dy, dx], cost[dy, dx + 1]
                    sub[0] = float(0.5 * (a - c) / (a - 2 * b + c)) if (a - 2 * b + c) > 1e-6 else 0.0
                if 0 < dy < cost.shape[0] - 1:
                    a, b, c = cost[dy - 1, dx], cost[dy, dx], cost[dy + 1, dx]
                    sub[1] = float(0.5 * (a - c) / (a - 2 * b + c)) if (a - 2 * b + c) > 1e-6 else 0.0
                pos[i, 0] = cx + (dx - reach) + max(-0.5, min(0.5, sub[0]))
                pos[i, 1] = cy + (dy - reach) + max(-0.5, min(0.5, sub[1]))
                worst[i] = max(worst[i], float(cost[dy, dx]) / tpl.size / (float(tpl.std()) ** 2 + 25.0))
            out[f] = pos
            f += step
    if n >= 5:                                                             # a light smoothing takes the jitter out without lagging the movement
        ker = np.array([1, 2, 3, 2, 1], dtype=np.float32) / 9
        pad = np.concatenate([out[:1].repeat(2, 0), out, out[-1:].repeat(2, 0)])
        out = sum(ker[j] * pad[j:j + n] for j in range(5))
    return out, worst


def track(mid: int, frame: int, points: list[dict], pivot: int, a: int, b: int, angle_label: str = "") -> dict:
    """The admin tapped structures on one frame and chose the joint (pivot dot, a dot on each bone). Follow every dot through the clip and measure the angle at the pivot on every frame."""
    r = store.q("SELECT * FROM motion_items WHERE id=?", (mid,))
    if not r:
        raise ValueError("No such item.")
    it = dict(r[0])
    pts = [p for p in points if str(p.get("label", "")).strip()]
    if len(pts) < 3:
        raise ValueError("Tap at least three structures and name them: the joint needs a pivot and one point on each bone.")
    if len({pivot, a, b}) < 3 or not all(0 <= i < len(pts) for i in (pivot, a, b)):
        raise ValueError("Choose three different dots for the joint: the pivot, and one on each bone.")
    dest = DIR / it["slug"]
    old = json.loads((dest / it["data"]).read_text())
    w, h = old["w"], old["h"]
    frames = _gray_frames(dest / it["clip"], w, h)
    n = len(frames)
    f0 = max(0, min(n - 1, int(frame)))
    sx, sy = frames.shape[2] / w, frames.shape[1] / h
    start = np.array([[float(p["x"]) * sx, float(p["y"]) * sy] for p in pts], dtype=np.float32)
    traj, worst = _follow(frames, start, f0)
    if f0 == 0 and n > 24 and float(np.abs(frames[-1] - frames[0]).mean()) < 7.0:
        # The clip ends in the pose it began in. A dot followed forwards wanders a little further every frame; the same dot followed
        # backwards from the last frame wanders the other way. Leaning on the forward track early and the backward one late cancels most of it.
        back, worst2 = _follow(frames, start, n - 1)
        wgt = (np.arange(n, dtype=np.float32) / (n - 1))[:, None, None]
        traj = (1 - wgt) * traj + wgt * back
        worst = np.minimum(worst, worst2)
    traj[..., 0] /= sx; traj[..., 1] /= sy
    va, vb = traj[:, a] - traj[:, pivot], traj[:, b] - traj[:, pivot]
    cosv = (va * vb).sum(1) / (np.linalg.norm(va, axis=1) * np.linalg.norm(vb, axis=1) + 1e-6)
    angle = np.degrees(np.arccos(np.clip(cosv, -1, 1)))
    keys, seen = [], set()
    for p in pts:
        k = re.sub(r"[^a-z0-9]+", "_", p["label"].lower()).strip("_")[:28] or "point"
        while k in seen:
            k += "_2"
        seen.add(k); keys.append(k)
    notes = {s["label"].lower(): s.get("note", "") for s in _j(it.get("structures") or "", [])}
    data = {"w": w, "h": h, "fps": old.get("fps", FPS), "n": n, "angle": [round(float(x), 2) for x in angle],
            "anchors": {k: [[round(float(x), 1), round(float(y), 1)] for x, y in traj[:, i]] for i, k in enumerate(keys)}, "measures": {}}
    (dest / "data.json").write_text(json.dumps(data, separators=(",", ":")))
    structures = [{"key": k, "label": p["label"].strip()[:80], "note": notes.get(p["label"].strip().lower(), ""), "hidden": False} for k, p in zip(keys, pts)]
    marks = {"frame": f0, "points": [{"label": p["label"].strip()[:80], "x": float(p["x"]), "y": float(p["y"])} for p in pts], "pivot": pivot, "a": a, "b": b}
    store.x("UPDATE motion_items SET structures=?, measures='[]', marks=?, angle_label=?, data='data.json', status='draft', reviewed_by='', reviewed_at=0, updated=? WHERE id=?",
            (json.dumps(structures), json.dumps(marks), angle_label.strip()[:60] or it.get("angle_label") or "Joint angle", time.time(), mid))
    unsure = [pts[i]["label"] for i in range(len(pts)) if worst[i] > 1.2]
    return {"frames": n, "angle_from": round(float(angle.min()), 1), "angle_to": round(float(angle.max()), 1), "unsure": unsure}
