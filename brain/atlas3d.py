"""The 3-D Anatomy Atlas, managed from the admin.

Every model and every named structure in it is a record: title, source and licence, where it belongs in the course
(subject / topic / subtopic), description, tissue material, and its review state. The learner app draws only from published
records, so publishing in the admin changes what students see with no change to the code.

Models come from two open sources, each with its own licence line that is shown wherever a model is shown:
  - HuBMAP Human Reference Atlas 3-D reference organs (CC BY 4.0): one male and one female body, organs in their true places;
  - BodyParts3D, (c) The Database Center for Life Science (CC BY 4.0): skeleton, muscles and regional sets.
The two bodies are different people measured in different coordinate systems, so they are kept as separate bodies and never mixed
in one scene: an organ from one placed on the skeleton of the other would be in the wrong place.

Names and shapes are the sources' own. Nothing here is generated.
"""
from __future__ import annotations

import json
import re
import shutil
import struct
import subprocess
import time
from pathlib import Path

from .config import MEMORY
from .memory import store

DIR = Path(MEMORY) / "atlas3d" / "models"
DIR.mkdir(parents=True, exist_ok=True)
ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools" / "atlas3d" / "node_modules" / ".bin"

store.x("""CREATE TABLE IF NOT EXISTS atlas_models(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, title TEXT, organ TEXT DEFAULT '', sex TEXT DEFAULT '', system TEXT DEFAULT '', collection TEXT DEFAULT 'custom',
  file TEXT, lite TEXT DEFAULT '', pending_file TEXT DEFAULT '', bytes INTEGER DEFAULT 0, tris INTEGER DEFAULT 0, bbox TEXT DEFAULT '', units TEXT DEFAULT 'metre', up TEXT DEFAULT 'Y',
  source TEXT DEFAULT '', source_url TEXT DEFAULT '', license TEXT DEFAULT '', license_url TEXT DEFAULT '', credit TEXT DEFAULT '', ontology TEXT DEFAULT '',
  subject TEXT DEFAULT 'Anatomy', topic TEXT DEFAULT '', subtopic TEXT DEFAULT '', description TEXT DEFAULT '', status TEXT DEFAULT 'draft', reviewed_by TEXT DEFAULT '', reviewed_at REAL DEFAULT 0,
  version INTEGER DEFAULT 1, sort INTEGER DEFAULT 0, added REAL, updated REAL)""")
store.x("""CREATE TABLE IF NOT EXISTS atlas_parts(id INTEGER PRIMARY KEY, model_id INTEGER, node TEXT, label TEXT, grp TEXT DEFAULT '', description TEXT DEFAULT '', material TEXT DEFAULT '', color TEXT DEFAULT '',
  opacity REAL DEFAULT 1, hidden INTEGER DEFAULT 0, synonyms TEXT DEFAULT '', tris INTEGER DEFAULT 0, sort INTEGER DEFAULT 0)""")
store.x("CREATE INDEX IF NOT EXISTS atlas_parts_model ON atlas_parts(model_id)")
if not any(r["name"] == "pending_parts" for r in store.q("PRAGMA table_info(atlas_models)")):
    store.x("ALTER TABLE atlas_models ADD COLUMN pending_parts TEXT DEFAULT ''")

COLLECTIONS = {
    "z-anatomy": {"title": "Complete body: skeleton, muscles, vessels, nerves, organs", "note": "One whole body, every system in place: bones, joints, muscles, vessels, nerves, organs and lymphatics.",
                  "credit": "Z-Anatomy - The open source atlas of anatomy - CC-BY-SA 4.0. BodyParts3D - The Database Center for Life Science - CC-BY-SA 2.1 Japan. Cranial Nerves and Foramina - by University of Dundee, CAHID - CC-BY 4.0."},
    "hra-male": {"title": "Human body, male", "note": "Organs, vessels and skin of one man, each in its true place.", "credit": "HuBMAP Human Reference Atlas 3D Reference Organs (humanatlas.io), CC BY 4.0."},
    "hra-female": {"title": "Human body, female", "note": "Organs, vessels and skin of one woman, each in its true place.", "credit": "HuBMAP Human Reference Atlas 3D Reference Organs (humanatlas.io), CC BY 4.0."},
    "custom": {"title": "Added by your teachers", "note": "", "credit": ""},
}

