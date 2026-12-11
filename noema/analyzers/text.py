"""Analizzatore per testo semplice, Markdown, HTML, CSV, JSON, codice sorgente."""
from __future__ import annotations

import csv
import html
import io
import json
import re
from html.parser import HTMLParser
from pathlib import Path

from .base import Analysis, Context

TEXT_EXT = {".txt", ".md", ".markdown", ".rst", ".csv", ".tsv", ".json", ".html", ".htm", ".xml", ".log", ".py",
            ".js", ".ts", ".java", ".c", ".cpp", ".h", ".go", ".rs", ".rb", ".php", ".sh", ".yaml", ".yml", ".toml",
            ".ini", ".srt", ".vtt", ".tex", ".css", ".sql"}


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            txt = raw.decode(enc)
            if enc == "utf-16" and not raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return txt
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def blocks_from_markdown(text: str) -> list[dict]:
    """Struttura a blocchi da Markdown/testo: heading, paragraph, list, code, table."""
    blocks: list[dict] = []
    lines = text.replace("\r\n", "\n").split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            blocks.append({"type": "code", "lang": line[3:].strip(), "text": "\n".join(lines[i + 1:j])})
            i = j + 1
            continue
        m = re.match(r"^(#{1,6})\s+(.*)", line)
        if m:
            blocks.append({"type": "heading", "level": len(m.group(1)), "text": m.group(2).strip()})
            i += 1
            continue
        if re.match(r"^\s*\|.*\|\s*$", line):
            rows = []
            while i < len(lines) and re.match(r"^\s*\|.*\|\s*$", lines[i]):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            blocks.append({"type": "table", "rows": rows})
            continue
        if re.match(r"^\s*([-*+•]|\d+[.)])\s+", line):
            items, ordered = [], bool(re.match(r"^\s*\d", line))
            while i < len(lines) and re.match(r"^\s*([-*+•]|\d+[.)])\s+", lines[i]):
                items.append(re.sub(r"^\s*([-*+•]|\d+[.)])\s+", "", lines[i]).strip())
                i += 1
            blocks.append({"type": "list", "ordered": ordered, "items": items})
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#{1,6}\s|```|\s*\|)", lines[i]):
            para.append(lines[i].strip())
            i += 1
        blocks.append({"type": "paragraph", "text": " ".join(para)})
    return blocks


def blocks_to_segments(blocks: list[dict], page: int | None = None) -> list[dict]:
    segs, heading = [], None
    for b in blocks:
        if b["type"] == "heading":
            heading = b["text"]
            continue
        if b["type"] == "list":
            t = "\n".join(f"• {x}" for x in b["items"])
        elif b["type"] == "table":
            t = "\n".join(" | ".join(r) for r in b["rows"])
        else:
            t = b.get("text", "")
        if t.strip():
            s = {"kind": b["type"], "text": t}
            if heading:
                s["section"] = heading
            if page:
                s["page"] = page
            segs.append(s)
    return segs


class _HTMLToBlocks(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.blocks: list[dict] = []
        self.buf: list[str] = []
        self.mode: tuple | None = None
        self.skip = 0
        self.title = None
        self._in_title = False
        self.list_items: list[str] | None = None
        self.row: list[str] | None = None
        self.rows: list[list[str]] | None = None

    def _flush(self):
        t = " ".join("".join(self.buf).split())
        self.buf = []
        return t

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip += 1
        elif tag == "title":
            self._in_title = True
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6", "p", "pre", "blockquote"):
            self._flush()
        elif tag in ("ul", "ol"):
            self.list_items = []
        elif tag == "li":
            self._flush()
        elif tag == "table":
            self.rows = []
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self._flush()
        elif tag == "br":
            self.buf.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "noscript", "svg"):
            self.skip = max(0, self.skip - 1)
        elif tag == "title":
            self._in_title = False
        elif tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            t = self._flush()
            if t:
                self.blocks.append({"type": "heading", "level": int(tag[1]), "text": t})
        elif tag in ("p", "blockquote", "div", "section", "article"):
            t = self._flush()
            if t:
                self.blocks.append({"type": "paragraph", "text": t})
        elif tag == "pre":
            t = "".join(self.buf)
            self.buf = []
            self.blocks.append({"type": "code", "lang": "", "text": t})
        elif tag == "li" and self.list_items is not None:
            t = self._flush()
            if t:
                self.list_items.append(t)
        elif tag in ("ul", "ol") and self.list_items is not None:
            if self.list_items:
                self.blocks.append({"type": "list", "ordered": tag == "ol", "items": self.list_items})
            self.list_items = None
        elif tag in ("td", "th") and self.row is not None:
            self.row.append(self._flush())
        elif tag == "tr" and self.rows is not None and self.row is not None:
            self.rows.append(self.row)
            self.row = None
        elif tag == "table" and self.rows is not None:
            if self.rows:
                self.blocks.append({"type": "table", "rows": self.rows})
            self.rows = None

    def handle_data(self, data):
        if self.skip:
            return
        if self._in_title:
            self.title = (self.title or "") + data.strip()
            return
        self.buf.append(data)

    def close(self):
        super().close()
        t = self._flush()
        if t:
            self.blocks.append({"type": "paragraph", "text": t})


