"""Analizzatore immagini: metadati EXIF, palette, luminosità, OCR, anteprime."""
from __future__ import annotations

import colorsys
from pathlib import Path

from .. import tools
from .base import Analysis, Asset, Context

COLOR_NAMES = {
    "nero": (20, 20, 20), "grigio scuro": (70, 70, 70), "grigio": (128, 128, 128), "grigio chiaro": (190, 190, 190),
    "bianco": (245, 245, 245), "rosso": (200, 30, 30), "rosso scuro": (120, 20, 20), "arancione": (240, 140, 30),
    "giallo": (240, 220, 40), "beige": (220, 200, 160), "marrone": (120, 80, 40), "marrone chiaro": (160, 115, 80), "tortora": (165, 145, 125), "ocra": (200, 150, 60),
    "terracotta": (190, 90, 60), "crema": (240, 230, 200), "grigio azzurro": (130, 150, 170), "verde": (40, 160, 50),
    "verde scuro": (20, 80, 30), "verde oliva": (110, 120, 50), "azzurro": (110, 180, 230), "blu": (30, 70, 190),
    "blu scuro": (20, 30, 90), "turchese": (40, 190, 180), "viola": (130, 50, 160), "rosa": (240, 150, 180),
    "magenta": (210, 40, 150), "color pelle": (225, 180, 150),
}


def color_name(rgb: tuple[int, int, int]) -> str:
    return min(COLOR_NAMES, key=lambda n: sum((a - b) ** 2 for a, b in zip(rgb, COLOR_NAMES[n])))


def palette(img, n: int = 6) -> list[dict]:
    im = img.convert("RGB")
    im.thumbnail((200, 200))
    q = im.quantize(colors=n, method=2)
    pal = q.getpalette()[: n * 3]
    counts = sorted(q.getcolors(), reverse=True)
    total = sum(c for c, _ in counts)
    out = []
    for c, idx in counts:
        rgb = tuple(pal[idx * 3: idx * 3 + 3])
        out.append({"hex": "#%02x%02x%02x" % rgb, "name": color_name(rgb), "share": round(c / total, 3)})
    return out


def color_grid(img, cols: int = 8) -> list[str]:
    """Griglia di colori medi (8xN): una 'impronta visiva' minuscola per ricostruzioni schematiche."""
    from PIL import Image
    im = img.convert("RGB")
    rows = max(1, round(cols * im.height / im.width))
    small = im.resize((cols, rows), Image.Resampling.BOX)
    return ["#%02x%02x%02x" % small.getpixel((x, y)) for y in range(rows) for x in range(cols)]


def _exif(img) -> dict:
    out = {}
    try:
        from PIL import ExifTags
        ex = img.getexif()
        for k, v in ex.items():
            name = ExifTags.TAGS.get(k, str(k))
            if name in ("Make", "Model", "DateTime", "Software", "Artist", "Copyright", "ImageDescription",
                        "Orientation"):
                out[name] = str(v).strip("\x00 ")
        sub = ex.get_ifd(0x8769)
        for k, v in sub.items():
            name = ExifTags.TAGS.get(k, str(k))
            if name in ("DateTimeOriginal", "ExposureTime", "FNumber", "ISOSpeedRatings", "FocalLength",
                        "LensModel"):
                out[name] = str(v)
        gps = ex.get_ifd(0x8825)
        if gps and 2 in gps and 4 in gps:
            def deg(v):
                d, m, s = (float(x) for x in v)
                return d + m / 60 + s / 3600
            lat = deg(gps[2]) * (-1 if gps.get(1) == "S" else 1)
            lon = deg(gps[4]) * (-1 if gps.get(3) == "W" else 1)
            out["GPS"] = {"lat": round(lat, 6), "lon": round(lon, 6)}
    except Exception:  # noqa: BLE001
        pass
    return out


