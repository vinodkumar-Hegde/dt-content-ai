"""Build the 3D anatomy models used on the whiteboard.

Source: BodyParts3D, (c) The Database Center for Life Science, licensed under CC Attribution 4.0 International.
Download partof_BP3D_4.0_obj_99.zip, partof_parts_list_e.txt and partof_element_parts.txt from
https://dbarchive.biosciencedbc.jp/data/bodyparts3d/LATEST/ into one folder, then:

    uv run --with trimesh --with fast-simplification --with numpy python tools/build_anatomy.py <that folder>

Each model becomes web/models/anatomy/<name>.glb with one named mesh per structure, simplified for the browser.
"""
import collections, json, sys, zipfile
from pathlib import Path
import numpy as np, trimesh, fast_simplification

SRC = Path(sys.argv[1]); OUT = Path(__file__).resolve().parent.parent / "web" / "models" / "anatomy"
MODELS = {
    "heart": {"title": "Heart", "topic": r"heart|cardiac|ventric|atri|valve|aort|coronary|myocard|हृदय|हार्ट", "parts": {
        "right atrium": "#5b8def", "right ventricle": "#3f6fd8", "left atrium": "#ef6a6a", "left ventricle": "#d94a4a",
        "ascending aorta": "#e23d3d", "arch of aorta": "#e23d3d", "pulmonary trunk": "#4f7fe6", "superior vena cava": "#3b63c4",
        "right coronary artery": "#f59e0b", "left coronary artery": "#f59e0b",
        "mitral valve": "#fde68a", "tricuspid valve": "#fde68a", "aortic valve": "#fde68a", "pulmonary valve": "#fde68a"}},
    "lungs": {"title": "Lungs and airways", "topic": r"lung|respirat|bronch|trache|pneumon|pleura|airway|फेफड़|लंग", "parts": {
        "trachea": "#93c5fd", "right main bronchus": "#60a5fa", "left main bronchus": "#60a5fa",
        "upper lobe of right lung": "#f9a8d4", "middle lobe of lung": "#f472b6", "lower lobe of right lung": "#ec4899",
        "upper lobe of left lung": "#fda4af", "lower lobe of left lung": "#fb7185", "diaphragm": "#d6a878"}},
    "brain": {"title": "Brain", "topic": r"brain|cerebr|cerebell|lobe|cortex|stroke|pons|medulla|midbrain|brainstem|मस्तिष्क|ब्रेन", "parts": {
        "left frontal lobe": "#f59e0b", "right frontal lobe": "#fbbf24", "left parietal lobe": "#60a5fa", "right parietal lobe": "#93c5fd",
        "left temporal lobe": "#34d399", "right temporal lobe": "#6ee7b7", "left occipital lobe": "#a78bfa", "right occipital lobe": "#c4b5fd",
        "cerebellum": "#f472b6", "midbrain": "#fb923c", "pons": "#f87171", "medulla oblongata": "#ef4444", "pituitary gland": "#facc15"}},
    "kidneys": {"title": "Kidneys and urinary tract", "topic": r"kidney|renal|ureter|bladder|urinary|nephr|adrenal|किडनी|गुर्द", "parts": {
        "right kidney": "#b45309", "left kidney": "#c2410c", "right adrenal gland": "#facc15", "left adrenal gland": "#facc15",
        "right ureter": "#fcd34d", "left ureter": "#fcd34d", "urinary bladder": "#fbbf24", "urethra": "#f59e0b",
        "abdominal aorta": "#dc2626", "right renal artery": "#ef4444", "left renal artery": "#ef4444"}},
    "digestive": {"title": "Digestive system", "topic": r"digest|stomach|liver|hepat|intestin|colon|pancrea|gall|bowel|esophag|oesophag|duoden|appendi|gastr|पाचन|लिवर|आंत", "parts": {
        "esophagus": "#fca5a5", "stomach": "#f87171", "duodenum": "#fb923c", "jejunum": "#fdba74", "ileum": "#fcd34d",
        "liver": "#92400e", "gallbladder": "#16a34a", "pancreas": "#eab308", "cecum": "#c084fc", "appendix": "#a855f7",
        "ascending colon": "#a78bfa", "transverse colon": "#8b5cf6", "descending colon": "#7c3aed", "rectum": "#6d28d9"}},
    "skeleton": {"title": "Skeleton", "topic": r"skelet|bone|fracture|femur|humerus|tibia|fibula|radius|ulna|pelvi|rib|clavicle|scapula|skull|osteo|ortho|हड्डी|कंकाल", "parts": {
        "skull": "#efe6d2", "mandible": "#e6d9bd", "cervical vertebral column": "#d9c9a3", "thoracic vertebral column": "#d1bf95", "lumbar vertebral column": "#c9b588",
        "sacrum": "#bfa878", "sternum": "#e8dcc4", "rib cage": "#f1e9d8",
        "right clavicle": "#f0c36b", "left clavicle": "#f0c36b", "right scapula": "#e6b450", "left scapula": "#e6b450",
        "right humerus": "#7fb0e8", "left humerus": "#7fb0e8", "right radius": "#5d97dc", "left radius": "#5d97dc", "right ulna": "#3f7fd0", "left ulna": "#3f7fd0",
        "right hip bone": "#c9a0dc", "left hip bone": "#c9a0dc", "right femur": "#f08a8a", "left femur": "#f08a8a", "right patella": "#f5b5b5", "left patella": "#f5b5b5",
        "right tibia": "#6cc9a0", "left tibia": "#6cc9a0", "right fibula": "#3fae7f", "left fibula": "#3fae7f"}},
    "spine": {"title": "Vertebral column", "topic": r"spine|spinal|vertebra|cervical|lumbar|thoracic vertebra|disc|disk|sacr|atlas|axis|रीढ़", "parts": {
        "atlas": "#f59e0b", "axis": "#fb923c", "cervical vertebral column": "#fcd34d", "thoracic vertebral column": "#93c5fd",
        "lumbar vertebral column": "#86efac", "sacrum": "#f9a8d4", "spinal cord": "#ef4444"}},
    "arteries": {"title": "Major arteries", "topic": r"arter|aort|carotid|subclavian|iliac|femoral|mesenteric|celiac|coeliac|vascular|blood supply|धमनी", "parts": {
        "ascending aorta": "#dc2626", "arch of aorta": "#ef4444", "descending aorta": "#b91c1c",
        "right common carotid artery": "#f97316", "left common carotid artery": "#f97316", "right subclavian artery": "#f59e0b", "left subclavian artery": "#f59e0b",
        "celiac trunk": "#a855f7", "superior mesenteric artery": "#8b5cf6", "inferior mesenteric artery": "#6366f1",
        "right renal artery": "#14b8a6", "left renal artery": "#14b8a6", "right common iliac artery": "#ec4899", "left common iliac artery": "#ec4899",
        "right external iliac artery": "#db2777", "left external iliac artery": "#db2777", "right femoral artery": "#be185d", "left femoral artery": "#be185d"}},
    "eye": {"title": "Eyeball", "topic": r"\\beye|ocular|ophthal|cornea|lens|retina|sclera|choroid|glaucoma|cataract|uvea|आँख|आंख|नेत्र", "parts": {
        "fibrous layer of left eyeball": "#f1f5f9", "left cornea": "#7dd3fc", "vascular layer of left eyeball": "#b45309",
        "anterior chamber of left eyeball": "#bae6fd", "left lens": "#fde68a"}},
    "endocrine": {"title": "Endocrine glands", "topic": r"endocrin|hormone|pituitary|adrenal|pineal|thymus|pancrea|gland|cushing|addison|हार्मोन", "parts": {
        "pituitary gland": "#f59e0b", "pineal body": "#a855f7", "thymus": "#f472b6", "right adrenal gland": "#facc15", "left adrenal gland": "#facc15",
        "pancreas": "#34d399", "right kidney": "#d6c3b0", "left kidney": "#d6c3b0"}},
    "skull": {"title": "Skull", "topic": r"skull|cranial bone|cranium|frontal bone|parietal|occipital|temporal bone|sphenoid|maxilla|mandible|zygomatic|suture|fontanel|खोपड़ी", "parts": {
        "frontal bone": "#f59e0b", "right parietal bone": "#60a5fa", "left parietal bone": "#93c5fd", "occipital bone": "#a78bfa",
        "right temporal bone": "#34d399", "left temporal bone": "#6ee7b7", "sphenoid bone": "#f472b6", "right maxilla": "#fb923c", "left maxilla": "#fdba74",
        "right zygomatic bone": "#ef4444", "left zygomatic bone": "#f87171", "right nasal bone": "#facc15", "left nasal bone": "#fde047", "mandible": "#94a3b8"}},
    "brain_deep": {"title": "Deep structures of the brain", "topic": r"basal gangl|basal nucle|ventricle|thalam|hippocamp|caudate|putamen|globus|amygdal|corpus callosum|fornix|limbic|hypothalam|csf|hydrocephal|parkinson|huntington", "parts": {
        "corpus callosum": "#e5e7eb", "left lateral ventricle": "#38bdf8", "right lateral ventricle": "#7dd3fc", "third ventricle": "#0ea5e9", "fourth ventricle": "#0284c7",
        "left thalamus": "#f59e0b", "right thalamus": "#fbbf24", "left caudate nucleus": "#ef4444", "left putamen": "#a855f7", "left globus pallidus": "#ec4899",
        "left hippocampus": "#22c55e", "left amygdala": "#14b8a6", "hypothalamus": "#f97316", "fornix of forebrain": "#eab308", "cerebellum": "#cbd5e1", "pons": "#fca5a5", "medulla oblongata": "#f87171"}},
    "larynx": {"title": "Larynx and trachea", "topic": r"larynx|laryng|vocal|epiglott|cricoid|thyroid cartilage|arytenoid|hyoid|trachea|airway|intubat|स्वरयंत्र", "parts": {
        "hyoid bone": "#e8dcc4", "epiglottis": "#f472b6", "thyroid cartilage": "#60a5fa", "cricoid cartilage": "#34d399",
        "right arytenoid cartilage": "#f59e0b", "left arytenoid cartilage": "#fbbf24", "trachea": "#93c5fd"}},
    "male_reproductive": {"title": "Male reproductive system", "topic": r"testis|testic|prostat|penis|epididym|seminal|scrot|male reproduct|vas deferens|sperm|bph", "parts": {
        "urinary bladder": "#fbbf24", "prostate": "#a855f7", "right seminal vesicle": "#f472b6", "left seminal vesicle": "#f472b6",
        "right testis": "#60a5fa", "left testis": "#60a5fa", "right epididymis": "#34d399", "left epididymis": "#34d399",
        "corpus cavernosum of penis": "#f87171", "corpus spongiosum of penis": "#fb923c", "glans penis": "#fca5a5"}},
    "orbit": {"title": "Orbit: eye muscles and nerves", "topic": r"orbit|extraocular|eye movement|rectus|oblique|squint|strabism|oculomotor|trochlear|abducen|optic nerve|optic chiasm|diplopia", "parts": {
        "right eyeball": "#f1f5f9", "right superior rectus": "#ef4444", "right inferior rectus": "#f59e0b", "right medial rectus": "#22c55e", "right lateral rectus": "#3b82f6",
        "right superior oblique": "#a855f7", "right inferior oblique": "#ec4899", "right optic nerve": "#facc15", "left optic nerve": "#fde047", "optic chiasm": "#eab308",
        "right optic tract": "#ca8a04", "right trochlear nerve": "#14b8a6", "right ophthalmic nerve": "#06b6d4"}},
}
TARGET = 7000        # triangles per structure after simplification

