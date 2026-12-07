"""Extract the Avataaars illustration parts used by the 2D doctor into web/models/doctor2d.json.

Design: Avataaars by Pablo Stanley (https://avataaars.com/), free for personal and commercial use.
Source of the SVG parts: the @dicebear/avataaars npm package. This script only reads its files as text.

    npm pack @dicebear/avataaars@9 && tar xzf dicebear-avataaars-*.tgz
    python3 tools/build_doctor2d.py package/lib/components
"""
import json, re, sys
from pathlib import Path

src = Path(sys.argv[1]); out = Path(__file__).resolve().parent.parent / "web" / "models" / "doctor2d.json"
KEEP = {"mouth": None, "eyes": None, "eyebrows": None, "nose": None,
        "top": ["straight01", "straight02", "bun", "longButNotTooLong", "straightAndStrand", "shortFlat", "shortWaved", "theCaesarAndSidePart", "sides", "turban"],
        "clothing": ["blazerAndShirt", "collarAndSweater", "shirtVNeck", "shirtCrewNeck"],
        "facialHair": ["moustacheFancy", "moustacheMagnum", "beardLight", "beardMedium"],
        "accessories": ["prescription01", "prescription02", "round"]}
parts = {}
for name, keep in KEEP.items():
    text = (src / f"{name}.js").read_text()
    found = {}
    for m in re.finditer(r"^\s{4}(\w+): \(components, colors\) => (?:\{[^`]*return )?`(.*?)`;?\s*\}?,?$", text, re.M | re.S):
        key, svg = m.group(1), m.group(2)
        svg = re.sub(r"\$\{escape\.xml\(`\$\{colors\.(\w+)\}`\)\}", r"{{\1}}", svg)     # colour placeholders
        svg = re.sub(r"\$\{[^}]*clothingGraphic[^`]*?''\}", "", svg)                      # no shirt graphics
        if keep is None or key in keep:
            found[key] = svg
    parts[name] = found
    print(name, len(found), sorted(found))
base = (src / "base.js").read_text()
m = re.search(r"return `(<path d=\"M132 36.*?fill-opacity=\"\.1\"/>)", base, re.S)
parts["base"] = re.sub(r"\$\{escape\.xml\(`\$\{colors\.(\w+)\}`\)\}", r"{{\1}}", m.group(1))
out.write_text(json.dumps(parts))
print("wrote", out, out.stat().st_size // 1024, "KB;", "leftover ${ :", sum(v.count("${") for d in parts.values() if isinstance(d, dict) for v in d.values()))
