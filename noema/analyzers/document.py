"""Analizzatori per documenti: PDF, DOCX, PPTX, ODT/ODP."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from .. import tools
from .base import Analysis, Asset, Context
from .text import blocks_to_segments, blocks_to_text


def _page_blocks(text: str) -> list[dict]:
    """Blocchi da testo di pagina PDF: ricompone le righe spezzate in paragrafi."""
    blocks, para = [], []
    for line in text.splitlines():
        s = line.strip()
        if not s:
            if para:
                blocks.append({"type": "paragraph", "text": " ".join(para)})
                para = []
            continue
        if re.match(r"^([-•*▪◦]|\d+[.)])\s+", s):
            if para:
                blocks.append({"type": "paragraph", "text": " ".join(para)})
                para = []
            if blocks and blocks[-1]["type"] == "list":
                blocks[-1]["items"].append(re.sub(r"^([-•*▪◦]|\d+[.)])\s+", "", s))
            else:
                blocks.append({"type": "list", "ordered": s[0].isdigit(),
                               "items": [re.sub(r"^([-•*▪◦]|\d+[.)])\s+", "", s)]})
            continue
        short_title = len(s) < 80 and not s.endswith((".", ",", ";", ":")) and not para and (
            s.isupper() or s.istitle() or re.match(r"^\d+(\.\d+)*\s+\S", s))
        if short_title and len(s.split()) <= 12:
            blocks.append({"type": "heading", "level": 2, "text": s})
            continue
        if para and para[-1].endswith("-"):
            para[-1] = para[-1][:-1] + s
        else:
            para.append(s)
    if para:
        blocks.append({"type": "paragraph", "text": " ".join(para)})
    return blocks


class PdfAnalyzer:
    name = "pdf"
    version = "1.0"
    priority = 50

    def accepts(self, path: Path, mime: str) -> bool:
        return mime == "application/pdf" or path.suffix.lower() == ".pdf"

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        a = Analysis(kind="document", mime="application/pdf", analyzer=f"{self.name}/{self.version}")
        pages_text: list[str] = []
        try:
            from pypdf import PdfReader
            r = PdfReader(str(path))
            info = r.metadata or {}
            for k in ("title", "author", "subject", "creator", "producer"):
                v = getattr(info, k, None)
                if v:
                    a.metadata[k] = str(v)
            if info.get("/CreationDate"):
                a.metadata["created"] = str(info.get("/CreationDate"))
            a.metadata["pages"] = len(r.pages)
            for p in r.pages:
                try:
                    pages_text.append(p.extract_text(extraction_mode="layout") or "")
                except Exception:  # noqa: BLE001
                    pages_text.append(p.extract_text() or "")
            a.capabilities.append("pdf-text:pypdf")
            a.title = a.metadata.get("title")
        except ImportError:
            if tools.which("pdftotext"):
                out = tools.run(["pdftotext", "-layout", str(path), "-"]).stdout.decode("utf-8", "ignore")
                pages_text = out.split("\f")
                if pages_text and not pages_text[-1].strip():
                    pages_text.pop()
                a.metadata["pages"] = len(pages_text)
                a.capabilities.append("pdf-text:pdftotext")
            else:
                a.missing.append("Testo del PDF non estratto: installare 'pypdf' o 'poppler-utils'.")
        # Rendering pagine (per OCR, miniature e ispezione dell'assistente)
        rendered = self._render(path, ctx, a, pages_text)
        blocks_all, segs = [], []
        for i, t in enumerate(pages_text, 1):
            t = "\n".join(l.rstrip() for l in t.splitlines())
            t = re.sub(r"[ \t]{3,}", "  ", t)
            blocks = _page_blocks(t)
            blocks_all.append({"type": "page", "number": i})
            blocks_all.extend(blocks)
            segs.extend(blocks_to_segments(blocks, page=i))
        a.structure = {"blocks": blocks_all, "pages": len(pages_text)}
        a.segments = segs
        a.text = "\n\n".join(f"[pagina {i}]\n{blocks_to_text(_page_blocks(t))}" for i, t in enumerate(pages_text, 1))
        if rendered:
            a.structure["page_previews"] = rendered
        return a

    def _render(self, path: Path, ctx: Context, a: Analysis, pages_text: list[str]) -> list[str]:
        try:
            import pypdfium2 as pdfium
        except ImportError:
            if ctx.level >= 2:
                a.missing.append("Miniature delle pagine non generate: installare 'pypdfium2'.")
            return []
        names = []
        pdf = pdfium.PdfDocument(str(path))
        n = len(pdf)
        max_prev = 60
        for i in range(n):
            empty = i < len(pages_text) and len(pages_text[i].strip()) < 20
            need_ocr = empty and ctx.ocr
            need_thumb = ctx.level >= 2 and i < max_prev
            need_inspect = i < 6
            if not (need_ocr or need_thumb or need_inspect):
                continue
            page = pdf[i]
            img = page.render(scale=2.0 if need_ocr else 1.0).to_pil()
            if need_ocr:
                r = tools.ocr_image(img, ctx.language)
                if r is None:
                    a.missing.append(f"Pagina {i + 1} scansionata: testo non recuperato (tesseract assente).")
                else:
                    txt, conf = r
                    while len(pages_text) <= i:
                        pages_text.append("")
                    pages_text[i] = txt
                    a.capabilities.append("ocr:tesseract")
                    if conf < 70:
                        a.warnings.append(f"OCR pagina {i + 1} con confidenza bassa ({conf:.0f}%)")
            if need_inspect:
                p = ctx.workdir / f"page_{i + 1:03d}.jpg"
                im = img.convert("RGB")
                im.thumbnail((1400, 1400))
                im.save(p, "JPEG", quality=80)
                a.inspect_files.append(str(p))
            if need_thumb:
                name = f"pages/{i + 1:04d}.webp"
                a.assets.append(Asset("PREV", name, tools.image_to_webp(img, 160, 45), "image/webp", 2))
                if ctx.level >= 3:
                    a.assets.append(Asset("PRXY", name, tools.image_to_webp(img, 900, 40), "image/webp", 3))
                names.append(name)
        if n > max_prev and ctx.level >= 2:
            a.missing.append(f"Miniature solo per le prime {max_prev} pagine su {n}.")
        a.capabilities = sorted(set(a.capabilities))
        return names


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class DocxAnalyzer:
    name = "docx"
    version = "1.0"
    priority = 50

    def accepts(self, path: Path, mime: str) -> bool:
        return path.suffix.lower() == ".docx"

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        a = Analysis(kind="document", mime=mime, analyzer=f"{self.name}/{self.version}")
        try:
            import docx
        except ImportError:
            return _generic_office(path, mime, ctx, a, "python-docx assente: struttura ridotta")
        d = docx.Document(str(path))
        cp = d.core_properties
        for k in ("title", "author", "subject", "keywords", "last_modified_by", "category"):
            v = getattr(cp, k, None)
            if v:
                a.metadata[k] = str(v)
        if cp.created:
            a.metadata["created"] = cp.created.isoformat()
        if cp.modified:
            a.metadata["modified"] = cp.modified.isoformat()
        a.title = a.metadata.get("title")
        blocks: list[dict] = []
        body = d.element.body
        tables = {t._tbl: t for t in d.tables}
        paras = {p._p: p for p in d.paragraphs}
        for child in body.iterchildren():
            if child.tag == W + "p" and child in paras:
                p = paras[child]
                t = p.text.strip()
                if not t:
                    continue
                style = (p.style.name if p.style is not None else "") or ""
                m = re.match(r"(Heading|Titolo|Überschrift|Titre)\s*(\d)", style, re.I)
                if style.lower() in ("title", "titolo"):
                    blocks.append({"type": "heading", "level": 1, "text": t})
                    a.title = a.title or t
                elif m:
                    blocks.append({"type": "heading", "level": int(m.group(2)), "text": t})
                elif "list" in style.lower() or "elenco" in style.lower() or p._p.pPr is not None and p._p.pPr.numPr is not None:
                    if blocks and blocks[-1]["type"] == "list":
                        blocks[-1]["items"].append(t)
                    else:
                        blocks.append({"type": "list", "ordered": "number" in style.lower(), "items": [t]})
                else:
                    b = {"type": "paragraph", "text": t}
                    runs = [r for r in p.runs if r.text.strip()]
                    if runs and all(r.bold for r in runs):
                        b["style"] = "bold"
                    if p.alignment is not None:
                        b["align"] = str(p.alignment).split(".")[-1].split(" ")[0].lower()
                    blocks.append(b)
            elif child.tag == W + "tbl" and child in tables:
                rows = [[c.text.strip() for c in r.cells] for r in tables[child].rows]
                blocks.append({"type": "table", "rows": rows})
        a.structure = {"blocks": blocks}
        a.segments = blocks_to_segments(blocks)
        a.text = blocks_to_text(blocks)
        a.metadata["paragraphs"] = sum(1 for b in blocks if b["type"] != "table")
        a.metadata["tables"] = sum(1 for b in blocks if b["type"] == "table")
        _office_images(path, "word/media/", ctx, a)
        a.capabilities.append("docx:python-docx")
        return a


def _office_images(path: Path, prefix: str, ctx: Context, a: Analysis) -> None:
    if not tools.has_pillow():
        return
    from PIL import Image
    with zipfile.ZipFile(path) as z:
        media = [n for n in z.namelist() if n.startswith(prefix) and not n.endswith("/")]
        a.metadata["embedded_images"] = len(media)
        for i, n in enumerate(media[:40]):
            try:
                img = Image.open(io.BytesIO(z.read(n)))
                img.load()
            except Exception:  # noqa: BLE001
                continue
            if ctx.level >= 2:
                a.assets.append(Asset("PREV", f"images/{i + 1:03d}.webp", tools.image_to_webp(img, 160, 45),
                                      "image/webp", 2))
            if ctx.level >= 3:
                a.assets.append(Asset("PRXY", f"images/{i + 1:03d}.webp", tools.image_to_webp(img, 768, 45),
                                      "image/webp", 3))
            if i < 6:
                p = ctx.workdir / f"embedded_{i + 1:03d}.jpg"
                img.convert("RGB").save(p, "JPEG", quality=80)
                a.inspect_files.append(str(p))


def _xml_texts(xml: bytes, para_tag: str, text_tag: str) -> list[str]:
    root = ET.fromstring(xml)
    out = []
    for p in root.iter():
        if p.tag.endswith(para_tag):
            t = "".join(x.text or "" for x in p.iter() if x.tag.endswith(text_tag)).strip()
            if t:
                out.append(t)
    return out


def _generic_office(path: Path, mime: str, ctx: Context, a: Analysis, note: str | None = None) -> Analysis:
    blocks: list[dict] = []
    ext = path.suffix.lower()
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        if ext == ".pptx":
            slides = sorted((n for n in names if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                            key=lambda n: int(re.findall(r"\d+", n)[-1]))
            for i, n in enumerate(slides, 1):
                texts = _xml_texts(z.read(n), "}p", "}t")
                blocks.append({"type": "heading", "level": 2, "text": f"Diapositiva {i}" + (f": {texts[0]}" if texts else "")})
                if len(texts) > 1:
                    blocks.append({"type": "list", "ordered": False, "items": texts[1:]})
                notes = f"ppt/notesSlides/notesSlide{i}.xml"
                if notes in names:
                    nt = [t for t in _xml_texts(z.read(notes), "}p", "}t") if not t.isdigit()]
                    if nt:
                        blocks.append({"type": "paragraph", "text": "Note del relatore: " + " ".join(nt)})
            a.metadata["slides"] = len(slides)
            _office_images(path, "ppt/media/", ctx, a)
        elif ext in (".odt", ".odp", ".ods"):
            texts = _xml_texts(z.read("content.xml"), "}p", "}span") if "content.xml" in names else []
            root = ET.fromstring(z.read("content.xml"))
            for el in root.iter():
                tag = el.tag.split("}")[-1]
                t = "".join(el.itertext()).strip()
                if not t:
                    continue
                if tag == "h":
                    lvl = int(el.attrib.get("{urn:oasis:names:tc:opendocument:xmlns:text:1.0}outline-level", 1))
                    blocks.append({"type": "heading", "level": lvl, "text": t})
                elif tag == "p":
                    blocks.append({"type": "paragraph", "text": t})
            del texts
            _office_images(path, "Pictures/", ctx, a)
        elif ext == ".docx":
            for t in _xml_texts(z.read("word/document.xml"), "}p", "}t"):
                blocks.append({"type": "paragraph", "text": t})
        if "docProps/core.xml" in names:
            root = ET.fromstring(z.read("docProps/core.xml"))
            for el in root:
                k = el.tag.split("}")[-1]
                if el.text and k in ("title", "creator", "subject", "keywords", "created", "modified"):
                    a.metadata[k] = el.text
    a.title = a.metadata.get("title")
    a.structure = {"blocks": blocks}
    a.segments = blocks_to_segments(blocks)
    a.text = blocks_to_text(blocks)
    if note:
        a.warnings.append(note)
    return a


class OfficeAnalyzer:
    name = "office"
    version = "1.0"
    priority = 40

    def accepts(self, path: Path, mime: str) -> bool:
        return path.suffix.lower() in (".pptx", ".odt", ".odp")

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        a = Analysis(kind="document", mime=mime, analyzer=f"{self.name}/{self.version}")
        return _generic_office(path, mime, ctx, a)
