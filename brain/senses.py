"""Senses and voice: reading (files), sight (images), hearing (speech-to-text), speaking (text-to-speech).

All models are open source and run on this machine:
  sight    a vision model through Ollama
  hearing  faster-whisper (Whisper weights, MIT)
  voice    Piper neural TTS
Speech models are downloaded once into <memory_path>/models and <memory_path>/voices.
"""
from __future__ import annotations

import asyncio
import io
import re
import tempfile
import wave
from html.parser import HTMLParser
from pathlib import Path

from . import llm
from .config import CFG, MEMORY

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".log", ".csv", ".tsv", ".json", ".jsonl", ".yaml", ".yml", ".xml",
            ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".go", ".rs", ".c", ".cpp", ".h", ".rb", ".php", ".sh",
            ".sql", ".toml", ".ini", ".cfg", ".tex", ".org", ".swift", ".kt"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".webm", ".flac", ".aac", ".mp4", ".mov"}


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.out: list[str] = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript"):
            self.skip += 1
        if tag in ("p", "br", "div", "li", "h1", "h2", "h3", "h4", "tr"):
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def kind_of(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext in IMAGE_EXT:
        return "image"
    if ext in AUDIO_EXT:
        return "audio"
    if ext == ".pdf" or ext in (".html", ".htm") or ext in TEXT_EXT or not ext:
        return "text"
    return "unknown"


def read_text(filename: str, raw: bytes) -> str:
    """Extract plain text from a document."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(io.BytesIO(raw))
        pages = [(p.extract_text() or "").strip() for p in reader.pages]
        text = "\n\n".join(p for p in pages if p)
        if not text.strip():
            raise ValueError("This PDF has no extractable text (it is probably scanned images).")
        return text
    text = raw.decode("utf-8-sig", errors="replace")
    if "\x00" in text[:2000]:
        raise ValueError("This looks like a binary file, not text.")
    if ext in (".html", ".htm"):
        p = _HTMLText()
        p.feed(text)
        text = re.sub(r"\n\s*\n\s*", "\n\n", "".join(p.out))
    return text.strip()


# ------------------------------------------------------------------------ sight
SEE_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "objects": {"type": "array", "items": {"type": "string"}},
        "visible_text": {"type": "string"},
        "notable": {"type": "string"},
    },
    "required": ["description", "objects", "visible_text", "notable"],
}


async def see(image: bytes, hint: str = "") -> dict:
    """Visual cortex: turn an image into a description the brain can remember."""
    prompt = ("Look carefully at this image and report what is actually there.\n"
              "description: 2 to 4 factual sentences: the scene, the people or things in it, what is happening, the setting.\n"
              "objects: the distinct things you can see (up to 12).\n"
              "visible_text: any text you can read, transcribed exactly; empty string if none.\n"
              "notable: one sentence on anything unusual, important or worth remembering; empty string if nothing.\n"
              "Do not guess identities of people. Do not invent details you cannot see."
              + (f"\nThe person showing it says: {hint}" if hint else ""))
    return await llm.chat_json(prompt, SEE_SCHEMA, model=CFG["vision_model"], images=[image], max_tokens=600)


def describe_sight(seen: dict, hint: str = "") -> str:
    parts = [f"Saw an image{' (' + hint + ')' if hint else ''}: {seen.get('description', '').strip()}"]
    if seen.get("objects"):
        parts.append("Objects: " + ", ".join(str(o) for o in seen["objects"][:12]) + ".")
    if seen.get("visible_text", "").strip():
        parts.append(f'Text in the image: "{seen["visible_text"].strip()[:600]}"')
    if seen.get("notable", "").strip():
        parts.append("Notable: " + seen["notable"].strip())
    return "\n".join(parts)


# ---------------------------------------------------------------------- hearing
_whisper = None
_whisper_lock = asyncio.Lock()


def _decode(path: str):
    """Decode any audio/video file to 16 kHz mono float32 (what Whisper expects)."""
    import av
    import numpy as np
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    parts = []
    with av.open(path) as container:
        if not container.streams.audio:
            raise ValueError("That file has no audio track.")
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                parts.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):
            parts.append(out.to_ndarray().reshape(-1))
    if not parts:
        raise ValueError("The recording is empty.")
    return np.concatenate(parts).astype(np.float32) / 32768.0


def _load_whisper():
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        _whisper = WhisperModel(CFG["whisper_model"], device="cpu", compute_type="int8",
                                download_root=str(MEMORY / "models"))
    return _whisper


HEAR_HINT = {
    "en": "A medical student asks a question about anatomy, physiology, pathology or pharmacology.",
    "en-IN": "An Indian medical student preparing for NEET PG asks a question about anatomy, physiology, pathology or pharmacology.",
    "hi": "एक मेडिकल छात्र एनाटॉमी, फिजियोलॉजी, पैथोलॉजी या फार्माकोलॉजी के बारे में सवाल पूछता है।",
}


def _transcribe(path: str, lang: str = "en") -> dict:
    audio = _decode(path)
    segments, info = _load_whisper().transcribe(
        audio, vad_filter=True, beam_size=2, condition_on_previous_text=False,
        language="hi" if lang == "hi" else "en", initial_prompt=HEAR_HINT.get(lang, HEAR_HINT["en"]))
    text = " ".join(s.text.strip() for s in segments).strip()
    return {"text": text, "language": info.language, "duration": round(len(audio) / 16000, 1)}


async def hear(audio: bytes, suffix: str = ".webm", lang: str = "en") -> dict:
    """Auditory cortex: speech to text. The first call downloads the Whisper model."""
    with tempfile.NamedTemporaryFile(suffix=suffix, dir=MEMORY / "media", delete=True) as f:
        f.write(audio)
        f.flush()
        async with _whisper_lock:
            return await asyncio.to_thread(_transcribe, f.name, lang)


# ------------------------------------------------------------------------ voice
_voice = None
_voice_lock = asyncio.Lock()


def clean_for_speech(text: str) -> str:
    text = re.sub(r"\[[^\]\n]{0,14}\]", "", text)         # citations
    if re.search(r"[\u0900-\u097F]", text):                # Hindi: the voice cannot read Latin asides like "(pancreas)"
        text = re.sub(r"\([^)]*[A-Za-z][^)]*\)", "", text)
    text = re.sub(r"```.*?```", " code omitted. ", text, flags=re.S)
    text = re.sub(r"[*_`#>|]", "", text)
    text = re.sub(r"^\s*[-•]\s+", "", text, flags=re.M)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:1800]


_voices: dict = {}


def voice_name(lang: str, gender: str = "female") -> str:
    voices = CFG.get("voices") or {}
    v = voices.get(lang) or voices.get("en") or CFG["piper_voice"]
    if isinstance(v, dict):
        v = v.get(gender) or v.get("female") or next(iter(v.values()))
    return v


def _synthesize(text: str, lang: str = "en", gender: str = "female") -> bytes:
    name = voice_name(lang, gender)
    if name not in _voices:
        from piper import PiperVoice
        from piper.download_voices import download_voice
        vdir = MEMORY / "voices"
        if not (vdir / f"{name}.onnx").exists():
            download_voice(name, vdir)
        _voices[name] = PiperVoice.load(str(vdir / f"{name}.onnx"))
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        _voices[name].synthesize_wav(text, w)
    return buf.getvalue()


async def speak(text: str, lang: str = "en", gender: str = "female") -> bytes:
    """Broca's area: text to a WAV waveform. The first call in a language downloads its voice."""
    text = clean_for_speech(text)
    if not text:
        raise ValueError("Nothing to say.")
    async with _voice_lock:
        return await asyncio.to_thread(_synthesize, text, lang, gender)


def _preload() -> None:
    for lang in ("en", "en-IN", "hi"):
        try:
            _synthesize("Ready." if lang != "hi" else "तैयार।", lang)
        except Exception:
            pass
    try:
        _load_whisper()
    except Exception:
        pass


async def preload() -> None:
    """Load the voices and the hearing model at startup (downloading them once if needed)."""
    await asyncio.to_thread(_preload)


def status() -> dict:
    return {"voice_ready": (MEMORY / "voices" / f"{voice_name('en')}.onnx").exists(),
            "hearing_ready": any(CFG["whisper_model"] in p.name for p in (MEMORY / "models").iterdir()),
            "whisper_model": CFG["whisper_model"], "voices": CFG.get("voices")}


REGIONS = ["top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right", "whole"]


async def explain_image(image: bytes, question: str = "") -> dict:
    """Visual cortex, teaching mode: break an image into findings a tutor can point at and explain.
    Uses a plain line format: small vision models run away when forced into nested JSON."""
    prompt = ("You are a medical educator. A student shows you this image and wants it explained. It may be an X-ray, CT, ECG, "
              "histology slide, clinical photograph, anatomy diagram, graph, or a screenshot of an exam question.\n"
              "Answer in exactly this line format and nothing else:\n"
              "TYPE: <what kind of image it is>\n"
              "TITLE: <a short title, at most 6 words>\n"
              "QUESTION: <yes if the image is mainly a written exam question with answer options, otherwise no>\n"
              "FINDING: <label, at most 4 words> | <where it is: one of " + ", ".join(REGIONS) + "> | <what you say aloud: 1 or 2 "
              "short sentences on what it is and why it matters>\n"
              "(3 to 5 FINDING lines, in the order a teacher would point them out)\n"
              "TAKEAWAY: <one sentence: the overall impression or the key learning point>\n"
              "Only describe what is actually visible. If you cannot tell what something is, or the image is not clear enough "
              "to interpret reliably, say that plainly instead of guessing."
              + (f"\nThe student asks: {question}" if question else ""))
    text = await llm.chat(prompt, model=CFG["vision_model"], images=[image], temperature=0.2, max_tokens=700)
    out = {"image_type": "image", "title": "", "is_exam_question": False, "question_text": "", "findings": [], "takeaway": ""}
    for line in text.splitlines():
        m = re.match(r"^\W*(TYPE|TITLE|QUESTION|FINDING|TAKEAWAY)\s*\d*\s*[:\-]\s*(.+)$", line.strip().replace("**", ""), re.I)
        if not m:
            continue
        key, val = m.group(1).upper(), m.group(2).strip()
        if key == "TYPE":
            out["image_type"] = val[:60]
        elif key == "TITLE":
            out["title"] = val[:70]
        elif key == "QUESTION":
            out["is_exam_question"] = val.lower().startswith("y")
        elif key == "TAKEAWAY":
            out["takeaway"] = val
        elif key == "FINDING" and len(out["findings"]) < 5:
            f = [x.strip() for x in val.split("|")]
            if len(f) >= 3 and len(f[-1]) > 8:
                region = f[1].lower().replace("center", "centre")
                out["findings"].append({"label": f[0][:40], "region": region if region in REGIONS else "whole", "say": f[-1]})
    if out["is_exam_question"]:
        out["question_text"] = await llm.chat(
            "Transcribe the exam question in this image exactly: the question, then every option on its own line as "
            "A. B. C. D. Output only the transcription.", model=CFG["vision_model"], images=[image], temperature=0, max_tokens=500)
    if not out["findings"] and not out["question_text"]:
        raise llm.LLMError("I could not make out enough in that image to explain it.")
    return out
