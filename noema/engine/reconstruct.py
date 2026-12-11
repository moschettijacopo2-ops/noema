"""Ricostruzione dei contenuti a partire dagli archivi.

Ogni ricostruzione dichiara cosa è approssimato. Nessuna ricostruzione
restituisce l'originale: produce la migliore approssimazione consentita
dal livello dell'archivio.
"""
from __future__ import annotations

import base64
import html
import io
import json
import shutil
import tempfile
from pathlib import Path

from .. import tools
from ..analyzers.base import REGISTRY
from ..analyzers.text import blocks_to_text


def _fail(msg: str):
    raise LookupError(msg)


# ------------------------------------------------------------------ universali
def to_markdown(ar, out: Path) -> Path:
    body = ar.describe()
    if ar.level >= 1:
        if ar.kind in ("text", "document"):
            blocks = ar.structure.get("blocks")
            content = blocks_to_text([b for b in blocks if b["type"] != "page"]) if blocks else ar.text
            body += "\n---\n\n## Contenuto\n\n" + content + "\n"
        elif ar.text:
            body += "\n---\n\n## Trascrizione / testo\n\n" + ar.transcript("md") + "\n"
    out.write_text(body, encoding="utf-8")
    return out


def to_html(ar, out: Path) -> Path:
    """Pagina HTML autonoma con descrizione, contenuto, anteprime e media proxy incorporati."""
    s = ar.semantic
    e = html.escape
    parts = [f"<!DOCTYPE html><html lang='{e(s.get('language', 'it'))}'><head><meta charset='utf-8'>"
             f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
             f"<title>{e(s.get('title', 'Archivio NOEMA'))}</title><style>"
             "body{font:16px/1.55 system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#1d2330}"
             "h1{font-size:1.7rem}h2{font-size:1.15rem;margin-top:2rem;border-bottom:1px solid #dde;padding-bottom:.3rem}"
             ".loss{background:#fff4f2;border:1px solid #f1c4bc;border-radius:8px;padding:.5rem 1rem}"
             ".meta{color:#5a6275;font-size:.9rem}.grid{display:flex;flex-wrap:wrap;gap:8px}"
             ".grid figure{margin:0;font-size:.75rem;color:#5a6275}img,video,audio{max-width:100%;border-radius:6px}"
             "table{border-collapse:collapse}td,th{border:1px solid #ccd;padding:.25rem .5rem}"
             ".seg{margin:.2rem 0}.t{color:#3a5bd9;font-variant-numeric:tabular-nums;margin-right:.4rem}"
             "</style></head><body>"]
    parts.append(f"<h1>{e(s.get('title', ''))}</h1>")
    m = ar.manifest
    parts.append(f"<p class='meta'>{e(ar.kind)} · {e(m.get('level_name', ''))} · originale "
                 f"{e(m['source']['filename'])} · ricostruzione da archivio NOEMA</p>")
    if ar.has_proxy("proxy.mp4"):
        parts.append(f"<video controls src='data:video/mp4;base64,{_b64(ar.asset('PRXY', 'proxy.mp4'))}'></video>")
    elif ar.has_proxy("proxy.opus"):
        parts.append(f"<audio controls src='data:audio/ogg;base64,{_b64(ar.asset('PRXY', 'proxy.opus'))}'></audio>")
    elif ar.has_proxy("proxy.webp"):
        parts.append(f"<img src='data:image/webp;base64,{_b64(ar.asset('PRXY', 'proxy.webp'))}'>")
    elif ar.asset("PREV", "thumb.webp"):
        parts.append(f"<img style='width:480px;image-rendering:auto' "
                     f"src='data:image/webp;base64,{_b64(ar.asset('PREV', 'thumb.webp'))}'>")
    elif ar.kind == "image" and ar.semantic.get("visual"):
        parts.append(_svg_placeholder(ar))
    summ = s.get("summary", {})
    if summ.get("long") or summ.get("short"):
        parts.append(f"<h2>Sintesi</h2><p>{e(summ.get('long') or summ.get('short'))}</p>")
    if s.get("description") and s["description"] != summ.get("long"):
        parts.append(f"<h2>Descrizione</h2><p>{e(s['description'])}</p>")
    if s.get("keywords"):
        parts.append("<h2>Parole chiave</h2><p>" + e(", ".join(k["term"] for k in s["keywords"])) + "</p>")
    scenes = [x for x in ar.segments if x.get("kind") == "scene"]
    if scenes:
        parts.append("<h2>Scene</h2><div class='grid'>")
        for sc in scenes:
            img = ""
            if sc.get("frame"):
                d = ar.asset("PREV", sc["frame"])
                if d:
                    img = f"<img width='200' src='data:image/webp;base64,{_b64(d)}'>"
            parts.append(f"<figure>{img}<figcaption>{tools.fmt_time(sc['start'])} "
                         f"{e(sc.get('description') or '')}</figcaption></figure>")
        parts.append("</div>")
    pages = [x for x in ar.assets("PREV") if x["name"].startswith("pages/")]
    if pages:
        parts.append("<h2>Pagine (miniature)</h2><div class='grid'>")
        for p in pages:
            fcc = "PRXY" if ar.asset("PRXY", p["name"]) else "PREV"
            parts.append(f"<figure><img width='{280 if fcc == 'PRXY' else 160}' src='data:image/webp;base64,"
                         f"{_b64(ar.asset(fcc, p['name']))}'><figcaption>{e(p['name'])}</figcaption></figure>")
        parts.append("</div>")
    if ar.level >= 1:
        blocks = ar.structure.get("blocks")
        if blocks and ar.kind in ("text", "document"):
            parts.append("<h2>Contenuto</h2>" + _blocks_html(blocks, ar))
        elif ar.kind in ("audio", "video"):
            sp = [x for x in ar.segments if x.get("kind") == "speech"]
            if sp:
                parts.append("<h2>Trascrizione</h2>")
                for x in sp:
                    parts.append(f"<p class='seg'><span class='t'>{tools.fmt_time(x.get('start'))}</span>"
                                 f"{e(x.get('speaker', '') + ': ' if x.get('speaker') else '')}{e(x['text'])}</p>")
        elif ar.text:
            parts.append("<h2>Testo</h2><pre style='white-space:pre-wrap'>" + e(ar.text) + "</pre>")
    lo = ar.loss
    parts.append("<h2>Cosa NON è recuperabile</h2><div class='loss'><ul>"
                 + "".join(f"<li>{e(x)}</li>" for x in lo.get("not_recoverable", []) + lo.get("never_recoverable", []))
                 + "</ul></div></body></html>")
    out.write_text("".join(parts), encoding="utf-8")
    return out


