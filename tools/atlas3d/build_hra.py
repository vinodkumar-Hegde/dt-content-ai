"""Prepare the Human Reference Atlas 3-D reference organs for the app.

Source: https://humanatlas.io/3d-reference-library (HuBMAP Human Reference Atlas), licence CC BY 4.0.
For every reference organ: compress the geometry (meshopt, lossless apart from quantisation), keep every named structure,
and for heavy models also write a lighter copy for phones and tablets. Nothing is invented: names and shapes are the source's.
Writes memory/atlas3d/models/*.glb and memory/atlas3d/catalog-hra.json (read by brain/atlas3d.py to seed the CMS).

    python3 tools/atlas3d/build_hra.py
"""
import json, re, struct, subprocess, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SRC = ROOT / "memory/atlas3d/src/hra"
OUT = ROOT / "memory/atlas3d/models"
OUT.mkdir(parents=True, exist_ok=True)
GT = str(Path(__file__).resolve().parent / "node_modules/.bin/gltf-transform")
KEEP = ["--join", "false", "--flatten", "false", "--instance", "false", "--palette", "false", "--texture-compress", "false"]
HEAVY = 150_000        # triangles above which a lighter copy is also written

# which body system a reference organ belongs to (for layers in the learner app)
SYSTEM = [("skin|adipose|mammary", "Skin and soft tissue"), ("heart|blood vasculature", "Heart and vessels"), ("lung|bronchus|trachea|larynx", "Respiratory system"),
          ("brain|spinal cord|eye", "Nervous system and eye"), ("mouth|tonsil|liver|pancreas|intestine|omentum|epiploic", "Digestive system"),
          ("kidney|renal pelvis|ureter|urinary bladder", "Urinary system"), ("uterus|ovary|fallopian|placenta|prostate", "Reproductive system"),
          ("spleen|thymus|lymph", "Lymphatic and immune"), ("pelvis|knee|intervertebral|sternum|manubrium", "Bones and joints")]


def read_json(glb: Path) -> dict:
    with glb.open("rb") as b:
        b.read(12)
        n, _ = struct.unpack("<I4s", b.read(8))
        return json.loads(b.read(n))


def label(node: str) -> str:
    s = re.sub(r"^(VH|Allen|SBU|NIH|[A-Za-z]{2,6})_[MF]_", "", node)      # "VH_M_left_cardiac_atrium" -> "left cardiac atrium"
    s = re.sub(r"[_\s]+", " ", s).strip()
    return s[:1].upper() + s[1:]


def parts_of(j: dict) -> list[dict]:
    nodes = j["nodes"]
    parent = {c: i for i, n in enumerate(nodes) for c in n.get("children", [])}
    out = []
    for i, n in enumerate(nodes):
        if "mesh" not in n or not n.get("name"):
            continue
        chain, p = [], parent.get(i)
        while p is not None:
            if nodes[p].get("name"):
                chain.append(label(nodes[p]["name"]))
            p = parent.get(p)
        tris = sum(j["accessors"][pr["indices"]]["count"] // 3 for pr in j["meshes"][n["mesh"]]["primitives"] if "indices" in pr)
        out.append({"node": n["name"], "label": label(n["name"]), "group": chain[0] if chain else "", "tris": tris})
    return out


def run(args: list[str]) -> None:
    r = subprocess.run(["node", GT, *args], capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(r.stderr[-400:] or r.stdout[-400:])


def one(o: dict) -> dict | None:
    src = SRC / o["object"]["file"].rsplit("/", 1)[-1]
    if not src.exists():
        return None
    sex = (o.get("sex") or "").lower()
    slug = "hra-" + re.sub(r"^3d-", "", src.stem)
    j = read_json(src)
    parts = parts_of(j)
    tris = sum(p["tris"] for p in parts)
    full = OUT / f"{slug}.glb"
    if not full.exists():
        run(["optimize", str(src), str(full), "--compress", "meshopt", "--simplify", "false", *KEEP])
    lite = None
    if tris > HEAVY:
        lite = OUT / f"{slug}.lite.glb"
        if not lite.exists():
            ratio = max(0.12, min(0.5, 120_000 / tris))
            run(["optimize", str(src), str(lite), "--compress", "meshopt", "--simplify", "true", "--simplify-ratio", f"{ratio:.3f}", "--simplify-error", "0.0008", *KEEP])
    lo, hi = [1e9] * 3, [-1e9] * 3
    for m in j.get("meshes", []):
        for pr in m["primitives"]:
            a = j["accessors"][pr["attributes"]["POSITION"]]
            for k in range(3):
                lo[k] = min(lo[k], a["min"][k]); hi[k] = max(hi[k], a["max"][k])
    name = o["label"]
    system = next((s for pat, s in SYSTEM if re.search(pat, name, re.I)), "Other")
    purl = o["@id"].split("#")[0]
    return {"slug": slug, "title": name[:1].upper() + name[1:] + (f" ({sex})" if sex else ""), "organ": name, "sex": sex, "system": system,
            "file": full.name, "bytes": full.stat().st_size, "lite": lite.name if lite else "", "lite_bytes": lite.stat().st_size if lite else 0,
            "tris": tris, "bbox": [[round(v, 4) for v in lo], [round(v, 4) for v in hi]], "units": "metre", "up": "Y",
            "source": "HuBMAP Human Reference Atlas", "source_url": purl, "license": "CC BY 4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "credit": "3D Reference Organ: " + name + (f", {sex}" if sex else "") + ". HuBMAP Human Reference Atlas (humanatlas.io), licensed under CC BY 4.0.",
            "ontology": o.get("representation_of", ""), "root_node": o["object"].get("file_subpath", ""), "parts": parts}


def main() -> None:
    organs = json.loads((SRC / "reference-organs.json").read_text())
    seen, todo = set(), []
    for o in organs:
        f = o["object"]["file"]
        if f not in seen:
            seen.add(f); todo.append(o)
    cat, failed = [], []
    with ThreadPoolExecutor(3) as ex:
        for o, res in zip(todo, ex.map(lambda o: _safe(o, failed), todo)):
            if res:
                cat.append(res)
                print(f"{res['slug']:54s} {res['tris']:>9,} tris  {res['bytes'] / 1e6:6.2f} MB" + (f"  lite {res['lite_bytes'] / 1e6:5.2f} MB" if res["lite"] else ""), flush=True)
    (ROOT / "memory/atlas3d/catalog-hra.json").write_text(json.dumps(cat, indent=1))
    print(f"DONE {len(cat)} models, {sum(len(c['parts']) for c in cat)} named structures, {sum(c['bytes'] for c in cat) / 1e6:.0f} MB full, failed: {failed}")


def _safe(o, failed):
    try:
        return one(o)
    except Exception as e:
        failed.append((o["object"]["file"].rsplit("/", 1)[-1], str(e)[:200]))
        return None


if __name__ == "__main__":
    main()
