"""Prepare the Z-Anatomy body for the app.

Source: Z-Anatomy, the open source atlas of anatomy (https://www.z-anatomy.com/), a reworking of BodyParts3D.
The seven system files used here are the GLB exports of the Z-Anatomy Blender file published in
https://github.com/nqwrc/3d-anatomy (public/models, with the upstream License.txt beside them).

Licences (from the upstream License.txt, kept in memory/atlas3d/src/zanatomy/):
  - Z-Anatomy: CC BY-SA 4.0;  BodyParts3D: CC BY-SA 2.1 Japan  -> attribution + share-alike, commercial use allowed;
  - "Cranial Nerves and Foramina", University of Dundee, CAHID: CC BY 4.0;
  - "Anatomy of the Inner Ear", University of Dundee: CC BY-NC-SA 4.0   -> NOT for commercial use;
  - "Kidney", lissiecowley: CC BY-NC 4.0                                 -> NOT for commercial use;
  - "Brainder" and "White matter", University of Washington: no licence stated.
Structures that come from the last three are marked `held` here: they are imported hidden, so a commercial product does not show them
unless its owner decides otherwise. Everything else keeps the source's name and shape.

This script only re-compresses (Draco -> meshopt) and lists what is inside. Writes memory/atlas3d/models/za-*.glb and catalog-zanatomy.json.

    python3 tools/atlas3d/build_zanatomy.py
"""
import json, re, struct, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SRC = ROOT / "memory/atlas3d/src/zanatomy"
OUT = ROOT / "memory/atlas3d/models"
GT = str(Path(__file__).resolve().parent / "node_modules/.bin/gltf-transform")
SYSTEMS = [("skeletal", "Skeleton", "Bones and teeth"), ("joints", "Joints and ligaments", "Joints and ligaments"), ("muscular", "Muscles", "Muscles, tendons and fasciae"),
           ("cardiovascular", "Heart and vessels", "Heart, arteries and veins"), ("nervous", "Nervous system and sense organs", "Brain, spinal cord, nerves, eye"),
           ("visceral", "Organs", "Digestive, respiratory, urinary, genital and endocrine organs"), ("lymphatic", "Lymphatic system", "Lymph nodes, vessels and thymus")]

HELD = [  # (which system, pattern on the source name or its material group, why)
    ("nervous", r"^(Cochlea|Vestibule)\.[lr]$|^Semicircular|^Tympanic membrane", "inner ear model: CC BY-NC-SA 4.0 (non-commercial)"),
    ("skeletal", r"^(Incus|Malleus|Stapes)\b", "inner ear model: CC BY-NC-SA 4.0 (non-commercial)"),
    ("visceral", r"^Kidney\.[lr]$", "kidney model: CC BY-NC 4.0 (non-commercial)"),
    ("nervous", r"^White matter of telencephalon", "white matter model: no licence stated by its source"),
]
CORTEX_GROUPS = re.compile(r"(?i)(frontal|parietal|temporal|occipital|limbic|insular) lobe|insula")


def read_json(glb: Path) -> dict:
    with glb.open("rb") as b:
        b.read(12)
        n, _ = struct.unpack("<I4s", b.read(8))
        return json.loads(b.read(n))


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    cat = []
    for key, title, note in SYSTEMS:
        src, dest = SRC / f"{key}.glb", OUT / f"za-{key}.glb"
        j0 = read_json(src)
        mats0 = [m.get("name", "") for m in j0.get("materials", [])]
        drop = []
        for n in j0["nodes"]:                                           # which structures must not be in the shipped file
            if "mesh" not in n:
                continue
            name = (n.get("extras") or {}).get("za_name") or n.get("name") or ""
            prims = j0["meshes"][n["mesh"]]["primitives"]
            group = mats0[prims[0]["material"]] if prims and "material" in prims[0] else ""
            if any(s2 == key and re.search(pat, name) for s2, pat, _ in HELD) or (key == "nervous" and CORTEX_GROUPS.search(group) and not re.search(r"(?i)midbrain", name)):
                drop.append(name)
        tmp, names = OUT / f".za-{key}.plain.glb", OUT / f".za-{key}.drop.json"
        names.write_text(json.dumps(drop))
        here = Path(__file__).resolve().parent
        r = subprocess.run(["node", str(here / "strip.mjs"), str(src), str(tmp), str(names)], capture_output=True, text=True, cwd=str(here))
        if r.returncode:
            raise SystemExit(f"{key} strip: {r.stderr[-600:] or r.stdout[-600:]}")
        stripped = r.stdout.strip()
        r = subprocess.run(["node", GT, "optimize", str(tmp), str(dest), "--compress", "meshopt", "--simplify", "false", "--join", "false", "--flatten", "false", "--instance", "false", "--palette", "false", "--texture-compress", "false"],
                           capture_output=True, text=True)
        if r.returncode:
            raise SystemExit(f"{key}: {r.stderr[-400:] or r.stdout[-400:]}")
        held_names = {nm: next((w for s2, pat, w in HELD if s2 == key and re.search(pat, nm)), "cerebral cortex model (Brainder): no licence stated by its source") for nm in drop}
        j = read_json(dest)
        mats = [m.get("name", "") for m in j.get("materials", [])]
        parts, seen = [], set()
        for n in j["nodes"]:
            if "mesh" not in n:
                continue
            name = (n.get("extras") or {}).get("za_name") or n.get("name") or ""
            if not name or name in seen:
                continue
            seen.add(name)
            prims = j["meshes"][n["mesh"]]["primitives"]
            group = mats[prims[0]["material"]] if prims and "material" in prims[0] else ""
            tris = sum(j["accessors"][p["indices"]]["count"] // 3 for p in prims if "indices" in p)
            parts.append({"node": name, "group": group, "tris": tris, "held": ""})
        lo, hi = [1e9] * 3, [-1e9] * 3
        cat.append({"slug": f"za-{key}", "key": key, "title": title, "note": note, "file": dest.name, "bytes": dest.stat().st_size, "tris": sum(p["tris"] for p in parts), "parts": parts, "left_out": held_names})
        held = list(held_names)
        assert not (set(held) & {p["node"] for p in parts}), "a held structure is still in the file"
        print(f"{key:15s} {len(parts):5d} structures  {sum(p['tris'] for p in parts):>9,} tris  {src.stat().st_size / 1e6:5.2f} -> {dest.stat().st_size / 1e6:5.2f} MB   held back: {len(held)}")
    (ROOT / "memory/atlas3d/catalog-zanatomy.json").write_text(json.dumps(cat, indent=1))
    print("DONE", sum(len(c["parts"]) for c in cat), "structures in the files;", sum(len(c["left_out"]) for c in cat), "cut out for licence reasons")


if __name__ == "__main__":
    main()