def blocks_to_text(blocks: list[dict]) -> str:
    out = []
    for b in blocks:
        if b["type"] == "heading":
            out.append("#" * b["level"] + " " + b["text"])
        elif b["type"] == "list":
            out.append("\n".join(("1. " if b.get("ordered") else "- ") + x for x in b["items"]))
        elif b["type"] == "table":
            rows = b["rows"]
            if rows:
                w = max(len(r) for r in rows)
                rows = [r + [""] * (w - len(r)) for r in rows]
                out.append("\n".join(["| " + " | ".join(rows[0]) + " |", "|" + "---|" * w]
                                     + ["| " + " | ".join(r) + " |" for r in rows[1:]]))
        elif b["type"] == "code":
            out.append("```" + b.get("lang", "") + "\n" + b["text"] + "\n```")
        else:
            out.append(b.get("text", ""))
    return "\n\n".join(out)


class TextAnalyzer:
    name = "text"
    version = "1.0"
    priority = 10

    def accepts(self, path: Path, mime: str) -> bool:
        return path.suffix.lower() in TEXT_EXT or mime.startswith("text/") or mime in ("application/json",
                                                                                         "application/xml")

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        raw = read_text(path)
        ext = path.suffix.lower()
        a = Analysis(kind="text", mime=mime, analyzer=f"{self.name}/{self.version}")
        title = None
        if ext in (".html", ".htm"):
            p = _HTMLToBlocks()
            p.feed(raw)
            p.close()
            blocks, title = p.blocks, p.title
            a.kind = "document"
        elif ext in (".csv", ".tsv"):
            dialect = "excel-tab" if ext == ".tsv" else csv.Sniffer().sniff(raw[:4096]) if raw.strip() else "excel"
            rows = list(csv.reader(io.StringIO(raw), dialect))
            blocks = [{"type": "table", "rows": rows}]
            a.metadata["rows"], a.metadata["columns"] = len(rows), max((len(r) for r in rows), default=0)
            a.semantic["table_header"] = rows[0] if rows else []
        elif ext == ".json":
            try:
                obj = json.loads(raw)
                a.metadata["json_top_level"] = type(obj).__name__
                if isinstance(obj, dict):
                    a.semantic["json_keys"] = list(obj)[:50]
            except json.JSONDecodeError:
                a.warnings.append("JSON non valido: trattato come testo")
            blocks = [{"type": "code", "lang": "json", "text": raw}]
        elif ext in (".srt", ".vtt"):
            from ..tools import parse_subtitles
            segs = parse_subtitles(raw)
            a.segments = [{"kind": "speech", **s} for s in segs]
            a.text = "\n".join(s["text"] for s in segs)
            a.structure = {"blocks": [{"type": "paragraph", "text": s["text"]} for s in segs]}
            a.metadata.update({"chars": len(raw), "cues": len(segs)})
            return a
        elif ext in (".md", ".markdown", ".txt", ".rst", ".log", ".tex") or mime == "text/plain":
            blocks = blocks_from_markdown(raw)
        else:
            blocks = [{"type": "code", "lang": ext.lstrip("."), "text": raw}]
        a.text = blocks_to_text(blocks) if ext not in (".txt", ".log") else raw
        if ext in (".md", ".markdown"):
            a.text = raw  # Markdown: l'originale è già la forma testuale fedele
        a.structure = {"blocks": blocks}
        a.segments = blocks_to_segments(blocks)
        a.title = title
        a.metadata.update({"chars": len(raw), "lines": raw.count("\n") + 1, "encoding_normalized": "utf-8"})
        return a