def _blocks_html(blocks: list[dict], ar) -> str:
    e = html.escape
    out = []
    for b in blocks:
        t = b["type"]
        if t == "heading":
            lvl = min(6, b.get("level", 2) + 1)
            out.append(f"<h{lvl}>{e(b['text'])}</h{lvl}>")
        elif t == "paragraph":
            style = " style='font-weight:600'" if b.get("style") == "bold" else ""
            out.append(f"<p{style}>{e(b['text'])}</p>")
        elif t == "list":
            tag = "ol" if b.get("ordered") else "ul"
            out.append(f"<{tag}>" + "".join(f"<li>{e(i)}</li>" for i in b["items"]) + f"</{tag}>")
        elif t == "table":
            out.append("<table>" + "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>"
                                           for r in b["rows"]) + "</table>")
        elif t == "code":
            out.append(f"<pre>{e(b['text'])}</pre>")
        elif t == "page":
            out.append(f"<hr><p class='meta'>Pagina {b['number']}</p>")
    return "".join(out)


def _b64(d: bytes) -> str:
    return base64.b64encode(d).decode("ascii")


def _svg_placeholder(ar) -> str:
    """Rappresentazione schematica di un'immagine: griglia di colori (L2) o bande di palette (L0/L1)."""
    st = ar.structure
    v = ar.semantic.get("visual", {})
    w = 480
    ratio = v.get("aspect_ratio") or 1.5
    h = int(w / ratio)
    rects = []
    if st.get("color_grid"):
        cols = st.get("grid_cols", 8)
        rows = len(st["color_grid"]) // cols
        cw, rh = w / cols, h / max(rows, 1)
        for i, c in enumerate(st["color_grid"]):
            rects.append(f"<rect x='{(i % cols) * cw:.1f}' y='{(i // cols) * rh:.1f}' width='{cw + .5:.1f}' "
                         f"height='{rh + .5:.1f}' fill='{c}'/>")
        filt = "<filter id='b'><feGaussianBlur stdDeviation='18'/></filter>"
        return f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}'>{filt}<g filter='url(#b)'>{''.join(rects)}</g></svg>"
    x = 0.0
    for p in v.get("palette", []):
        pw = p["share"] * w
        rects.append(f"<rect x='{x:.1f}' y='0' width='{pw + .5:.1f}' height='{h}' fill='{p['hex']}'/>")
        x += pw
    return f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' height='{h}'>{''.join(rects)}</svg>"


def to_svg(ar, out: Path) -> Path:
    if ar.kind != "image":
        _fail("SVG schematico disponibile solo per immagini")
    out.write_text(_svg_placeholder(ar), encoding="utf-8")
    return out


# ------------------------------------------------------------------ testo e documenti
def to_text(ar, out: Path) -> Path:
    if ar.level < 1:
        _fail("Livello L0: il testo integrale non è conservato.")
    out.write_text(ar.text, encoding="utf-8")
    return out


def to_docx(ar, out: Path) -> Path:
    if ar.level < 1:
        _fail("Livello L0: il testo integrale non è conservato.")
    import docx
    from docx.shared import Inches
    d = docx.Document()
    s = ar.semantic
    d.core_properties.title = s.get("title", "")
    d.core_properties.comments = "Ricostruito da archivio NOEMA: impaginazione e font non sono quelli originali."
    blocks = ar.structure.get("blocks")
    if not blocks:
        from ..analyzers.text import blocks_from_markdown
        blocks = blocks_from_markdown(ar.text)
    for b in blocks:
        t = b["type"]
        if t == "heading":
            d.add_heading(b["text"], level=min(max(b.get("level", 1), 0), 9))
        elif t == "paragraph":
            p = d.add_paragraph()
            r = p.add_run(b["text"])
            r.bold = b.get("style") == "bold"
        elif t == "list":
            for it in b["items"]:
                d.add_paragraph(it, style="List Number" if b.get("ordered") else "List Bullet")
        elif t == "table" and b["rows"]:
            cols = max(len(r) for r in b["rows"])
            tb = d.add_table(rows=0, cols=cols)
            tb.style = "Table Grid"
            for row in b["rows"]:
                cells = tb.add_row().cells
                for i, c in enumerate(row):
                    cells[i].text = c
        elif t == "code":
            p = d.add_paragraph()
            r = p.add_run(b["text"])
            r.font.name = "Courier New"
        elif t == "page" and b["number"] > 1:
            d.add_page_break()
    imgs = [a for a in ar.assets("PRXY") if a["name"].startswith("images/")] or \
           [a for a in ar.assets("PREV") if a["name"].startswith("images/")]
    if imgs and tools.has_pillow():
        from PIL import Image
        d.add_heading("Immagini incorporate (versione ridotta)", level=2)
        for a in imgs:
            fcc = "PRXY" if ar.asset("PRXY", a["name"]) else "PREV"
            im = Image.open(io.BytesIO(ar.asset(fcc, a["name"])))
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "PNG")
            buf.seek(0)
            d.add_picture(buf, width=Inches(4 if fcc == "PRXY" else 1.6))
    d.save(out)
    return out