files, inside, zips = collections.defaultdict(set), {}, []
for prefix in ("isa", "partof"):            # the "isa" set is fuller (muscles, skull bones, deep brain); "partof" fills gaps
    lst, z = SRC / f"{prefix}_element_parts.txt", SRC / f"{prefix}_BP3D_4.0_obj_99.zip"
    if not (lst.exists() and z.exists()):
        continue
    zf = zipfile.ZipFile(z); zips.append(zf)
    for n in zf.namelist():
        if n.endswith(".obj"):
            inside.setdefault(Path(n).stem, (zf, n))
    for line in lst.read_text().splitlines()[1:]:
        _, name, fid = line.split("\t")
        files[name].add(fid)

PALETTE = ["#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899", "#14b8a6", "#f97316", "#84cc16", "#06b6d4", "#a855f7", "#eab308",
           "#e11d48", "#22c55e", "#6366f1", "#d946ef", "#0ea5e9", "#facc15", "#fb7185", "#4ade80", "#818cf8", "#f472b6", "#2dd4bf", "#fdba74"]

def leaves(group, side="right", limit=46):
    """Individual structures inside a group (for example every muscle of the right upper limb), largest first."""
    import re
    g = set().union(*(files.get(x, set()) for x in ([group] if isinstance(group, str) else group)))
    out = []
    for name, fs in files.items():
        if not fs or not fs <= g or len(fs) > 4 or name in ([group] if isinstance(group, str) else group):
            continue
        if side and not name.startswith(side + " "):
            continue
        if re.search(r"^(muscle of|set of|branch of|zone of|part of|region of|head of|belly of|tendon of)", name.replace(side + " ", "", 1) if side else name):
            continue
        out.append(name)
    # drop a structure when another chosen one is made of exactly the same files
    seen, uniq = set(), []
    for n in sorted(out, key=lambda n: (-len(files[n]), n)):
        key = frozenset(files[n])
        if key not in seen:
            seen.add(key); uniq.append(n)
    return uniq[:limit]

