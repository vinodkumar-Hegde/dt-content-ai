"""Image analysis for teaching pictures: what it is, which organ or region, what it is for, and its measurable properties.

Two parts:
  * properties  measured directly from the pixels and file (size, format, colour or greyscale, contrast, DICOM tags if present)
  * reading     the local vision model names the image type, organ / region, visible structures and the teaching purpose

MONAI (medical imaging deep learning: segmentation, classification on CT/MRI/X-ray) is not installed here. `engine()` reports that
honestly, and `segment()` is the single place a MONAI bundle would be plugged in; nothing in the app depends on it.
"""
from __future__ import annotations

import io
import json

from . import llm
from .config import CFG

SCHEMA = {
    "type": "object",
    "properties": {
        "image_type": {"type": "string", "enum": ["diagram", "photograph", "radiograph (X-ray)", "CT", "MRI", "ultrasound", "ECG / tracing", "histology slide", "microbiology / smear", "gross specimen", "clinical sign photo", "chart / table", "other"]},
        "organ_or_region": {"type": "string"},
        "system": {"type": "string"},
        "title": {"type": "string"},
        "structures": {"type": "array", "items": {"type": "string"}},
        "view_or_plane": {"type": "string"},
        "purpose": {"type": "string"},
        "key_points": {"type": "array", "items": {"type": "string"}},
        "visible_text": {"type": "string"},
        "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
    },
    "required": ["image_type", "organ_or_region", "system", "title", "structures", "view_or_plane", "purpose", "key_points", "visible_text", "confidence"],
}


def engine() -> dict:
    try:
        import monai  # noqa: F401
        return {"monai": True, "note": "MONAI is installed."}
    except Exception:
        return {"monai": False, "note": "MONAI is not installed; the local vision model reads the picture. Segmentation of CT/MRI needs a MONAI bundle."}


def properties(data: bytes, filename: str = "") -> dict:
    """Facts measured from the file itself."""
    out: dict = {"file": filename, "bytes": len(data)}
    if data[:4] == b"DICM" or data[128:132] == b"DICM":
        out["format"] = "DICOM"
        try:
            import pydicom
            ds = pydicom.dcmread(io.BytesIO(data), stop_before_pixels=True)
            for k in ("Modality", "BodyPartExamined", "StudyDescription", "SeriesDescription", "PatientSex", "Rows", "Columns", "SliceThickness", "ViewPosition"):
                if getattr(ds, k, None) not in (None, ""):
                    out[k] = str(getattr(ds, k))
        except Exception:
            out["dicom_note"] = "DICOM file; install pydicom to read its tags."
        return out
    try:
        from PIL import Image, ImageStat
        im = Image.open(io.BytesIO(data))
        out.update(format=im.format, width=im.width, height=im.height, mode=im.mode, megapixels=round(im.width * im.height / 1e6, 2), aspect=round(im.width / max(1, im.height), 2))
        rgb = im.convert("RGB").resize((160, int(160 * im.height / max(1, im.width)) or 1))
        st = ImageStat.Stat(rgb)
        spread = max(abs(st.mean[0] - st.mean[1]), abs(st.mean[1] - st.mean[2]), abs(st.mean[0] - st.mean[2]))
        grey = rgb.convert("L")
        gs = ImageStat.Stat(grey)
        out["colour"] = "greyscale" if spread < 6 else "colour"
        out["brightness"] = round(gs.mean[0] / 255, 2)
        out["contrast"] = round(gs.stddev[0] / 128, 2)
        h = grey.histogram()
        out["dark_fraction"] = round(sum(h[:40]) / max(1, sum(h)), 2)
    except Exception as e:  # noqa: BLE001
        out["error"] = f"Could not read the picture ({e.__class__.__name__})."
    return out


async def analyze(data: bytes, filename: str = "", hint: str = "") -> dict:
    props = properties(data, filename)
    if props.get("error"):
        return {"properties": props, "engine": engine(), "reading": None, "error": props["error"]}
    clue = ""
    if props.get("colour") == "greyscale" and props.get("dark_fraction", 0) > .3:
        clue = "The picture is greyscale with a dark background, so it may be a radiograph, CT, MRI or ultrasound. "
    prompt = ("You are a medical teacher looking at a picture used to teach Indian MBBS / NEET PG students. " + clue +
              "Describe only what is really visible; never invent details. Answer with exactly these lines and nothing else:\n"
              "TYPE: one of diagram, photograph, radiograph (X-ray), CT, MRI, ultrasound, ECG / tracing, histology slide, microbiology / smear, gross specimen, clinical sign photo, chart / table, other\n"
              "ORGAN: the organ or body region shown\nSYSTEM: the body system\nTITLE: a short title a teacher would give it\n"
              "STRUCTURES: up to 10 structures you can see or that are labelled, separated by semicolons\n"
              "VIEW: the view, projection or section plane, or none\nPURPOSE: one sentence on what a student learns from this picture\n"
              "POINTS: 3 to 5 short teaching points separated by semicolons\nTEXT: any text or labels you can read, or none\n"
              "CONFIDENCE: high, medium or low (low if you are unsure of the organ or type)" + (f"\nThe uploader says: {hint}" if hint else ""))
    try:
        raw = await llm.chat(prompt, model=CFG["vision_model"], images=[data], temperature=0, max_tokens=450)
    except llm.LLMError as e:
        return {"properties": props, "engine": engine(), "reading": None, "error": str(e)}
    f: dict[str, str] = {}
    for ln in raw.splitlines():
        k, _, v = ln.partition(":")
        if v.strip() and k.strip().upper() in ("TYPE", "ORGAN", "SYSTEM", "TITLE", "STRUCTURES", "VIEW", "PURPOSE", "POINTS", "TEXT", "CONFIDENCE"):
            f[k.strip().upper()] = v.strip().strip("*").strip()
    split = lambda t: [x.strip(" .") for x in (t or "").split(";") if x.strip(" .") and x.strip().lower() != "none"][:12]
    none = lambda t: "" if (t or "").strip().lower() in ("none", "n/a", "") else t
    if not f.get("ORGAN") and not f.get("TITLE"):
        return {"properties": props, "engine": engine(), "reading": None, "error": "The model could not describe this picture. Try a clearer image."}
    reading = {"image_type": f.get("TYPE", "other"), "organ_or_region": f.get("ORGAN", ""), "system": f.get("SYSTEM", ""), "title": f.get("TITLE", f.get("ORGAN", "")),
               "structures": split(f.get("STRUCTURES", "")), "view_or_plane": none(f.get("VIEW", "")), "purpose": f.get("PURPOSE", ""), "key_points": split(f.get("POINTS", "")),
               "visible_text": none(f.get("TEXT", "")), "confidence": (f.get("CONFIDENCE", "medium").lower().split() or ["medium"])[0].strip(".,")}
    return {"properties": props, "engine": engine(), "reading": reading,
            "caution": "Read by an AI model for teaching. It is not a diagnosis and must be checked by faculty before it is used as verified content."}


async def segment(data: bytes) -> dict | None:
    """Hook for a MONAI bundle (e.g. spleen / lung / organ segmentation). Returns None when MONAI is not installed."""
    if not engine()["monai"]:
        return None
    return None
