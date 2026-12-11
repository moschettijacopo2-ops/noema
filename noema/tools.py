"""Accesso agli strumenti esterni opzionali (ffmpeg, tesseract, trascrittori).

Ogni funzione degrada in modo esplicito: se uno strumento manca, il chiamante
riceve None e deve registrare la perdita nel rapporto di perdita.
"""
from __future__ import annotations

import functools
import io
import json
import shutil
import subprocess
from pathlib import Path


@functools.lru_cache(maxsize=None)
def which(name: str) -> str | None:
    return shutil.which(name)


def run(cmd: list[str], timeout: int = 900, input: bytes | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout, input=input)


def ffprobe(path: Path) -> dict | None:
    if not which("ffprobe"):
        return None
    p = run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)], 120)
    if p.returncode != 0:
        return None
    return json.loads(p.stdout or b"{}")


def has_pillow() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except ImportError:
        return False


def image_to_webp(img, max_side: int, quality: int) -> bytes:
    """Ridimensiona un'immagine PIL e la codifica in WebP."""
    from PIL import Image
    im = img.copy()
    if im.mode not in ("RGB", "RGBA"):
        im = im.convert("RGBA" if "A" in im.getbands() else "RGB")
    im.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "WEBP", quality=quality, method=6)
    return buf.getvalue()


def tesseract_langs() -> list[str]:
    if not which("tesseract"):
        return []
    p = run(["tesseract", "--list-langs"], 30)
    return [l.strip() for l in p.stdout.decode(errors="ignore").splitlines()[1:] if l.strip()]


LANG_TESS = {"it": "ita", "en": "eng", "fr": "fra", "de": "deu", "es": "spa"}


def ocr_image(img, lang_hint: str | None = None) -> tuple[str, float] | None:
    """OCR con tesseract. Ritorna (testo, confidenza media 0-100) o None se tesseract non c'è."""
    if not which("tesseract"):
        return None
    avail = set(tesseract_langs())
    langs = [l for l in ("ita", "eng", "fra", "deu", "spa") if l in avail]
    if lang_hint and LANG_TESS.get(lang_hint) in avail:
        langs = [LANG_TESS[lang_hint]] + [l for l in langs if l != LANG_TESS[lang_hint]][:1]
    langs = langs[:2] or ["eng"]
    from PIL import Image
    im = img.convert("L")
    if max(im.size) < 1000:  # tesseract funziona meglio su immagini grandi
        f = 1000 / max(im.size)
        im = im.resize((int(im.width * f), int(im.height * f)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    p = run(["tesseract", "stdin", "stdout", "-l", "+".join(langs), "tsv"], 300, input=buf.getvalue())
    if p.returncode != 0:
        return None
    lines: dict[tuple, list[str]] = {}
    confs = []
    for row in p.stdout.decode("utf-8", errors="ignore").splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12 or not cols[11].strip():
            continue
        try:
            conf = float(cols[10])
        except ValueError:
            continue
        if conf < 35:
            continue
        confs.append(conf)
        lines.setdefault((cols[2], cols[3], cols[4]), []).append(cols[11])
    text = "\n".join(" ".join(ws) for ws in lines.values())
    return text.strip(), (sum(confs) / len(confs) if confs else 0.0)


def transcriber_available() -> str | None:
    """Nome del motore di trascrizione locale disponibile, se presente."""
    try:
        import faster_whisper  # noqa: F401
        return "faster-whisper"
    except ImportError:
        pass
    try:
        import whisper  # noqa: F401
        return "openai-whisper"
    except ImportError:
        pass
    return None


def transcribe(path: Path, language: str | None = None, model: str = "small") -> dict | None:
    """Trascrive un file audio/video. Ritorna {language, segments:[{start,end,text}]} o None."""
    engine = transcriber_available()
    if engine == "faster-whisper":
        from faster_whisper import WhisperModel
        m = WhisperModel(model, device="auto", compute_type="int8")
        segs, info = m.transcribe(str(path), language=language, vad_filter=True)
        return {"engine": f"faster-whisper/{model}", "language": info.language,
                "segments": [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs]}
    if engine == "openai-whisper":
        import whisper
        m = whisper.load_model(model)
        r = m.transcribe(str(path), language=language)
        return {"engine": f"openai-whisper/{model}", "language": r.get("language"),
                "segments": [{"start": round(s["start"], 2), "end": round(s["end"], 2), "text": s["text"].strip()}
                             for s in r["segments"]]}
    return None


def parse_subtitles(text: str) -> list[dict]:
    """Parser SRT/WebVTT -> segmenti {start, end, text}."""
    import re
    ts = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[\.,](\d{1,3})")

    def sec(m) -> float:
        h = int(m.group(1) or 0)
        return h * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4).ljust(3, "0")) / 1000

    segs = []
    for block in re.split(r"\n\s*\n", text.replace("\r", "")):
        lines = [l for l in block.strip().splitlines() if l.strip()]
        for i, l in enumerate(lines):
            if "-->" in l:
                a, b = l.split("-->", 1)
                ma, mb = ts.search(a), ts.search(b)
                if ma and mb:
                    body = " ".join(re.sub(r"<[^>]+>", "", x) for x in lines[i + 1:]).strip()
                    if body:
                        segs.append({"start": round(sec(ma), 2), "end": round(sec(mb), 2), "text": body})
                break
    return segs


def fmt_time(t: float | None) -> str:
    if t is None:
        return ""
    t = max(0.0, float(t))
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    return f"{h:d}:{m:02d}:{s:02d}" if h else f"{m:d}:{s:02d}"