# Tissue materials: how a structure is lit (physically based). Colours are the usual atlas conventions; a part keeps the source's own colour unless a rule or a teacher says otherwise.
MATERIALS = {
    # roughness: how matt; specular: strength of the highlight; mottle: unevenness of colour; bump: fine relief (metres); freq: grain per metre; sss: light scattered through thin edges
    "bone":      {"label": "Bone",            "color": "#ddd0b3", "roughness": 0.82, "specular": 0.25, "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.16, "bump": 0.00016, "freq": 140, "sss": 0.06},
    "cartilage": {"label": "Cartilage",       "color": "#cfd9de", "roughness": 0.48, "specular": 0.55, "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.07, "bump": 0.00005, "freq": 90,  "sss": 0.34},
    "muscle":    {"label": "Muscle",          "color": "#8c2c30", "roughness": 0.62, "specular": 0.4,  "clearcoat": 0.0,  "sheen": 0.25, "mottle": 0.2,  "bump": 0.00016, "freq": 85,  "sss": 0.26},
    "tendon":    {"label": "Tendon/ligament", "color": "#ddd5c2", "roughness": 0.5,  "specular": 0.5,  "clearcoat": 0.0,  "sheen": 0.3,  "mottle": 0.1,  "bump": 0.0001,  "freq": 110, "sss": 0.2},
    "organ":     {"label": "Soft organ",      "color": "",        "roughness": 0.46, "specular": 0.55, "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.18, "bump": 0.00012, "freq": 70,  "sss": 0.3},
    "artery":    {"label": "Artery",          "color": "#a3242b", "roughness": 0.5,  "specular": 0.5,  "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.1,  "bump": 0.00005, "freq": 120, "sss": 0.2},
    "vein":      {"label": "Vein",            "color": "#3f5a94", "roughness": 0.52, "specular": 0.45, "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.12, "bump": 0.00005, "freq": 120, "sss": 0.22},
    "nerve":     {"label": "Nerve",           "color": "#d9c466", "roughness": 0.58, "specular": 0.4,  "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.1,  "bump": 0.00006, "freq": 130, "sss": 0.2},
    "brain":     {"label": "Brain tissue",    "color": "",        "roughness": 0.56, "specular": 0.45, "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.1,  "bump": 0.00008, "freq": 110, "sss": 0.34},
    "mucosa":    {"label": "Mucosa",          "color": "#cf8a80", "roughness": 0.36, "specular": 0.7,  "clearcoat": 0.12, "sheen": 0.0,  "mottle": 0.14, "bump": 0.00008, "freq": 100, "sss": 0.36},
    "skin":      {"label": "Skin",            "color": "#c69474", "roughness": 0.62, "specular": 0.4,  "clearcoat": 0.0,  "sheen": 0.35, "mottle": 0.1,  "bump": 0.00006, "freq": 520, "sss": 0.5,  "kind": 5},
    "fat":       {"label": "Fat",             "color": "#dcc272", "roughness": 0.52, "specular": 0.5,  "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.2,  "bump": 0.0003,  "freq": 60,  "sss": 0.38},
    "lymph":     {"label": "Lymphatic",       "color": "#9fae82", "roughness": 0.5,  "specular": 0.5,  "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.14, "bump": 0.0001,  "freq": 90,  "sss": 0.28},
    # organ-specific surfaces. "kind" picks the surface pattern drawn in the shader; the pattern is generic to the tissue (lobules, pial vessels, iris fibres),
    # never a specific vessel or landmark: those exist only where the source modelled them.
    "lung":      {"label": "Lung surface",    "color": "#c7a19d", "roughness": 0.6,  "specular": 0.4,  "clearcoat": 0.08, "sheen": 0.0,  "mottle": 0.16, "bump": 0.00022, "freq": 95,  "sss": 0.34, "kind": 1},
    "cortex":    {"label": "Brain surface",   "color": "#d7b0a4", "roughness": 0.42, "specular": 0.6,  "clearcoat": 0.3,  "sheen": 0.0,  "mottle": 0.1,  "bump": 0.00008, "freq": 110, "sss": 0.36, "kind": 2},
    "heart":     {"label": "Heart muscle",    "color": "#7c2227", "roughness": 0.5,  "specular": 0.55, "clearcoat": 0.18, "sheen": 0.2,  "mottle": 0.24, "bump": 0.00016, "freq": 120, "sss": 0.26, "kind": 0},
    "sclera":    {"label": "Sclera",          "color": "#efe8df", "roughness": 0.28, "specular": 0.8,  "clearcoat": 0.6,  "sheen": 0.0,  "mottle": 0.04, "bump": 0.00002, "freq": 160, "sss": 0.3,  "kind": 3},
    "iris":      {"label": "Iris",            "color": "#6a4526", "roughness": 0.5,  "specular": 0.5,  "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.06, "bump": 0.00004, "freq": 300, "sss": 0.1,  "kind": 4},
    "cornea":    {"label": "Cornea",          "color": "#ffffff", "roughness": 0.02, "specular": 1.0,  "clearcoat": 1.0,  "sheen": 0.0,  "mottle": 0.0,  "bump": 0.0,     "freq": 60,  "sss": 0.0,  "kind": 0, "transmission": 1.0, "ior": 1.376, "thickness": 0.0006},
    "lens":      {"label": "Lens of the eye", "color": "#f6efd6", "roughness": 0.05, "specular": 1.0,  "clearcoat": 0.6,  "sheen": 0.0,  "mottle": 0.0,  "bump": 0.0,     "freq": 60,  "sss": 0.0,  "kind": 0, "transmission": 0.92, "ior": 1.41, "thickness": 0.004},
    "film":      {"label": "Clear membrane",  "color": "#ffffff", "roughness": 0.06, "specular": 0.9,  "clearcoat": 0.4,  "sheen": 0.0,  "mottle": 0.0,  "bump": 0.0,     "freq": 60,  "sss": 0.0,  "kind": 0, "transmission": 1.0, "ior": 1.01, "thickness": 0.0},
    "humour":    {"label": "Eye fluid",       "color": "#f4f8fb", "roughness": 0.03, "specular": 0.6,  "clearcoat": 0.0,  "sheen": 0.0,  "mottle": 0.0,  "bump": 0.0,     "freq": 60,  "sss": 0.0,  "kind": 0, "transmission": 1.0, "ior": 1.336, "thickness": 0.002},
    "fluid":     {"label": "Fluid / space",   "color": "#a9c6e0", "roughness": 0.2,  "specular": 0.8,  "clearcoat": 0.3,  "sheen": 0.0,  "mottle": 0.03, "bump": 0.0,     "freq": 60,  "sss": 0.4},
}
_RULES = [(r"\b(artery|arteries|arterial|aorta|aortic arch|trunk of|carotid)\b", "artery"), (r"\b(vein|veins|venous|vena cava|sinus venosus)\b", "vein"), (r"\b(nerve|nerves|ganglion|plexus)\b", "nerve"),
          (r"\b(cartilage|disk|disc|meniscus|epiglottis)\b", "cartilage"), (r"\b(ligament|tendon|fascia|aponeurosis)\b", "tendon"),
          (r"\b(bone|vertebra|rib|skull|femur|tibia|fibula|humerus|radius|ulna|scapula|clavicle|sternum|manubrium|sacrum|coccyx|patella|mandible|maxilla|pelvis|ilium|ischium|pubis|phalanx|carpal|tarsal|metacarpal|metatarsal|calcaneus|talus|hyoid|atlas|axis)\b", "bone"),
          (r"\b(muscle|muscles|rectus|oblique|biceps|triceps|deltoid|gluteus|pectoralis|trapezius|latissimus|psoas|gastrocnemius|soleus|flexor|extensor|abductor|adductor|levator|sphincter|papillary)\b", "muscle"),
          (r"\b(ventricle of brain|lateral ventricle|third ventricle|fourth ventricle|aqueduct|chamber of|vitreous|aqueous)\b", "fluid"),
          (r"\b(skin|epidermis|dermis)\b", "skin"), (r"\b(adipose|fat)\b", "fat"), (r"\b(lymph node|lymphatic|lymph vessel)\b", "lymph"), (r"\b(mucosa|tongue|palate|gingiva|lip)\b", "mucosa")]


def real_material(label: str, organ: str = "", grp: str = "") -> str:
    """The organ-specific surface for a structure of the eye, lung, heart, brain or skin; empty for everything else."""
    low, org = label.lower(), f"{organ} {grp}".lower()
    if re.search(r"\b(artery|arteries|vein|veins|nerve|ligament|cartilage|muscle|bone|fat|gland|duct|canaliculus|sac)\b", low):
        return ""
    if re.search(r"\bcornea\b", low):
        return "cornea"
    if re.search(r"\blens\b", low) and "capsule" not in low:
        return "lens"
    if re.search(r"\b(vitreous|aqueous|anterior chamber|posterior chamber)\b", low):
        return "humour"
    if re.search(r"\biris\b", low):
        return "iris"
    if re.search(r"\b(sclera|fibrous layer of .*eyeball|anterior segment of eyeball|posterior segment of eyeball)\b", low):
        return "sclera"
    if re.search(r"\blung\b", low) and not re.search(r"bronch|trachea|pleura|hilum", low):
        return "lung"
    if re.search(r"\b(bronchopulmonary segment|lobe of .*lung)\b", low):
        return "lung"
    if re.search(r"\b(atrium|ventricle|auricle|myocardium|interventricular septum|apex of heart|wall of heart)\b", low) and not re.search(r"brain|lateral ventricle|third ventricle|fourth ventricle", low + org):
        return "heart"
    if re.search(r"\bheart\b", org) and re.search(r"\b(heart|cardiac chamber|papillary)\b", low):
        return "heart"
    if re.search(r"\bskin\b", low + " " + org):
        return "skin"
    if re.search(r"\bbrain\b", org) and not re.search(r"ventricle|aqueduct", low):
        return "cortex"
    if re.search(r"\b(gyrus|cerebell|lobule|vermis|flocculus|tonsil of cerebellum|pons|medulla oblongata|midbrain|peduncle)\b", low) and re.search(r"nervous|brain|cerebell", org):
        return "cortex"
    return ""


def material_for(label: str, organ: str = "") -> str:
    low, org = f"{label} ".lower(), organ.lower()
    if re.search(r"\bbrain\b", org) and not re.search(r"\b(ventricle|aqueduct|artery|vein)\b", low):
        return "brain"                                                  # every region of a brain model is brain tissue (a "caudate lobe" of the liver is not)
    for pat, m in _RULES:
        if re.search(pat, low):
            return m
    for pat, m in _RULES:
        if re.search(pat, org):
            return m
    return "organ"


# ------------------------------------------------------------------ reading a model file
def glb_json(path: Path) -> dict:
    with path.open("rb") as b:
        if b.read(4) != b"glTF":
            raise ValueError("This is not a GLB file.")
        b.read(8)
        n, _ = struct.unpack("<I4s", b.read(8))
        return json.loads(b.read(n))


def _pretty_v1(node: str) -> str:
    s = re.sub(r"^(VH|Allen|SBU|NIH|[A-Za-z]{2,6})_[MF]_", "", node)
    s = re.sub(r"[_\s]+", " ", s).strip()
    return s[:1].upper() + s[1:]


def pretty(node: str) -> str:
    """A structure's name as a student reads it, from the source's node name: "VH_M_renal_papilla_L_a" -> "Left renal papilla (a)". Only the form changes, never the name."""
    m = re.search(r"\.([lr])$", node)                                          # Z-Anatomy marks the side as ".l" / ".r"
    if m:
        rest = re.sub(r"\s+", " ", node[:m.start()]).strip()
        rest = rest[:1].lower() + rest[1:] if len(rest) > 1 and rest[1].islower() else rest
        return ("Left " if m.group(1) == "l" else "Right ") + rest
    if " " in node and "_" not in node:                                        # already a written name
        t = re.sub(r"\s+", " ", node).strip()
        return t[:1].upper() + t[1:]
    s = re.sub(r"FBXASC(\d{3})", lambda m: chr(int(m.group(1))), node)        # export artefact: FBXASC032 is a space
    s = re.sub(r"^(VH|Allen|SBU|NIH|[A-Za-z]{2,6})_[MF]_", "", s)
    s = re.sub(r"[_\s]+", " ", s).strip()
    s = re.sub(r"^(Allen|VH|SBU|NIH) ", "", s)
    m = re.search(r" ([a-z])$", s)                                            # a trailing letter numbers repeated structures
    idx = ""
    if m:
        idx, s = f" ({m.group(1)})", s[:m.start()]
    m = re.search(r"(?:^| )([LR])(?= |$)", s)
    if m:
        s = ("Left " if m.group(1) == "L" else "Right ") + (s[:m.start()] + s[m.end():]).strip()
    s = re.sub(r"\s+", " ", s).strip() + idx
    return s[:1].upper() + s[1:]


def relabel() -> int:
    """Names that nobody has edited follow the current naming rule (a name a teacher changed is left alone)."""
    n = 0
    for p in store.q("SELECT id, node, label FROM atlas_parts"):
        new = pretty(p["node"])
        if p["label"] == _pretty_v1(p["node"]) and new != p["label"]:
            store.x("UPDATE atlas_parts SET label=? WHERE id=?", (new, p["id"])); n += 1
    if n:
        store.x("UPDATE atlas_models SET updated=? WHERE id=(SELECT MIN(id) FROM atlas_models)", (time.time(),))
    return n


# Natural colour of each organ (the usual atlas conventions). The source files carry their own viewer's colours, many of them near black, so they are not used for organs.
ORGAN_COLORS = [(r"liver", "#7a2c26"), (r"kidney|renal", "#8a3a34"), (r"spleen", "#642a3c"), (r"heart", "#94262c"), (r"lung", "#dfa3a1"), (r"bronch|trachea", "#e3c9c2"), (r"larynx", "#d8c7b8"), (r"pancreas", "#dcae6e"),
                (r"small intestine", "#cf8a80"), (r"large intestine|colon", "#bd7c72"), (r"omentum|adipose|epiploic", "#e6cd78"), (r"mouth", "#d98f86"), (r"tonsil|lymph|thymus", "#b9c98f"), (r"brain", "#e3c2b3"), (r"spinal cord", "#ead9a6"),
                (r"eye", "#f1ece4"), (r"uterus|fallopian", "#cf7d78"), (r"ovary", "#e2b9a8"), (r"placenta", "#8e2f38"), (r"mammary", "#e6b8a8"), (r"prostate", "#c99b84"), (r"bladder", "#e0bf8c"), (r"ureter|pelvis of|renal pelvis", "#e2c9a0"),
                (r"skin", "#d6a587"), (r"pelvis|knee|sternum|manubrium", "#e8dfc8"), (r"intervertebral", "#cfdbe6"), (r"blood vasculature", "#a3242b"), (r"digestive|stomach", "#d9977e")]


def tint_for(organ: str) -> str:
    low = organ.lower()
    return next((c for pat, c in ORGAN_COLORS if re.search(pat, low)), "")


def scan(path: Path) -> dict:
    """The named structures inside a model file, its size and its triangle count: read from the file itself."""
    j = glb_json(path)
    nodes = j.get("nodes", [])
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    parts, lo, hi = [], [1e9] * 3, [-1e9] * 3
    for i, n in enumerate(nodes):
        if "mesh" not in n:
            continue
        name = n.get("name") or j["meshes"][n["mesh"]].get("name") or f"part {len(parts) + 1}"
        p, grp = parent.get(i), ""
        while p is not None and not grp:
            grp = pretty(nodes[p].get("name", "")) if nodes[p].get("name") else ""
            p = parent.get(p)
        tris = 0
        for pr in j["meshes"][n["mesh"]].get("primitives", []):
            if "indices" in pr:
                tris += j["accessors"][pr["indices"]]["count"] // 3
            a = j["accessors"][pr["attributes"]["POSITION"]]
            if "min" in a and "max" in a:
                for k in range(3):
                    lo[k] = min(lo[k], a["min"][k]); hi[k] = max(hi[k], a["max"][k])
        parts.append({"node": name, "label": pretty(name), "group": grp, "tris": tris})
    return {"parts": parts, "tris": sum(p["tris"] for p in parts), "bbox": [[round(v, 4) for v in lo], [round(v, 4) for v in hi]] if parts else []}


def _tool(name: str) -> str | None:
    p = TOOLS / name
    return str(p) if p.exists() and shutil.which("node") else None


def prepare(src: Path, dest: Path) -> None:
    """Make an uploaded model ready for the web: OBJ becomes GLB, geometry is compressed (names kept). If the tools are not installed the GLB is used as it is."""
    work = src
    if src.suffix.lower() == ".obj":
        tool = _tool("obj2gltf")
        if not tool:
            raise ValueError("OBJ files need the converter that is not installed here. Upload a GLB file instead.")
        work = dest.with_suffix(".raw.glb")
        r = subprocess.run(["node", tool, "-i", str(src), "-o", str(work), "-b"], capture_output=True, text=True, timeout=1800)
        if r.returncode or not work.exists():
            raise ValueError("The OBJ file could not be converted: " + (r.stderr or r.stdout)[-200:])
    gt = _tool("gltf-transform")
    if gt:
        r = subprocess.run(["node", gt, "optimize", str(work), str(dest), "--compress", "meshopt", "--simplify", "false", "--join", "false", "--flatten", "false", "--instance", "false", "--palette", "false", "--texture-compress", "false"],
                           capture_output=True, text=True, timeout=3600)
        if r.returncode or not dest.exists():
            shutil.copy(work, dest)
    else:
        shutil.copy(work, dest)
    if work != src and work.exists():
        work.unlink()


# ------------------------------------------------------------------ records
def _add_parts(model_id: int, parts: list[dict], organ: str, keep: dict | None = None) -> None:
    keep = keep or {}
    for i, p in enumerate(parts):
        old = keep.get(p["node"])
        if old:                                                          # the same structure in a replaced file keeps what a teacher wrote about it
            store.x("INSERT INTO atlas_parts(model_id,node,label,grp,description,material,color,opacity,hidden,synonyms,tris,sort) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (model_id, p["node"], old["label"], p.get("group", ""), old["description"], old["material"], old["color"], old["opacity"], old["hidden"], old["synonyms"], p.get("tris", 0), i))
        else:
            store.x("INSERT INTO atlas_parts(model_id,node,label,grp,material,tris,sort) VALUES(?,?,?,?,?,?,?)", (model_id, p["node"], p["label"], p.get("group", ""), material_for(p["label"], organ), p.get("tris", 0), i))


_ZMAT = [(r"(?i)^bone|^suture", "bone"), (r"(?i)^teeth", "bone"), (r"(?i)cartilage", "cartilage"), (r"(?i)ligament|tendon|fascia|capsule|bursa|retinacul|aponeur|membrane", "tendon"),
         (r"(?i)^pulmonary artery|^vein|venous|sinus", "vein"), (r"(?i)artery|arteri|heart", "artery"), (r"(?i)^nerve", "nerve"), (r"(?i)lymph", "lymph"), (r"(?i)^fat", "fat"),
         (r"(?i)lcr|cornea|^eye$|ductus", "fluid"), (r"(?i)brain|nucleus|lobe|cerebell|white matter|iris", "brain"), (r"(?i)mucosa|intestine|peritoneum", "mucosa"), (r"(?i)gland|organ|lung|bronchi|gallbladder", "organ")]
_ZCOLOR = [(r"(?i)liver", "#7a2c26"), (r"(?i)spleen", "#642a3c"), (r"(?i)kidney", "#8a3a34"), (r"(?i)lung", "#d49a98"), (r"(?i)bronch|trachea", "#dcc3bb"), (r"(?i)gallbladder|bile duct", "#5f7a3c"), (r"(?i)pancrea", "#d6a769"),
           (r"(?i)stomach|oesophagus|duodenum|jejunum|ileum", "#cf8a80"), (r"(?i)colon|caecum|appendix|rectum", "#bd7c72"), (r"(?i)omentum|mesocolon|meso-", "#dcc272"), (r"(?i)thyroid|parathyroid", "#a8433a"),
           (r"(?i)suprarenal", "#c9a15c"), (r"(?i)urinary bladder|ureter|renal pelvis|urethra", "#dcbb88"), (r"(?i)prostate|seminal|testis|epididymis|deferens|ejaculatory", "#c9a08c"), (r"(?i)parotid|sublingual|submandibular|lacrimal gland", "#d6a58a"),
           (r"(?i)thymus", "#d8b89a"), (r"(?i)tongue|palate|gingiva|pharynx|uvula", "#c9756f"), (r"(?i)pleura", "#e3c6c0"), (r"(?i)sclera", "#f0ece4"), (r"(?i)hypophysis|pineal", "#d9a79a"), (r"(?i)teeth|tooth", "#efe9dc")]


def _zmat(group: str, key: str, name: str) -> str:
    if key == "muscular" and not re.search(r"(?i)fascia|ligament|tendon|cartilage|bursa|retinacul|aponeur|membrane", group + " " + name):
        return "muscle"                                                 # in the muscle file every other group is a muscle group (named by its action)
    if key == "skeletal" and not re.search(r"(?i)cartilage", group):
        return "bone"
    if key == "lymphatic" and re.search(r"(?i)lymph|node|duct|trunk", group + " " + name):
        return "lymph"
    for pat, m in _ZMAT:
        if re.search(pat, group):
            return m
    return "organ"


def _seed_zanatomy() -> int:
    """The Z-Anatomy body: one model per system, all in one coordinate system. Structures whose source model does not allow commercial use arrive hidden, with the reason written on them."""
    cat = Path(MEMORY) / "atlas3d" / "catalog-zanatomy.json"
    if not cat.exists():
        return 0
    added = 0
    for i, m in enumerate(json.loads(cat.read_text())):
        if store.q("SELECT 1 FROM atlas_models WHERE slug=?", (m["slug"],)) or not (DIR / m["file"]).exists():
            continue
        now = time.time()
        mid = store.x("""INSERT INTO atlas_models(slug,title,organ,system,collection,file,bytes,tris,units,up,source,source_url,license,license_url,credit,topic,description,status,sort,added,updated)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (m["slug"], m["title"], m["key"] + " system", "Systems", "z-anatomy", m["file"], m["bytes"], m["tris"], "metre", "Y", "Z-Anatomy", "https://www.z-anatomy.com/", "CC BY-SA 4.0",
                       "https://creativecommons.org/licenses/by-sa/4.0/", COLLECTIONS["z-anatomy"]["credit"], m["title"], m["note"], "published", i, now, now)).lastrowid
        for k, p in enumerate(m["parts"]):
            if p["held"]:
                continue                                                # cut out of the file by the build: nothing to show, nothing to hide
            label = pretty(p["node"])
            mat = _zmat(p["group"], m["key"], p["node"])
            color = next((c for pat, c in _ZCOLOR if re.search(pat, p["node"])), "") if mat in ("organ", "mucosa", "fluid", "bone") and m["key"] in ("visceral", "nervous", "skeletal", "lymphatic") else ""
            if mat == "bone" and not re.search(r"(?i)teeth|tooth", p["node"] + p["group"]):
                color = ""
            store.x("INSERT INTO atlas_parts(model_id,node,label,grp,description,material,color,hidden,tris,sort) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (mid, p["node"], label, p["group"], ("Held back, not shown to students: " + p["held"] + ".") if p["held"] else "", mat, color, 1 if p["held"] else 0, p["tris"], k))
        added += 1
    return added


def seed() -> dict:
    """Bring in the prepared open models that are not yet listed. They arrive published, marked as coming from their curated source and not yet reviewed by faculty."""
    added = _seed_zanatomy()
    cat = Path(MEMORY) / "atlas3d" / "catalog-hra.json"
    if cat.exists():
        for m in json.loads(cat.read_text()):
            if store.q("SELECT 1 FROM atlas_models WHERE slug=?", (m["slug"],)) or not (DIR / m["file"]).exists():
                continue
            coll = "hra-female" if m["sex"] == "female" else "hra-male"
            now = time.time()
            mid = store.x("""INSERT INTO atlas_models(slug,title,organ,sex,system,collection,file,lite,bytes,tris,bbox,units,up,source,source_url,license,license_url,credit,ontology,topic,status,added,updated)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (m["slug"], m["organ"][:1].upper() + m["organ"][1:], m["organ"], m["sex"], m["system"], coll, m["file"], m.get("lite", ""), m["bytes"], m["tris"], json.dumps(m["bbox"]), "metre", "Y",
                           m["source"], m["source_url"], m["license"], m["license_url"], m["credit"], m.get("ontology", ""), m["system"], "published", now, now)).lastrowid
            _add_parts(mid, m["parts"], m["organ"])
            added += 1
    for r in store.q("SELECT id FROM atlas_models WHERE collection='bp3d'"):      # the older simplified regional models are retired: records and files go
        remove(r["id"])
    if not store.kv_get("atlas3d_matfix_1"):                           # one-time: tissue rules were corrected before anyone edited a material
        for p in store.q("SELECT p.id, p.label, m.organ FROM atlas_parts p JOIN atlas_models m ON m.id=p.model_id WHERE p.material IN ('brain','lymph')"):
            store.x("UPDATE atlas_parts SET material=? WHERE id=?", (material_for(p["label"], p["organ"]), p["id"]))
        store.kv_set("atlas3d_matfix_1", True)
    if not store.kv_get("atlas3d_fascia_1"):                           # sheets that wrap whole regions (fasciae, pleura) start switched off, as in Z-Anatomy; a student can switch them on
        store.x("""UPDATE atlas_parts SET hidden=2 WHERE hidden=0 AND model_id IN (SELECT id FROM atlas_models WHERE collection='z-anatomy')
                   AND (grp='Fascia' OR lower(label) LIKE '%fascia%' OR label='Pleura' OR lower(label) LIKE '%bursa%')""")
        store.kv_set("atlas3d_fascia_1", True)
        store.x("UPDATE atlas_models SET updated=? WHERE collection='z-anatomy'", (time.time(),))
    if not store.kv_get("atlas3d_unnamed_1"):                          # structures the source left unnamed ("????") cannot be taught: not shown
        store.x("UPDATE atlas_parts SET hidden=1, description='Not shown: the source gives this structure no name.' WHERE label GLOB '[?]*' AND hidden!=1")
        store.kv_set("atlas3d_unnamed_1", True)
    if not store.kv_get("atlas3d_real_1"):                             # one-time: eye, lung, heart, brain and skin get their own surfaces
        n = 0
        for p in store.q("SELECT p.id, p.label, p.grp, m.organ FROM atlas_parts p JOIN atlas_models m ON m.id=p.model_id"):
            mat = real_material(p["label"], p["organ"], p["grp"])
            if mat:
                store.x("UPDATE atlas_parts SET material=?, color='' WHERE id=?", (mat, p["id"])); n += 1
        store.kv_set("atlas3d_real_1", n)
        store.x("UPDATE atlas_models SET updated=?", (time.time(),))
    if not store.kv_get("atlas3d_eye_1"):                              # one-time: the remaining parts of the eye get their true colours
        fixes = [(r"\bpupil\b", "organ", "#060505"), (r"bulbar conjunctiva", "humour", ""), (r"palpebral conjunctiva", "mucosa", ""), (r"\b(retina|macula|fovea|ora serrata)\b", "organ", "#b4543a"),
                 (r"choroid", "organ", "#3b2319"), (r"optic disc", "organ", "#e6c6a4"), (r"corneo ?scleral", "sclera", ""), (r"ciliary (body|processes)", "organ", "#5b3b2b"), (r"trabecular|schlemm", "organ", "#cdb9a8")]
        for p in store.q("SELECT p.id, p.label FROM atlas_parts p JOIN atlas_models m ON m.id=p.model_id WHERE lower(m.organ) LIKE '%eye%' OR lower(m.organ) LIKE '%nervous%' OR lower(m.organ) LIKE '%orbit%'"):
            for pat, mat, col in fixes:
                if re.search(pat, p["label"].lower()):
                    store.x("UPDATE atlas_parts SET material=?, color=? WHERE id=?", (mat, col, p["id"])); break
        store.kv_set("atlas3d_eye_1", True)
        store.x("UPDATE atlas_models SET updated=?", (time.time(),))
    if not store.kv_get("atlas3d_eye_2"):                              # the eyelid lining covers the front of the eyeball: it starts switched off so the cornea and iris are seen
        store.x("UPDATE atlas_parts SET hidden=2 WHERE hidden=0 AND lower(label) LIKE '%palpebral conjunctiva%'")
        store.kv_set("atlas3d_eye_2", True)
        store.x("UPDATE atlas_models SET updated=?", (time.time(),))
    if not store.kv_get("atlas3d_eye_3"):                              # the conjunctiva over the white of the eye is a clear film, not a lens
        store.x("UPDATE atlas_parts SET material='film' WHERE lower(label) LIKE '%bulbar conjunctiva%'")
        store.kv_set("atlas3d_eye_3", True)
        store.x("UPDATE atlas_models SET updated=?", (time.time(),))
    return {"added": added, "renamed": relabel()}


def _model(r, with_parts: bool = True, preview: bool = False) -> dict:
    d = dict(r)
    d["bbox"] = json.loads(d["bbox"]) if d.get("bbox") else []
    use = d["pending_file"] if preview and d.get("pending_file") else d["file"]
    d["url"] = f"/anatomy3d/{use}?v={d['version']}{'p' if use != d['file'] else ''}"
    d["lite_url"] = f"/anatomy3d/{d['lite']}?v={d['version']}" if d.get("lite") and use == d["file"] else ""
    d["tint"] = tint_for(d.get("organ") or d.get("title") or "")
    if with_parts:
        d["parts"] = [dict(p) for p in store.q("SELECT id, node, label, grp, description, material, color, opacity, hidden, synonyms, tris FROM atlas_parts WHERE model_id=? ORDER BY sort, id", (d["id"],))]
        if preview and d.get("pending_file") and d.get("pending_parts"):       # the waiting file is previewed with the structures it will have once published
            old = {p["node"]: p for p in d["parts"]}
            d["parts"] = [{**old[p["node"]], "grp": p.get("group", "")} if p["node"] in old else
                          {"id": 0, "node": p["node"], "label": p["label"], "grp": p.get("group", ""), "description": "", "material": material_for(p["label"], d.get("organ", "")), "color": "", "opacity": 1, "hidden": 0, "synonyms": "", "tris": p.get("tris", 0)}
                          for p in json.loads(d["pending_parts"])]
    d.pop("pending_parts", None)
    return d


FEATURED = [{"slug": "hra-vh-m-heart", "label": "Heart"}, {"slug": "hra-allen-m-brain", "label": "Brain"}, {"slug": "za-skeletal", "label": "Skeleton"}, {"slug": "hra-vh-m-skin", "label": "Skin"}]


def learner() -> dict:
    """Everything the learner app needs to draw the atlas: only what is published."""
    rows = store.q("SELECT * FROM atlas_models WHERE status='published' ORDER BY collection, system, sort, title")
    out = []
    for key, c in COLLECTIONS.items():
        ms = [_model(r) for r in rows if r["collection"] == key]
        if not ms:
            continue
        systems: dict[str, list] = {}
        for m in ms:
            keep = ("id", "slug", "title", "organ", "sex", "system", "url", "lite_url", "bytes", "tris", "bbox", "units", "up", "tint", "credit", "license", "source", "source_url", "description", "subject", "topic", "subtopic", "reviewed_by", "parts")
            systems.setdefault(m["system"] or "Other", []).append({k: m[k] for k in keep})
        out.append({"key": key, "title": c["title"], "note": c["note"], "credit": c["credit"] or "; ".join(sorted({m["credit"] for m in ms if m["credit"]})),
                    "systems": [{"name": s, "models": v} for s, v in systems.items()]})
    live = {m["slug"] for c in out for sy in c["systems"] for m in sy["models"]}
    featured = [f for f in (store.kv_get("atlas3d_featured") or FEATURED) if f["slug"] in live]
    return {"collections": out, "materials": MATERIALS, "featured": featured}


def admin_list() -> dict:
    rows = store.q("SELECT m.*, (SELECT COUNT(*) FROM atlas_parts p WHERE p.model_id=m.id) n_parts FROM atlas_models m ORDER BY collection, system, sort, title")
    return {"models": [_model(r, with_parts=False) for r in rows], "collections": {k: v["title"] for k, v in COLLECTIONS.items()}, "materials": MATERIALS,
            "tools": {"compress": bool(_tool("gltf-transform")), "obj": bool(_tool("obj2gltf"))}}


def get(mid: int, preview: bool = True) -> dict | None:
    r = store.q("SELECT * FROM atlas_models WHERE id=?", (mid,))
    return _model(r[0], preview=preview) if r else None


EDITABLE = ("title", "organ", "sex", "system", "collection", "subject", "topic", "subtopic", "description", "credit", "source", "source_url", "license", "license_url", "sort")


def update(mid: int, fields: dict) -> bool:
    if not store.q("SELECT 1 FROM atlas_models WHERE id=?", (mid,)):
        return False
    for k, v in fields.items():
        if k in EDITABLE and v is not None:
            if k == "collection" and v not in COLLECTIONS:
                continue
            store.x(f"UPDATE atlas_models SET {k}=?, updated=? WHERE id=?", (int(v) if k == "sort" else str(v).strip()[:2000], time.time(), mid))
    return True


def set_status(mid: int, status: str, reviewer: str = "") -> None:
    """draft -> review -> published. Publishing needs the name of the person who checked the model; a waiting replacement file goes live at that moment."""
    r = store.q("SELECT * FROM atlas_models WHERE id=?", (mid,))
    if not r:
        raise ValueError("No such model.")
    if status not in ("draft", "review", "published"):
        raise ValueError("Unknown state.")
    if status == "published":
        if len(reviewer.strip()) < 2:
            raise ValueError("Enter the name of the person who checked this model: it is recorded with the publication.")
        m = r[0]
        if m["pending_file"]:                                           # the waiting file and its structures go live together
            old, lite = DIR / m["file"], DIR / m["lite"] if m["lite"] else None
            parts = json.loads(m["pending_parts"] or "[]")
            keep = {p["node"]: dict(p) for p in store.q("SELECT * FROM atlas_parts WHERE model_id=?", (mid,))}
            store.x("DELETE FROM atlas_parts WHERE model_id=?", (mid,))
            _add_parts(mid, parts, m["organ"], keep)
            info_tris = sum(p.get("tris", 0) for p in parts)
            store.x("UPDATE atlas_models SET file=?, pending_file='', pending_parts='', lite='', version=version+1, bytes=?, tris=? WHERE id=?", (m["pending_file"], (DIR / m["pending_file"]).stat().st_size, info_tris, mid))
            for f in (old, lite):
                if f and f.exists() and f.name != m["pending_file"]:
                    f.unlink()
        store.x("UPDATE atlas_models SET status='published', reviewed_by=?, reviewed_at=?, updated=? WHERE id=?", (reviewer.strip()[:80], time.time(), time.time(), mid))
    else:
        store.x("UPDATE atlas_models SET status=?, updated=? WHERE id=?", (status, time.time(), mid))


def set_part(pid: int, fields: dict) -> bool:
    if not store.q("SELECT 1 FROM atlas_parts WHERE id=?", (pid,)):
        return False
    for k, v in fields.items():
        if v is None:
            continue
        if k in ("label", "description", "synonyms", "grp"):
            store.x(f"UPDATE atlas_parts SET {k}=? WHERE id=?", (str(v).strip()[:1500], pid))
        elif k == "material" and (v == "" or v in MATERIALS):
            store.x("UPDATE atlas_parts SET material=? WHERE id=?", (v, pid))
        elif k == "color" and (v == "" or re.fullmatch(r"#[0-9a-fA-F]{6}", str(v))):
            store.x("UPDATE atlas_parts SET color=? WHERE id=?", (v, pid))
        elif k == "opacity":
            store.x("UPDATE atlas_parts SET opacity=? WHERE id=?", (min(1.0, max(0.05, float(v))), pid))
        elif k == "hidden":                                              # 0 shown, 1 never shown to students, 2 starts switched off (students can switch it on)
            store.x("UPDATE atlas_parts SET hidden=? WHERE id=?", (int(v) if v in (0, 1, 2) and not isinstance(v, bool) else (1 if v else 0), pid))
    return True


def add_upload(tmp: Path, original: str, subject: str = "Anatomy") -> int:
    """A teacher's own model. It arrives as a draft: nothing reaches students until it is reviewed and published."""
    stem = re.sub(r"[^a-z0-9]+", "-", Path(original).stem.lower()).strip("-")[:50] or "model"
    slug = f"custom-{stem}-{int(time.time())}"
    dest = DIR / f"{slug}.glb"
    prepare(tmp, dest)
    info = scan(dest)
    if not info["parts"]:
        dest.unlink(missing_ok=True)
        raise ValueError("No 3-D structures were found in this file.")
    now = time.time()
    title = re.sub(r"[_\-]+", " ", Path(original).stem).strip().capitalize()
    mid = store.x("INSERT INTO atlas_models(slug,title,organ,collection,file,bytes,tris,bbox,source,subject,status,added,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (slug, title, title.lower(), "custom", dest.name, dest.stat().st_size, info["tris"], json.dumps(info["bbox"]), "uploaded", subject, "draft", now, now)).lastrowid
    _add_parts(mid, info["parts"], title)
    return mid


def replace_file(mid: int, tmp: Path, original: str) -> dict:
    """A new file for an existing model. Students keep seeing the current one until the replacement is reviewed and published; labels and notes carry over to structures with the same name."""
    r = store.q("SELECT * FROM atlas_models WHERE id=?", (mid,))
    if not r:
        raise ValueError("No such model.")
    m = r[0]
    dest = DIR / f"{m['slug']}.v{m['version'] + 1}.{int(time.time())}.glb"
    prepare(tmp, dest)
    info = scan(dest)
    if not info["parts"]:
        dest.unlink(missing_ok=True)
        raise ValueError("No 3-D structures were found in this file.")
    if m["pending_file"] and (DIR / m["pending_file"]).exists():
        (DIR / m["pending_file"]).unlink()
    have = {p["node"] for p in store.q("SELECT node FROM atlas_parts WHERE model_id=?", (mid,))}
    new = {p["node"] for p in info["parts"]}
    # a published model stays published with its current file and structures; the new file waits beside it. Anything else goes to review.
    store.x("UPDATE atlas_models SET pending_file=?, pending_parts=?, status=CASE WHEN status='published' THEN 'published' ELSE 'review' END, updated=? WHERE id=?", (dest.name, json.dumps(info["parts"]), time.time(), mid))
    return {"kept": len(have & new), "new": len(new - have), "gone": len(have - new)}


def remove(mid: int) -> bool:
    r = store.q("SELECT file, lite, pending_file FROM atlas_models WHERE id=?", (mid,))
    if not r:
        return False
    store.x("DELETE FROM atlas_parts WHERE model_id=?", (mid,)); store.x("DELETE FROM atlas_models WHERE id=?", (mid,))
    for f in (r[0]["file"], r[0]["lite"], r[0]["pending_file"]):
        p = DIR / Path(f).name if f else None
        if p and p.exists() and p.resolve().is_relative_to(DIR.resolve()):
            p.unlink()
    return True


# ------------------------------------------------------------------ the tutor: which structure does a question name?
_SKIP = {"right", "left", "of", "the", "and", "part", "region", "structure", "organ", "wall", "body"}
_index: tuple[float, list] | None = None


def _terms() -> list:
    """(words, model slug, node, label, collection) for every published structure, plus each organ as a whole. Rebuilt when the atlas changes."""
    global _index
    stamp = store.q("SELECT COALESCE(MAX(updated),0) u, COUNT(*) n FROM atlas_models")[0]
    key = stamp["u"] + stamp["n"]
    if _index and _index[0] == key:
        return _index[1]
    out = []
    for m in store.q("SELECT id, slug, title, organ, collection FROM atlas_models WHERE status='published'"):
        ow = [w for w in re.findall(r"[a-z]+", m["organ"].lower()) if w not in _SKIP]
        if ow:
            out.append((ow, m["slug"], "", m["title"], m["collection"]))
        for p in store.q("SELECT node, label, synonyms FROM atlas_parts WHERE model_id=? AND hidden!=1", (m["id"],)):
            for name in [p["label"], *[s for s in (p["synonyms"] or "").split(",") if s.strip()]]:
                ws = [w for w in re.findall(r"[a-z]+", name.lower()) if w not in _SKIP]
                if ws:
                    out.append((ws, m["slug"], p["node"], p["label"], m["collection"]))
    _index = (key, out)
    return out


def find(question: str, limit: int = 3) -> list[dict]:
    """Structures of the published atlas that a question names (every real word of the structure's name is in the question; the most specific name wins).
    The learner is taken to that body with the structure picked out."""
    want = set(re.findall(r"[a-z]+", question.lower()))
    want |= {w[:-1] for w in want if len(w) > 3 and w.endswith("s")} | {w + "s" for w in want}
    female = bool(want & {"female", "woman", "women", "uterus", "ovary", "ovaries", "fallopian", "placenta", "mammary", "breast", "pregnancy", "pregnant"})
    hits, seen = [], set()
    asked_side = {"left", "right"} & want
    for words, slug, node, label, coll in _terms():
        core = [w for w in words if w != "cardiac"] or words            # "left cardiac ventricle" is what students call the left ventricle
        if not (all(w in want for w in words) or all(w in want for w in core)):
            continue
        side = {"left", "right"} & set(re.findall(r"[a-z]+", label.lower()))
        if asked_side and side and not (asked_side & side):             # asked about the left one: the right one is not an answer
            continue
        if (coll == "hra-male" and female) or (coll == "hra-female" and not female):     # one body at a time: the female body when the question is about female anatomy
            continue
        k = (" ".join(words), "body" if coll in ("z-anatomy", "bp3d") else coll.split("-")[0])
        if k in seen:
            continue
        seen.add(k)
        hits.append((len(words) + (0.5 if node else 0) + (0.3 if side and asked_side else 0) + (0.2 if coll == "z-anatomy" else 0.1 if coll.startswith("hra") else 0), {"model": slug, "node": node, "label": label, "collection": coll}))
    hits.sort(key=lambda h: -h[0])
    if not hits:
        # Nothing is named in full. A structure may be split into parts in the atlas ("acromial part of deltoid muscle" for "deltoid"):
        # take the structures that contain every distinctive word of the question (a word few structures share), shortest name first.
        terms = _terms()
        df: dict[str, int] = {}
        for words, *_ in terms:
            for w in set(words):
                df[w] = df.get(w, 0) + 1
        asked = {w for w in re.findall(r"[a-z]+", question.lower()) if len(w) > 3}          # the words as asked (no added plurals)
        key = [w for w in asked if 0 < df.get(w, 0) <= 80]
        if key:
            rare = min(key, key=lambda w: df[w])                           # the most distinctive word must be in the structure's name
            cands = []
            for words, slug, node, label, coll in terms:
                if not node or rare not in words or (coll == "hra-male" and female) or (coll == "hra-female" and not female) or re.search(r"(?i)fascia|bursa", label):
                    continue
                side = {"left", "right"} & set(re.findall(r"[a-z]+", label.lower()))
                if asked_side and side and not (asked_side & side):
                    continue
                cands.append((-sum(1 for w in asked if w in words), len(words), 0 if coll == "z-anatomy" else 1, {"model": slug, "node": node, "label": label, "collection": coll}))
            cands.sort(key=lambda c: c[:3])
            if cands:
                return [cands[0][3]]
    return [h for _, h in hits[:limit]]