# ------------------------------------------------------------------ immagini
def to_image(ar, out: Path) -> Path:
    data = ar.asset("PRXY", "proxy.webp") or ar.asset("PREV", "thumb.webp")
    if not data:
        _fail("Nessun pixel conservato (livello < L2): usare 'svg' per una rappresentazione schematica.")
    from PIL import Image
    im = Image.open(io.BytesIO(data))
    fmt = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG", ".webp": "WEBP"}.get(out.suffix.lower(), "PNG")
    if fmt == "JPEG":
        im = im.convert("RGB")
    im.save(out, fmt)
    return out


# ------------------------------------------------------------------ audio / video
def _write_asset(ar, fourcc: str, name: str, out: Path, err: str) -> Path:
    d = ar.asset(fourcc, name)
    if not d:
        _fail(err)
    out.write_bytes(d)
    return out


def to_audio(ar, out: Path) -> Path:
    if ar.has_proxy("proxy.opus"):
        if out.suffix.lower() in (".opus", ".ogg"):
            return _write_asset(ar, "PRXY", "proxy.opus", out, "")
        return _transcode(ar.asset("PRXY", "proxy.opus"), ".opus", out, ["-vn"])
    if ar.has_proxy("proxy.mp4"):
        return _transcode(ar.asset("PRXY", "proxy.mp4"), ".mp4", out, ["-vn"])
    _fail("Il suono non è conservato (livello < L3): disponibile solo la trascrizione.")


