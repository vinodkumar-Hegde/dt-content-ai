"""Builds the teaching diagrams the board draws (content/diagrams/*.json).

Each diagram is hand-designed from simple geometry: named parts as vector outlines, a few unnamed detail lines, and a label anchor per part.
    uv run python tools/build_diagram_templates.py
Add a diagram by writing a function that returns a dict and listing it in BUILD.
"""
import json
import math
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "content" / "diagrams"


def f(v):
    return f"{v:.1f}"


def poly(pts, close=False):
    d = "M" + " L".join(f"{f(x)} {f(y)}" for x, y in pts)
    return d + (" Z" if close else "")


def smooth(pts, close=False):
    """Catmull-Rom spline through the points, as cubic Bezier segments."""
    n = len(pts)
    if n < 3:
        return poly(pts, close)
    P = list(pts)
    d = f"M{f(P[0][0])} {f(P[0][1])}"
    rng = range(n) if close else range(n - 1)
    for i in rng:
        p0 = P[(i - 1) % n] if (close or i > 0) else P[0]
        p1, p2 = P[i], P[(i + 1) % n]
        p3 = P[(i + 2) % n] if (close or i + 2 < n) else P[-1]
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f" C{f(c1[0])} {f(c1[1])} {f(c2[0])} {f(c2[1])} {f(p2[0])} {f(p2[1])}"
    return d + (" Z" if close else "")