AUTO = {
    "muscles_upper_limb": ("Muscles of the upper limb", r"muscle|biceps|triceps|deltoid|rotator|forearm|arm\b|shoulder|brachi|मांसपेशी", ["muscle of upper limb"]),
    "muscles_lower_limb": ("Muscles of the lower limb", r"muscle|quadriceps|hamstring|glute|thigh|leg\b|calf|gastrocnem|soleus|adductor|मांसपेशी", ["muscle of lower limb"]),
    "muscles_trunk": ("Muscles of the trunk and neck", r"muscle|abdominal wall|oblique|rectus abdominis|back|neck|sternocleido|diaphragm|मांसपेशी", ["muscle of abdomen", "muscle of neck", "muscle of pectoral girdle"]),
    "muscles_head": ("Muscles of the head and face", r"muscle|facial|mastication|masseter|face|expression", ["muscle of head"]),
}
# The big named muscles are added explicitly: the atlas does not always file them under the regional group.
EXTRA = {
    "muscles_upper_limb": ["deltoid", "biceps brachii", "triceps brachii", "pectoralis major", "latissimus dorsi", "trapezius", "serratus anterior", "flexor carpi ulnaris", "pronator teres"],
    "muscles_lower_limb": ["rectus femoris", "vastus lateralis", "vastus medialis", "vastus intermedius", "biceps femoris", "gastrocnemius", "psoas major"],
    "muscles_trunk": ["rectus abdominis", "internal oblique", "transversus abdominis", "trapezius", "latissimus dorsi", "erector spinae", "quadratus lumborum", "serratus anterior", "pectoralis major"],
    "muscles_head": ["masseter", "temporalis", "buccinator", "orbicularis oculi", "orbicularis oris", "zygomaticus major", "lateral pterygoid", "medial pterygoid", "occipitofrontalis"],
}
for key, (title, topic, groups) in AUTO.items():
    names = leaves(groups)
    for base in EXTRA.get(key, []):
        import re as _re
        cand = [n for n in (f"right {base}", f"right {base} muscle") if files.get(n) and len(files[n]) <= 14][:1]
        # many big muscles are stored as their heads or parts ("long head of right biceps brachii")
        cand = cand or sorted(n for n in files if _re.search(rf"(head|part) of right {base}$", n) and len(files[n]) <= 3)
        for n in cand:
            if n not in names:
                names.insert(0, n)
        if not cand:
            print(f"  {key}: atlas has no '{base}'")
    MODELS[key] = {"title": title, "topic": topic, "parts": {n: PALETTE[i % len(PALETTE)] for i, n in enumerate(names)}}