def to_video(ar, out: Path) -> Path:
    if ar.has_proxy("proxy.mp4"):
        if out.suffix.lower() == ".mp4":
            return _write_asset(ar, "PRXY", "proxy.mp4", out, "")
        return _transcode(ar.asset("PRXY", "proxy.mp4"), ".mp4", out, [])
    _fail("Il video non è conservato (livello < L3): usare 'slideshow' o 'contactsheet' (livello L2).")


def _transcode(data: bytes, in_ext: str, out: Path, extra: list[str]) -> Path:
    if not tools.which("ffmpeg"):
        _fail("ffmpeg necessario per la conversione")
    with tempfile.TemporaryDirectory() as td:
        src = Path(td) / ("in" + in_ext)
        src.write_bytes(data)
        p = tools.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), *extra, str(out)])
        if p.returncode != 0:
            _fail(p.stderr.decode("utf-8", "ignore")[-300:])
    return out


def to_slideshow(ar, out: Path) -> Path:
    """Video ricostruito dai fotogrammi chiave, ciascuno mostrato per la durata della sua scena (+ audio se L3)."""
    scenes = [s for s in ar.segments if s.get("kind") == "scene" and s.get("frame")]
    if not scenes:
        _fail("Nessun fotogramma chiave conservato (livello < L2).")
    if not tools.which("ffmpeg"):
        _fail("ffmpeg necessario per la presentazione")
    with tempfile.TemporaryDirectory() as td:
        lines = []
        for i, sc in enumerate(scenes):
            fp = Path(td) / f"f{i:04d}.webp"
            fp.write_bytes(ar.asset("PREV", sc["frame"]))
            png = Path(td) / f"f{i:04d}.png"
            tools.run(["ffmpeg", "-v", "error", "-y", "-i", str(fp), str(png)])
            dur = max(0.2, (sc.get("end") or sc["start"] + 2) - sc["start"])
            lines += [f"file '{png.name}'", f"duration {dur:.3f}"]
        lines.append(f"file '{png.name}'")
        (Path(td) / "list.txt").write_text("\n".join(lines))
        cmd = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(Path(td) / "list.txt")]
        sub = [x for x in ar.segments if x.get("kind") == "speech" and x.get("start") is not None]
        vf = "scale=640:-2:flags=lanczos,format=yuv420p,fps=10"
        if sub:
            srt = Path(td) / "subs.srt"
            srt.write_text(ar.transcript("srt"), encoding="utf-8")
            vf += f",subtitles={srt.name}"
        cmd += ["-vf", vf, "-c:v", "libx264", "-crf", "28", str(out.resolve())]
        p = _run_in(td, cmd)
        if p.returncode != 0 and sub:  # ffmpeg senza libass: niente sottotitoli impressi
            cmd[cmd.index("-vf") + 1] = vf.split(",subtitles=")[0]
            p = _run_in(td, cmd)
        if p.returncode != 0:
            _fail(p.stderr.decode("utf-8", "ignore")[-300:])
    return out


def _run_in(cwd: str, cmd: list[str]):
    import subprocess
    return subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=3600)


