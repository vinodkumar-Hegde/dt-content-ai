"""Configuration. Everything the brain remembers lives under `memory_path`.

Edit brain.config.json (next to pyproject.toml) or set the BRAIN_MEMORY_PATH
environment variable to move the brain's memory somewhere else.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_FILE = ROOT / "brain.config.json"

DEFAULTS = {
    # Where all memory is stored (SQLite database, media, voices, models).
    "memory_path": str(ROOT / "memory"),
    "ollama_url": "http://localhost:11434",
    # Deep reasoning (prefrontal cortex): answers, decisions, consolidation.
    "reason_model": "qwen2.5:14b",
    # Background tagging and routing. Same as reason_model by default: on a 24 GB machine two
    # large models do not fit in RAM together and Ollama would swap them on every call
    # (many seconds each time). With more free RAM, a small model here (gemma3:4b) is faster.
    "fast_model": "gemma3:4b",
    # Everyday answers in the Ask tab. A small model answers about 3x faster than the reasoning
    # model; tick "Think deeper" in the UI to use reason_model for a single question.
    "answer_model": "gemma3:4b",
    # Sight (visual cortex). Must be a vision-capable model.
    "vision_model": "gemma3:4b",
    # Context window (tokens) for the reasoning model and for the fast/vision model.
    "reason_ctx": 8192,
    "fast_ctx": 6144,
    # Embeddings: the "neural code" a memory is stored in.
    "embed_model": "nomic-embed-text",
    # Hearing (faster-whisper model size: tiny, base, small, medium, large-v3).
    "whisper_model": "small",
    # Voice (Piper voice name).
    "piper_voice": "en_US-lessac-medium",
    # Voice per language (Piper voice names). Piper has no Indian-English voice, so "en-IN"
    # uses a British one; Hindi has pratham (male), priyamvada (female) and rohan (male).
    "voices": {"en": {"female": "en_US-lessac-medium", "male": "en_US-ryan-medium"},
               "en-IN": {"female": "en_GB-jenny_dioco-medium", "male": "en_GB-alan-medium"},
               "hi": {"female": "hi_IN-priyamvada-medium", "male": "hi_IN-pratham-medium"}},
    # 3D anatomy models in lessons. Off: lessons use 2D drawings and library images.
    "use_3d": False,
    "host": "127.0.0.1",
    "port": 7700,
    # Minutes of idleness before the brain reflects on its own. 0 disables.
    "auto_reflect_minutes": 30,
}


def load() -> dict:
    cfg = dict(DEFAULTS)
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text()))
        except json.JSONDecodeError as e:
            raise SystemExit(f"brain.config.json is not valid JSON: {e}")
    else:
        CONFIG_FILE.write_text(json.dumps(DEFAULTS, indent=2) + "\n")
    if os.environ.get("BRAIN_PORT"):
        cfg["port"] = int(os.environ["BRAIN_PORT"])
    if os.environ.get("BRAIN_MEMORY_PATH"):
        cfg["memory_path"] = os.environ["BRAIN_MEMORY_PATH"]
    path = Path(cfg["memory_path"]).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    cfg["memory_path"] = str(path)
    for sub in ("", "media", "voices", "models"):
        (path / sub).mkdir(parents=True, exist_ok=True)
    return cfg


CFG = load()
MEMORY = Path(CFG["memory_path"])