def describe_visual(w: int, h: int, pal: list[dict], bright: float, sat: float, ocr_text: str) -> str:
    orient = "orizzontale" if w > h * 1.1 else "verticale" if h > w * 1.1 else "quadrata"
    tones = ", ".join(dict.fromkeys(p["name"] for p in pal[:3]))
    light = "molto scura" if bright < 0.2 else "scura" if bright < 0.38 else "luminosa" if bright > 0.65 else "di luminosità media"
    colorful = "quasi monocromatica" if sat < 0.12 else "dai colori vivaci" if sat > 0.45 else "dai colori tenui"
    s = f"Immagine {orient} ({w}×{h} px), {light}, {colorful}; toni prevalenti: {tones}."
    if ocr_text:
        snippet = " ".join(ocr_text.split())[:160]
        s += f" Contiene testo leggibile: «{snippet}{'…' if len(ocr_text) > 160 else ''}»."
    return s


class ImageAnalyzer:
    name = "image"
    version = "1.0"
    priority = 50

    def accepts(self, path: Path, mime: str) -> bool:
        return mime.startswith("image/") and tools.has_pillow()

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        from PIL import Image, ImageOps, ImageStat
        a = Analysis(kind="image", mime=mime, analyzer=f"{self.name}/{self.version}")
        img = Image.open(path)
        frames = getattr(img, "n_frames", 1)
        a.metadata.update({"width": img.width, "height": img.height, "mode": img.mode, "format": img.format,
                           "frames": frames})
        exif = _exif(img)
        if exif:
            a.metadata["exif"] = exif
        img = ImageOps.exif_transpose(img)
        img.load()
        rgb = img.convert("RGB")
        pal = palette(rgb)
        hsv = rgb.convert("HSV")
        st = ImageStat.Stat(hsv)
        bright, sat = st.mean[2] / 255, st.mean[1] / 255
        contrast = ImageStat.Stat(rgb.convert("L")).stddev[0] / 128
        ocr_text = ""
        if ctx.ocr:
            r = tools.ocr_image(rgb, ctx.language)
            if r is None:
                a.missing.append("Testo presente nell'immagine non estratto (OCR non disponibile: installare tesseract).")
            else:
                ocr_text, conf = r
                a.capabilities.append("ocr:tesseract")
                if ocr_text and len(ocr_text.split()) < 3 and conf < 75:
                    ocr_text = ""  # rumore
                if ocr_text:
                    a.metadata["ocr_confidence"] = round(conf, 1)
        a.text = ocr_text
        if ocr_text:
            a.segments = [{"kind": "region", "text": ocr_text, "description": "Testo riconosciuto (OCR)"}]
        a.semantic = {
            "description": describe_visual(img.width, img.height, pal, bright, sat, ocr_text),
            "visual": {"palette": pal, "brightness": round(bright, 3), "saturation": round(sat, 3),
                       "contrast": round(contrast, 3), "aspect_ratio": round(img.width / img.height, 4),
                       "orientation": "landscape" if img.width > img.height else "portrait" if img.height > img.width else "square"},
        }
        a.structure = {"color_grid": color_grid(rgb), "grid_cols": 8}
        if ctx.level >= 2:
            a.assets.append(Asset("PREV", "thumb.webp", tools.image_to_webp(img, 160, 50), "image/webp", 2))
        if ctx.level >= 3:
            a.assets.append(Asset("PRXY", "proxy.webp", tools.image_to_webp(img, 768, 45), "image/webp", 3))
        p = ctx.workdir / "image.jpg"
        im2 = rgb.copy()
        im2.thumbnail((1568, 1568))
        im2.save(p, "JPEG", quality=85)
        a.inspect_files.append(str(p))
        a.needs_enrichment["description"] = (
            "Contenuto visivo (soggetti, scena, azioni) non descritto: l'analisi locale rileva solo colori, luce, "
            "testo e metadati. Arricchire con un assistente compatibile per descriverlo.")
        return a