def to_contactsheet(ar, out: Path) -> Path:
    scenes = [s for s in ar.segments if s.get("kind") == "scene" and s.get("frame")]
    pages = [a["name"] for a in ar.assets("PREV") if a["name"].startswith(("pages/", "images/"))]
    if not scenes and not pages:
        _fail("Nessuna miniatura conservata (livello < L2).")
    from PIL import Image, ImageDraw
    items = [(ar.asset("PREV", s["frame"]), tools.fmt_time(s["start"])) for s in scenes] or \
            [(ar.asset("PREV", n), n.split("/")[-1].split(".")[0]) for n in pages]
    tw, th = 320, 200
    cols = 4
    rows = (len(items) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 22)), "white")
    dr = ImageDraw.Draw(sheet)
    for i, (d, label) in enumerate(items):
        im = Image.open(io.BytesIO(d)).convert("RGB")
        im.thumbnail((tw - 8, th - 8))
        x, y = (i % cols) * tw, (i // cols) * (th + 22)
        sheet.paste(im, (x + (tw - im.width) // 2, y + 4))
        dr.text((x + 6, y + th + 4), label, fill="black")
    sheet.save(out, quality=85)
    return out


def to_subtitles(fmt: str):
    def fn(ar, out: Path) -> Path:
        out.write_text(ar.transcript(fmt), encoding="utf-8")
        return out
    return fn


def to_json(ar, out: Path) -> Path:
    out.write_text(json.dumps({"manifest": ar.manifest, "semantic": ar.semantic, "loss": ar.loss,
                               "metadata": ar.metadata, "segments": ar.segments, "structure": ar.structure,
                               "text": ar.text if ar.level >= 1 else None}, ensure_ascii=False, indent=2),
                   encoding="utf-8")
    return out


# ------------------------------------------------------------------ registro
def _register_builtin() -> None:
    R = REGISTRY.register_reconstructor
    R("*", "md", "Scheda Markdown: descrizione, contenuto, perdite", to_markdown)
    R("*", "html", "Pagina HTML autonoma con anteprime e media incorporati", to_html)
    R("*", "json", "Esportazione completa di tutti i dati strutturati", to_json)
    for k in ("text", "document"):
        R(k, "txt", "Testo integrale", to_text)
        R(k, "docx", "Documento Word ricostruito (struttura, non impaginazione)", to_docx)
    R("document", "contactsheet", "Foglio miniature delle pagine/immagini (jpg)", to_contactsheet)
    R("image", "image", "Immagine dai pixel conservati (proxy L3 o miniatura L2)", to_image)
    R("image", "svg", "Rappresentazione schematica a colori (tutti i livelli)", to_svg)
    for k in ("audio", "video"):
        R(k, "txt", "Trascrizione semplice", to_text)
        R(k, "srt", "Sottotitoli SRT", to_subtitles("srt"))
        R(k, "vtt", "Sottotitoli WebVTT", to_subtitles("vtt"))
        R(k, "audio", "Audio dal proxy L3", to_audio)
    R("video", "video", "Video dal proxy L3", to_video)
    R("video", "slideshow", "Video ricostruito dai fotogrammi chiave (L2) con sottotitoli", to_slideshow)
    R("video", "contactsheet", "Foglio dei fotogrammi chiave (jpg)", to_contactsheet)


_register_builtin()

DEFAULT_EXT = {"md": ".md", "html": ".html", "json": ".json", "txt": ".txt", "docx": ".docx", "image": ".png",
               "svg": ".svg", "srt": ".srt", "vtt": ".vtt", "audio": ".opus", "video": ".mp4", "slideshow": ".mp4",
               "contactsheet": ".jpg"}


def _requirement(ar, target: str) -> str | None:
    """Motivo per cui un target non è disponibile (None = disponibile)."""
    lvl = ar.level
    timed = any(s.get("kind") == "speech" and s.get("start") is not None for s in ar.segments)
    if target in ("txt", "docx") and lvl < 1:
        return "richiede L1"
    if target == "txt" and not ar.text:
        return "nessun testo conservato"
    if target in ("srt", "vtt") and not timed:
        return "nessuna trascrizione temporizzata"
    if target == "image" and lvl < 2:
        return "richiede L2"
    if target in ("audio", "video") and lvl < 3:
        return "richiede L3"
    if target == "audio" and not (ar.has_proxy("proxy.opus") or ar.has_proxy("proxy.mp4")):
        return "nessun proxy audio"
    if target in ("slideshow", "contactsheet") and not ar.assets("PREV"):
        return "richiede L2" if lvl < 2 else "nessuna miniatura conservata"
    return None


def available_targets(ar) -> list[dict]:
    REGISTRY.load_plugins()
    out = []
    for kind in (ar.kind, "*"):
        for target, desc, _ in REGISTRY.reconstructors.get(kind, []):
            if any(o["target"] == target for o in out):
                continue
            why = _requirement(ar, target)
            out.append({"target": target, "description": desc, "available": why is None, "reason": why,
                        "extension": DEFAULT_EXT.get(target, "")})
    return out


def reconstruct(ar, target: str, out: Path) -> Path:
    REGISTRY.load_plugins()
    for kind in (ar.kind, "*"):
        for t, _, fn in REGISTRY.reconstructors.get(kind, []):
            if t == target:
                why = _requirement(ar, target)
                if why:
                    _fail(f"Ricostruzione '{target}' non possibile: {why}.")
                if out.is_dir():
                    out = out / (Path(ar.manifest["source"]["filename"]).stem + ".ricostruito" +
                                 DEFAULT_EXT.get(target, ""))
                return fn(ar, out)
    _fail(f"Nessun ricostruttore '{target}' per il tipo '{ar.kind}'.")