def read_obj(fid):
    zf, member = inside[fid]
    v, f = [], []
    for ln in zf.read(member).decode("latin1").splitlines():
        if ln.startswith("v "): v.append([float(x) for x in ln.split()[1:4]])
        elif ln.startswith("f "):
            idx = [int(t.split("/")[0]) - 1 for t in ln.split()[1:]]
            for k in range(1, len(idx) - 1): f.append([idx[0], idx[k], idx[k + 1]])
    return np.array(v, dtype=np.float64), np.array(f, dtype=np.int64)

manifest = {}
for key, spec in MODELS.items():
    scene, kept = trimesh.Scene(), []
    for part, colour in spec["parts"].items():
        fids = sorted(f for f in files.get(part, ()) if f in inside)
        if not fids:
            print(f"  {key}: no mesh for '{part}', skipped"); continue
        vs, fs, off = [], [], 0
        for fid in fids:
            v, f = read_obj(fid)
            vs.append(v); fs.append(f + off); off += len(v)
        v, f = np.vstack(vs), np.vstack(fs)
        if len(f) > TARGET:
            v, f = fast_simplification.simplify(v.astype(np.float32), f.astype(np.int32), target_count=TARGET)
        mesh = trimesh.Trimesh(vertices=v, faces=f, process=False)
        rgb = [int(colour[i:i + 2], 16) for i in (1, 3, 5)]
        mesh.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
            baseColorFactor=rgb + [255], roughnessFactor=0.55, metallicFactor=0.0, name=part))
        scene.add_geometry(mesh, node_name=part, geom_name=part)
        kept.append(part)
        print(f"  {key}: {part:32s} {len(fids):3d} files → {len(f):6d} triangles")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{key}.glb").write_bytes(scene.export(file_type="glb"))
    manifest[key] = {"title": spec["title"], "topic": spec["topic"], "parts": kept}
    print(f"{key}.glb  {(OUT / (key + '.glb')).stat().st_size / 1e6:.1f} MB, {len(kept)} structures")
(OUT / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False))
(OUT / "ATTRIBUTION.txt").write_text("Anatomy meshes: BodyParts3D, (c) The Database Center for Life Science, licensed under CC Attribution 4.0 International. Simplified and regrouped.\n")