def offset(pts, w):
    """Left and right edges of a centre-line, w apart."""
    L, R = [], []
    for i, (x, y) in enumerate(pts):
        a = pts[max(0, i - 1)]
        b = pts[min(len(pts) - 1, i + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        n = math.hypot(dx, dy) or 1
        nx, ny = -dy / n, dx / n
        L.append((x + nx * w / 2, y + ny * w / 2))
        R.append((x - nx * w / 2, y - ny * w / 2))
    return L, R


def tube(pts, w, closed_ends=True):
    L, R = offset(pts, w)
    d = smooth(L)
    d2 = smooth(R[::-1])
    if closed_ends:
        return d + " L" + d2[1:] + " Z"
    return d + " " + d2


def tube_open(pts, w):
    L, R = offset(pts, w)
    return smooth(L) + " " + smooth(R)


def ell(cx, cy, rx, ry, n=28):
    pts = [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return smooth(pts, close=True)


def rrect(x, y, w, h, r):
    return (f"M{f(x + r)} {f(y)} L{f(x + w - r)} {f(y)} Q{f(x + w)} {f(y)} {f(x + w)} {f(y + r)} L{f(x + w)} {f(y + h - r)} Q{f(x + w)} {f(y + h)} {f(x + w - r)} {f(y + h)} "
            f"L{f(x + r)} {f(y + h)} Q{f(x)} {f(y + h)} {f(x)} {f(y + h - r)} L{f(x)} {f(y + r)} Q{f(x)} {f(y)} {f(x + r)} {f(y)} Z")


def wavy(x1, y1, x2, y2, amp, waves, n=40):
    dx, dy = x2 - x1, y2 - y1
    L = math.hypot(dx, dy)
    nx, ny = -dy / L, dx / L
    pts = []
    for i in range(n + 1):
        t = i / n
        s = amp * math.sin(t * waves * 2 * math.pi)
        pts.append((x1 + dx * t + nx * s, y1 + dy * t + ny * s))
    return pts


def mirror(pts, cx):
    return [(2 * cx - x, y) for x, y in pts]


def part(name, d, ax, ay, note=""):
    return {"name": name, "d": d, "ax": ax, "ay": ay, "note": note}


# --------------------------------------------------------------------------------------------------------------------------------- neck
def neck():
    cx = 200
    parts, det = [], []
    mand = [(92, 30), (104, 92), (148, 128), (200, 140), (252, 128), (296, 92), (308, 30)]
    parts.append(part("Mandible", smooth(mand), 104, 80, "lower jaw"))
    hy = [(160, 166), (180, 174), (200, 176), (220, 174), (240, 166)]
    parts.append(part("Hyoid bone", tube(hy, 9), 240, 168, "C3 level"))
    parts.append(part("Thyroid cartilage", "M170 196 L197 208 L203 208 L230 196 L228 240 Q200 256 172 240 Z", 176, 220, "Adam's apple, C4-C5"))
    det.append("M200 208 L200 252")
    parts.append(part("Cricoid cartilage", "M176 258 Q200 268 224 258 L224 274 Q200 284 176 274 Z", 176, 268, "C6, the only complete ring"))
    tr = "M180 286 L180 436 M220 286 L220 436 " + " ".join(f"M180 {y} Q200 {y + 9} 220 {y}" for y in range(300, 436, 22))
    parts.append(part("Trachea", tr, 200, 408, "C-shaped cartilage rings"))
    lobe = [(172, 280), (158, 284), (148, 306), (148, 336), (158, 356), (170, 346), (174, 316)]
    thy = smooth(lobe, True) + " " + smooth(mirror(lobe, cx), True) + " M172 302 Q200 310 228 302 L228 316 Q200 324 172 316 Z"
    parts.append(part("Thyroid gland", thy, 154, 322, "two lobes joined by the isthmus"))
    parts.append(part("Sternocleidomastoid", "M70 96 Q84 86 100 98 L176 384 Q160 404 142 396 Z", 96, 170, "divides the neck into anterior and posterior triangles"))
    parts.append(part("Common carotid artery", tube([(250, 440), (252, 370), (252, 300), (254, 240)], 12), 252, 390, "inside the carotid sheath"))
    parts.append(part("External carotid artery", tube([(254, 240), (248, 212), (240, 186)], 8), 240, 214, "supplies the face and scalp"))
    parts.append(part("Internal carotid artery", tube([(254, 240), (262, 200), (270, 160), (276, 120)], 9), 274, 150, "to the brain: no branches in the neck"))
    parts.append(part("Internal jugular vein", tube([(284, 440), (286, 370), (286, 290), (284, 210), (288, 150)], 18), 288, 330, "lateral to the artery"))
    cl = [(34, 462), (84, 448), (146, 450), (186, 464)]
    parts.append(part("Clavicle", tube(cl, 9) + " " + tube(mirror(cl, cx), 9), 62, 456, "collar bone"))
    parts.append(part("Manubrium", "M184 466 L216 466 L212 496 L188 496 Z", 200, 482, "suprasternal notch above it"))
    return {"id": "neck", "title": "Anterior neck: bones, cartilages, gland and vessels", "keywords": ["neck", "thyroid gland", "anterior triangle", "carotid sheath", "larynx", "cervical region", "thyroid"],
            "viewBox": [0, 0, 400, 510], "parts": parts, "details": det}


# --------------------------------------------------------------------------------------------------------------------------------- heart
def heart():
    parts, det = [], []
    outline = [(212, 104), (262, 98), (318, 120), (352, 178), (348, 264), (320, 342), (278, 406), (234, 448), (214, 454), (192, 422), (150, 368), (112, 298), (98, 216), (112, 150), (160, 108)]
    parts.append(part("Heart wall (myocardium)", smooth(outline, True), 100, 230, "thickest round the left ventricle"))
    parts.append(part("Right atrium", smooth([(116, 168), (146, 130), (176, 130), (180, 238), (122, 238)], True), 140, 190, "receives venous blood"))
    parts.append(part("Left atrium", smooth([(258, 136), (300, 126), (342, 160), (344, 238), (258, 238)], True), 300, 190, "receives blood from the lungs"))
    parts.append(part("Right ventricle", smooth([(116, 262), (206, 266), (208, 380), (200, 430), (170, 400), (136, 340)], True), 150, 340, "pumps blood to the lungs"))
    parts.append(part("Left ventricle", smooth([(226, 266), (336, 262), (326, 340), (286, 406), (238, 442), (226, 380)], True), 290, 340, "thickest wall, pumps to the body"))
    parts.append(part("Tricuspid valve", "M128 246 L170 264 M184 246 L172 264", 130, 254, "three cusps, right AV valve"))
    parts.append(part("Mitral valve", "M262 246 L296 264 M340 246 L304 264", 334, 254, "two cusps, left AV valve"))
    det.append("M170 264 L158 332 M172 264 L192 332 M296 264 L282 334 M304 264 L322 332")
    parts.append(part("Superior vena cava", tube([(148, 12), (148, 70), (150, 130)], 26), 148, 40, "returns blood from the upper body"))
    parts.append(part("Inferior vena cava", tube([(80, 496), (88, 390), (100, 300), (116, 236)], 24), 84, 440, "returns blood from the lower body"))
    parts.append(part("Aorta", tube([(238, 262), (238, 140), (250, 74), (292, 38), (338, 52), (360, 104), (362, 160)], 28), 300, 44, "carries blood to the body"))
    parts.append(part("Pulmonary trunk", tube([(198, 266), (198, 170), (194, 112), (186, 80)], 22) + " " + tube([(186, 80), (140, 62), (86, 66)], 16) + " " + tube([(194, 100), (208, 78), (216, 62)], 12), 90, 76, "carries blood to the lungs"))
    parts.append(part("Pulmonary veins", tube([(396, 150), (350, 170)], 16) + " " + tube([(396, 222), (346, 214)], 16), 396, 186, "bring blood from the lungs"))
    return {"id": "heart", "title": "Heart: chambers, valves and great vessels", "keywords": ["heart", "cardiac anatomy", "chambers of the heart", "four chambers", "cardiac chambers", "heart valves", "atrium", "ventricle", "cardiology basics"],
            "viewBox": [0, 0, 420, 510], "parts": parts, "details": det}


# --------------------------------------------------------------------------------------------------------------------------------- nephron
def nephron():
    parts, det = [], []
    parts.append(part("Bowman's capsule", ell(100, 96, 44, 44), 70, 70, "collects the filtrate"))
    gl = [(84, 80), (112, 74), (122, 98), (98, 114), (80, 100), (96, 88), (110, 96)]
    parts.append(part("Glomerulus", smooth(gl) + " " + ell(100, 96, 24, 22), 100, 98, "tuft of capillaries"))
    parts.append(part("Afferent arteriole", tube([(20, 60), (52, 74), (80, 84)], 12), 24, 62, "brings blood in, the wider one"))
    parts.append(part("Efferent arteriole", tube([(82, 112), (50, 128), (20, 130)], 8), 24, 132, "takes blood out, the narrower one"))
    parts.append(part("Proximal convoluted tubule", tube_open(wavy(100, 142, 100, 270, 9, 4), 14), 108, 210, "reabsorbs about 65% of the filtrate"))
    parts.append(part("Descending limb of the loop of Henle", tube([(100, 270), (118, 340), (150, 410), (176, 438)], 12), 126, 360, "permeable to water"))
    parts.append(part("Ascending limb of the loop of Henle", tube([(176, 438), (206, 410), (224, 340), (232, 276)], 12), 232, 340, "permeable to salt, not to water"))
    parts.append(part("Distal convoluted tubule", tube_open(wavy(232, 276, 292, 196, 9, 3), 14), 270, 232, "fine-tunes sodium, potassium and calcium"))
    parts.append(part("Collecting duct", tube([(310, 150), (312, 250), (314, 350), (316, 450)], 18) + " " + tube([(292, 196), (306, 176), (310, 150)], 12), 316, 400, "water reabsorbed here under ADH"))
    det.append("M312 450 L316 486")
    return {"id": "nephron", "title": "Nephron: from glomerulus to collecting duct", "keywords": ["nephron", "glomerulus", "loop of henle", "renal tubule", "renal physiology", "kidney tubule", "juxtaglomerular", "tubular reabsorption", "bowman"],
            "viewBox": [0, 20, 360, 480], "parts": parts, "details": det}


# --------------------------------------------------------------------------------------------------------------------------------- lungs
def lungs():
    parts, det = [], []
    rl = [(176, 130), (140, 140), (100, 190), (78, 280), (82, 380), (100, 452), (150, 470), (186, 456), (190, 380), (182, 270), (180, 190)]
    ll = [(224, 130), (262, 140), (306, 190), (326, 290), (322, 390), (302, 452), (256, 470), (222, 458), (214, 400), (208, 360), (190, 330), (202, 290), (212, 250), (216, 180)]
    parts.append(part("Right lung", smooth(rl, True), 86, 330, "three lobes"))
    parts.append(part("Left lung", smooth(ll, True), 320, 330, "two lobes, with the cardiac notch"))
    det.append(smooth([(92, 256), (130, 262), (180, 250)]))                      # horizontal fissure
    det.append(smooth([(82, 300), (130, 330), (184, 424)]))                      # oblique fissure right
    det.append(smooth([(326, 292), (270, 330), (214, 430)]))                     # oblique fissure left
    parts.append(part("Trachea", tube([(200, 30), (200, 100), (200, 150)], 22) + " " + " ".join(f"M189 {y} L211 {y}" for y in range(46, 150, 16)), 200, 56, "ends at the carina, T4-T5"))
    parts.append(part("Right main bronchus", tube([(200, 150), (180, 176), (148, 210)], 16), 150, 214, "wider, shorter, more vertical"))
    parts.append(part("Left main bronchus", tube([(200, 150), (226, 178), (264, 214)], 14), 266, 214, "longer and more horizontal"))
    lob = [tube([(148, 210), (130, 230), (116, 224)], 9), tube([(148, 210), (150, 264), (146, 300)], 9), tube([(150, 264), (176, 290)], 8), tube([(264, 214), (284, 232), (296, 228)], 8), tube([(264, 214), (258, 280), (252, 330)], 8)]
    parts.append(part("Lobar and segmental bronchi", " ".join(lob), 150, 300, "one for each lobe"))
    parts.append(part("Diaphragm", smooth([(60, 484), (130, 470), (200, 480), (270, 470), (340, 484)]), 200, 482, "main muscle of inspiration"))
    parts.append(part("Carina", "M194 148 L200 160 L206 148", 200, 156, "where the trachea divides"))
    return {"id": "lungs", "title": "Lungs and airways", "keywords": ["lung", "lungs", "bronchus", "bronchi", "bronchial tree", "trachea", "respiratory system", "airway", "respiratory anatomy", "pleura", "lobes of the lung"],
            "viewBox": [40, 10, 320, 500], "parts": parts, "details": det}


# --------------------------------------------------------------------------------------------------------------------------------- neuron
def neuron():
    parts, det = [], []
    parts.append(part("Cell body (soma)", smooth([(96, 150), (130, 124), (170, 130), (190, 160), (176, 196), (136, 208), (102, 190)], True), 118, 190, "contains the nucleus"))
    parts.append(part("Nucleus", ell(142, 164, 18, 16), 142, 164, "with the nucleolus"))
    det.append(ell(142, 164, 5, 5))
    dend = []
    for pts in ([(100, 160), (70, 140), (40, 130)], [(70, 140), (52, 110), (30, 96)], [(70, 140), (40, 150), (14, 160)], [(104, 188), (74, 214), (40, 232)], [(74, 214), (60, 244), (36, 262)], [(130, 128), (122, 96), (100, 70)], [(122, 96), (140, 70), (150, 50)]):
        dend.append(poly(pts))
    parts.append(part("Dendrites", " ".join(dend), 36, 130, "receive signals from other neurons"))
    parts.append(part("Axon hillock", "M186 162 L212 170 L186 186 Z", 196, 150, "where the action potential starts"))
    segs, y = [], 178
    for i, x in enumerate((226, 310, 394, 478)):
        segs.append(rrect(x, y - 15, 66, 30, 15))
    parts.append(part("Myelin sheath", " ".join(segs), 270, 150, "insulates and speeds conduction"))
    det.append("M212 178 L560 178")                                            # axon through the sheaths
    parts.append(part("Axon", "M212 174 L560 174 M212 182 L560 182", 540, 214, "carries the impulse away"))
    parts.append(part("Node of Ranvier", " ".join(f"M{x} 160 L{x} 196" for x in (296, 380, 464)), 380, 214, "gaps in the myelin: saltatory conduction"))
    parts.append(part("Schwann cell nucleus", ell(262, 150, 10, 5), 262, 130, "makes myelin in the PNS"))
    parts.append(part("Axon terminals", poly([(560, 178), (590, 150), (612, 134)]) + " " + poly([(560, 178), (600, 178), (626, 178)]) + " " + poly([(560, 178), (590, 206), (612, 222)]) + " " + ell(618, 130, 9, 8) + " " + ell(632, 178, 9, 8) + " " + ell(618, 226, 9, 8), 618, 260, "release neurotransmitter at the synapse"))
    return {"id": "neuron", "title": "Neuron: structure of a myelinated nerve cell", "keywords": ["neuron", "nerve cell", "axon", "dendrite", "myelin", "synapse", "action potential", "nodes of ranvier", "neurophysiology"],
            "viewBox": [0, 20, 660, 300], "parts": parts, "details": det}


# --------------------------------------------------------------------------------------------------------------------------------- brachial plexus
def plexus():
    parts, det = [], []
    X = {"r": 40, "t": 190, "d": 330, "c": 470, "b": 640}
    roots = {"C5": 40, "C6": 100, "C7": 160, "C8": 220, "T1": 280}
    for i, (name, y) in enumerate(roots.items()):
        parts.append(part(f"Root {name}", poly([(X["r"] - 30, y), (X["r"] + 40, y)]), X["r"] - 30, y - 2, ""))
    parts.append(part("Upper trunk (C5, C6)", poly([(80, 40), (150, 70), (X["t"], 70)]) + " " + poly([(80, 100), (150, 70)]), 150, 62, "Erb's point"))
    parts.append(part("Middle trunk (C7)", poly([(80, 160), (X["t"], 160)]), 150, 152, ""))
    parts.append(part("Lower trunk (C8, T1)", poly([(80, 220), (150, 250), (X["t"], 250)]) + " " + poly([(80, 280), (150, 250)]), 150, 262, ""))
    div = [poly([(X["t"], 70), (X["d"] - 50, 40), (X["d"], 40)]), poly([(X["t"], 70), (X["d"] - 50, 100), (X["d"], 100)]), poly([(X["t"], 160), (X["d"] - 50, 130), (X["d"], 130)]), poly([(X["t"], 160), (X["d"] - 50, 190), (X["d"], 190)]),
           poly([(X["t"], 250), (X["d"] - 50, 220), (X["d"], 220)]), poly([(X["t"], 250), (X["d"] - 50, 280), (X["d"], 280)])]
    parts.append(part("Divisions (3 anterior, 3 posterior)", " ".join(div), 260, 120, "behind the clavicle"))
    parts.append(part("Lateral cord", poly([(X["d"], 40), (X["c"] - 60, 60), (X["c"], 60)]) + " " + poly([(X["d"], 100), (X["c"] - 60, 60)]) + " " + poly([(X["d"], 130), (X["c"] - 60, 60)]), 400, 54, "anterior divisions of upper and middle trunks"))
    parts.append(part("Posterior cord", poly([(X["d"], 190), (X["c"] - 40, 170), (X["c"], 170)]) + " " + poly([(X["d"], 100), (X["c"] - 40, 170)]) + " " + poly([(X["d"], 220), (X["c"] - 40, 170)]), 400, 184, "all three posterior divisions"))
    parts.append(part("Medial cord", poly([(X["d"], 280), (X["c"] - 60, 280), (X["c"], 280)]), 400, 296, "anterior division of the lower trunk"))
    br = [("Musculocutaneous nerve", 60, "C5-C7, to biceps, brachialis, coracobrachialis"), ("Axillary nerve", 135, "C5-C6, deltoid and teres minor"), ("Radial nerve", 190, "C5-T1, triceps and all extensors"),
          ("Median nerve", 245, "C6-T1, forearm flexors and LOAF muscles"), ("Ulnar nerve", 300, "C8-T1, intrinsic muscles of the hand")]
    for name, y, note in br:
        src = 60 if y == 60 else 170 if y in (135, 190) else 280
        parts.append(part(name, poly([(X["c"], src), (X["b"] - 80, y), (X["b"], y)]), X["b"] - 4, y - 2, note))
    det.append(poly([(X["c"], 60), (X["b"] - 80, 245), (X["b"], 245)]))           # lateral root of the median nerve
    return {"id": "brachial-plexus", "title": "Brachial plexus: roots, trunks, divisions, cords, branches", "keywords": ["brachial plexus", "erb palsy", "erb's palsy", "klumpke", "plexus of the upper limb", "nerves of the upper limb", "axillary nerve", "radial nerve", "median nerve", "ulnar nerve"],
            "viewBox": [0, 10, 700, 320], "parts": parts, "details": det}


from diagram_systems import SYSTEMS  # noqa: E402

SYSTEM_OF = {"neck": "Head and neck", "heart": "Cardiovascular", "nephron": "Urinary", "lungs": "Respiratory", "neuron": "Nervous", "brachial-plexus": "Nervous"}
BUILD = [neck, heart, nephron, lungs, neuron, plexus] + SYSTEMS

if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for fn in BUILD:
        d = fn()
        d.setdefault("system", SYSTEM_OF.get(d["id"], "Other"))
        target = OUT / f"{d['id']}.json"
        if target.exists() and json.loads(target.read_text()).get("locked"):
            print("kept (edited by faculty)", d["id"])
            continue
        target.write_text(json.dumps(d, indent=1))
        print("built", d["id"], len(d["parts"]), "parts")
    # a contact sheet for checking them by eye
    cards = []
    for fn in BUILD:
        d = fn()
        vb = d["viewBox"]
        body = "".join(f'<path d="{p["d"]}" fill="none" stroke="#16207a" stroke-width="2" stroke-linejoin="round"/>' for p in d["parts"]) + "".join(f'<path d="{x}" fill="none" stroke="#16207a" stroke-width="1.2" opacity=".6"/>' for x in d["details"])
        dots = "".join(f'<circle cx="{p["ax"]}" cy="{p["ay"]}" r="3" fill="#d32f2f"/><text x="{p["ax"] + 5}" y="{p["ay"] - 3}" font-size="10" fill="#d32f2f" font-family="sans-serif">{p["name"][:22]}</text>' for p in d["parts"])
        cards.append(f'<div style="display:inline-block;margin:6px;border:1px solid #ccc"><div style="font:600 13px sans-serif;padding:4px">{d["title"]}</div><svg width="560" height="{int(560 * vb[3] / vb[2])}" viewBox="{vb[0]} {vb[1]} {vb[2]} {vb[3]}">{body}{dots}</svg></div>')
    Path("/private/tmp/claude-501/-Users-vinod-Desktop-VI-brain/work/diagrams_preview.html").write_text("<body style='margin:8px;background:#fff'>" + "".join(cards))
