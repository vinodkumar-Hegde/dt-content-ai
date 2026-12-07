"""Seeds the study modules through the running server (http://127.0.0.1:7700):

1. the Anatomy outline down to subtopic level (names only, as drafts for faculty to fill in the content editor);
2. the draft content gathered for Anatomy > Upper limb from content/modules/anatomy/upper-limb/*.json, with its images.

Safe to run again: existing subtopics are matched by name and their content is replaced by the files.
"""
import json
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path

B = "http://127.0.0.1:7700"
ROOT = Path(__file__).resolve().parent.parent
T = lambda s: [x.strip() for x in s.split(";") if x.strip()]

ANATOMY = {
    "General anatomy": T("Anatomical terms, planes and movements; Bones and cartilage; Joints; Muscles and fascia; Blood vessels and lymphatic system; Organisation of the nervous system; Skin and superficial fascia"),
    "Upper limb": [],          # filled from the content files below, in file order
    "Lower limb": T("Bones of the lower limb; Front and medial side of the thigh; Gluteal region and back of the thigh; Hip joint; Popliteal fossa and knee joint; Compartments of the leg; Ankle, foot and arches; Nerves, vessels and nerve injuries of the lower limb; Venous and lymphatic drainage"),
    "Thorax": T("Thoracic cage and intercostal spaces; Pleura and lungs; Mediastinum; Pericardium and heart; Coronary circulation and conducting system; Great vessels, azygos system and thoracic duct; Diaphragm; Oesophagus and trachea"),
    "Abdomen and pelvis": T("Anterior abdominal wall and inguinal canal; Peritoneum; Stomach, spleen and coeliac trunk; Small and large intestine; Liver, biliary system and portal vein; Pancreas and duodenum; Kidney, ureter and suprarenal gland; Posterior abdominal wall; Pelvic wall and perineum; Urinary bladder and urethra; Male reproductive organs; Female reproductive organs; Rectum and anal canal"),
    "Head and neck": T("Scalp and face; Parotid region; Triangles of the neck; Thyroid gland and deep structures of the neck; Cranial cavity and dural venous sinuses; Orbit; Temporal and infratemporal regions; Submandibular region; Oral cavity, tongue and palate; Pharynx; Nose and paranasal sinuses; Larynx; Ear; Cranial nerves"),
    "Neuroanatomy": T("Meninges and cerebrospinal fluid; Spinal cord; Medulla oblongata; Pons; Midbrain; Cerebellum; Thalamus and hypothalamus; Cerebral hemispheres and functional areas; White matter and internal capsule; Basal ganglia and limbic system; Ventricular system; Blood supply of the brain; Cranial nerve nuclei"),
    "Histology": T("Epithelium and glands; Connective tissue, cartilage and bone; Muscle tissue; Nervous tissue; Blood vessels and lymphoid organs; Skin; Respiratory system; Gastrointestinal tract; Liver, gall bladder and pancreas; Urinary system; Reproductive systems; Endocrine glands; Eye and ear"),
    "Embryology": T("Gametogenesis and fertilisation; First three weeks of development; Embryonic folding and fetal membranes; Placenta and twinning; Pharyngeal arches; Face and palate; Cardiovascular system; Respiratory system; Gastrointestinal tract; Urogenital system; Nervous system; Teratogenesis"),
    "Genetics": T("Chromosomes and karyotyping; Patterns of inheritance; Chromosomal abnormalities; Prenatal diagnosis and genetic counselling"),
    "Radiological and surface anatomy": T("Principles of imaging; Radiological anatomy of the limbs; Radiological anatomy of thorax and abdomen; Radiological anatomy of head and neck; Surface marking and living anatomy"),
}


def call(path, method="GET", body=None):
    r = urllib.request.Request(B + path, method=method, data=json.dumps(body).encode() if body is not None else None, headers={"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(r, timeout=120))


def existing(topic):
    return {s["name"]: s for s in call(f"/api/admin/modules?subject=Anatomy&topic={urllib.parse.quote(topic)}")}


def ensure(topic, name, have):
    return have[name]["id"] if name in have else call("/api/admin/modules", "POST", {"subject": "Anatomy", "topic": topic, "name": name})["id"]


def main():
    made = 0
    for topic, names in ANATOMY.items():
        have = existing(topic)
        for n in names:
            if n not in have:
                ensure(topic, n, have)
                made += 1
    print("outline: created", made, "subtopics")

    folder = ROOT / "content" / "modules" / "anatomy" / "upper-limb"
    have = existing("Upper limb")
    for pos, f in enumerate(sorted(folder.glob("*.json"))):
        data = json.loads(f.read_text())
        sid = ensure("Upper limb", data["name"], have)
        blocks = []
        for b in data["blocks"]:
            if b.get("kind") == "image":
                src = folder / b["file"]
                if not src.exists():
                    print("  missing image, skipped:", b["file"])
                    continue
                up = json.loads(subprocess.run(["curl", "-s", "-F", f"file=@{src}", B + "/api/admin/media"], capture_output=True, text=True).stdout)
                b = {**b, "file": up["file"]}
            blocks.append(b)
        out = call(f"/api/admin/modules/{sid}", "PUT", {"name": data["name"], "status": "published", "pos": pos, "blocks": blocks, "sources": data.get("sources", [])})
        kinds = [b["kind"] for b in out["blocks"]]
        print(f"  {f.name}: {data['name']} -> {kinds.count('text')} text, {kinds.count('image')} images ({sum(len(b.get('annotations', [])) for b in out['blocks'] if b['kind'] == 'image')} pins), {kinds.count('qa')} questions")


if __name__ == "__main__":
    sys.exit(main())
