"""Specialist scan models, run in a process of their own.

    python -m brain.scanlab chest /path/a.jpg /path/b.jpg ...      → one JSON line per image

The app never imports PyTorch itself: figlab starts this file as a separate program for a batch of images and reads its answers.
So the app starts and runs the same whether or not the scan libraries are installed, and a model that crashes cannot take the app down.

Tasks so far:

  chest    chest X-ray findings. Images are prepared with MONAI transforms and read by the TorchXRayVision DenseNet-121
           ("densenet121-res224-all": trained on NIH ChestX-ray14, CheXpert, MIMIC-CXR, PadChest and others; 18 findings).

What comes out is a probability per finding, from a research model, on a picture printed in a book (cropped, annotated, small).
It is a second opinion for the admin's screen and a source of candidate features. It is never shown to a student as a diagnosis:
figlab asks a finding only when the book's own words for that figure say the same.

To add a task: write a function like chest() and register it in TASKS. MONAI bundles (monai.bundle.download) fit here.
"""
from __future__ import annotations

import json
import sys

MODEL = {"chest": "TorchXRayVision DenseNet-121 (all datasets), prepared with MONAI"}
PLAIN = {"Atelectasis": "Collapse of part of the lung (atelectasis)", "Consolidation": "Consolidation", "Infiltration": "Infiltrate", "Pneumothorax": "Pneumothorax", "Edema": "Pulmonary oedema",
         "Emphysema": "Emphysema", "Fibrosis": "Fibrosis", "Effusion": "Pleural effusion", "Pneumonia": "Pneumonia", "Pleural_Thickening": "Pleural thickening", "Cardiomegaly": "Enlarged heart (cardiomegaly)",
         "Nodule": "Nodule", "Mass": "Mass", "Hernia": "Hernia", "Lung Lesion": "Lung lesion", "Fracture": "Fracture", "Lung Opacity": "Lung opacity", "Enlarged Cardiomediastinum": "Widened mediastinum"}


def chest(paths: list[str]):
    import numpy as np
    import torch
    import torchxrayvision as xrv
    from monai.transforms import Compose, EnsureChannelFirst, Resize, ScaleIntensityRange
    from PIL import Image

    prep = Compose([EnsureChannelFirst(channel_dim="no_channel"), ScaleIntensityRange(a_min=0, a_max=255, b_min=-1024, b_max=1024, clip=True), Resize((224, 224), mode="bilinear")])
    model = xrv.models.DenseNet(weights="densenet121-res224-all")
    model.eval()
    for p in paths:
        try:
            im = Image.open(p).convert("L")
            side = min(im.size)                                   # the model was trained on square, centred films
            left, top = (im.width - side) // 2, (im.height - side) // 2
            arr = np.asarray(im.crop((left, top, left + side, top + side)), dtype=np.float32)
            x = torch.as_tensor(prep(arr)).float()[None]
            with torch.no_grad():
                out = model(x)[0].tolist()
            found = sorted(({"name": PLAIN.get(n, n), "p": round(float(v), 2)} for n, v in zip(model.pathologies, out) if n), key=lambda f: -f["p"])
            yield {"path": p, "task": "chest", "model": MODEL["chest"], "findings": found[:6]}
        except Exception as e:
            yield {"path": p, "task": "chest", "error": f"{e.__class__.__name__}: {e}"[:160]}


TASKS = {"chest": chest}


def available() -> dict:
    """Which tasks can run on this machine (their libraries are installed)."""
    import importlib.util as u
    have = all(u.find_spec(m) for m in ("torch", "monai", "torchxrayvision"))
    return {"chest": bool(have)}


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "available":
        print(json.dumps(available()))
        sys.exit(0)
    if len(sys.argv) < 3 or sys.argv[1] not in TASKS:
        print("usage: python -m brain.scanlab <chest|available> image ...", file=sys.stderr)
        sys.exit(2)
    for row in TASKS[sys.argv[1]](sys.argv[2:]):
        print(json.dumps(row), flush=True)
