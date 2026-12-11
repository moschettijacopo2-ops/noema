"""Interfaccia degli analizzatori e registro dei plugin."""
from __future__ import annotations

import importlib
import importlib.util
import mimetypes
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Protocol

mimetypes.add_type("text/markdown", ".md")
mimetypes.add_type("audio/flac", ".flac")
mimetypes.add_type("audio/ogg", ".opus")
mimetypes.add_type("audio/mp4", ".m4a")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("image/heic", ".heic")
mimetypes.add_type("video/x-matroska", ".mkv")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("application/vnd.openxmlformats-officedocument.wordprocessingml.document", ".docx")


@dataclass
class Asset:
    """Dato binario da incorporare (anteprime, proxy)."""
    fourcc: str          # "PREV" o "PRXY" o "EXTN"
    name: str            # es. "thumb.webp", "frames/0003.webp", "proxy.opus"
    data: bytes
    mime: str
    min_level: int


@dataclass
class Analysis:
    kind: str                                  # text | document | image | audio | video
    mime: str
    analyzer: str
    title: str | None = None
    text: str = ""                             # testo integrale / trascrizione / OCR
    segments: list[dict] = field(default_factory=list)
    structure: dict = field(default_factory=dict)
    metadata: dict = field(default_factory=dict)
    semantic: dict = field(default_factory=dict)   # suggerimenti semantici dell'analizzatore
    assets: list[Asset] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # perdite dovute a strumenti mancanti
    warnings: list[str] = field(default_factory=list)
    inspect_files: list[str] = field(default_factory=list)  # file per l'ispezione da parte dell'assistente
    # campo semantico -> perdita dichiarata SE un assistente non fornisce quel campo con l'arricchimento
    needs_enrichment: dict[str, str] = field(default_factory=dict)


@dataclass
class Context:
    level: int
    workdir: Path
    language: str | None = None          # suggerimento lingua (es. "it")
    ocr: bool = True
    transcribe: bool = True
    sidecar_transcript: Path | None = None
    options: dict = field(default_factory=dict)

    def log(self, msg: str) -> None:
        if self.options.get("verbose"):
            print(f"[noema] {msg}", file=sys.stderr)


class Analyzer(Protocol):
    name: str
    version: str
    priority: int

    def accepts(self, path: Path, mime: str) -> bool: ...
    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis: ...


class Registry:
    def __init__(self) -> None:
        self.analyzers: list[Analyzer] = []
        self.reconstructors: dict[str, list[tuple[str, str, Callable]]] = {}
        self._plugins_loaded = False

    def register(self, analyzer: Analyzer) -> None:
        self.analyzers.append(analyzer)
        self.analyzers.sort(key=lambda a: -a.priority)

    def register_reconstructor(self, kind: str, target: str, description: str, fn: Callable) -> None:
        """fn(archive, out_path) -> Path. kind può essere '*'."""
        self.reconstructors.setdefault(kind, []).append((target, description, fn))

    def find(self, path: Path, mime: str) -> Analyzer | None:
        self.load_plugins()
        for a in self.analyzers:
            try:
                if a.accepts(path, mime):
                    return a
            except Exception:  # noqa: BLE001 — un plugin difettoso non deve bloccare gli altri
                continue
        return None

    def load_plugins(self) -> list[str]:
        """Carica plugin da entry point 'noema.plugins', da ~/.noema/plugins e da $NOEMA_PLUGIN_PATH."""
        if self._plugins_loaded:
            return []
        self._plugins_loaded = True
        loaded = []
        try:
            from importlib.metadata import entry_points
            for ep in entry_points(group="noema.plugins"):
                try:
                    ep.load()(self)
                    loaded.append(ep.name)
                except Exception as exc:  # noqa: BLE001
                    print(f"[noema] plugin {ep.name} non caricato: {exc}", file=sys.stderr)
        except Exception:  # noqa: BLE001
            pass
        dirs = [Path.home() / ".noema" / "plugins"]
        dirs += [Path(p) for p in os.environ.get("NOEMA_PLUGIN_PATH", "").split(os.pathsep) if p]
        for d in dirs:
            if not d.is_dir():
                continue
            for f in sorted(d.glob("*.py")):
                try:
                    spec = importlib.util.spec_from_file_location(f"noema_plugin_{f.stem}", f)
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)  # type: ignore[union-attr]
                    mod.register(self)
                    loaded.append(str(f))
                except Exception as exc:  # noqa: BLE001
                    print(f"[noema] plugin {f} non caricato: {exc}", file=sys.stderr)
        return loaded


REGISTRY = Registry()


def guess_mime(path: Path) -> str:
    mime, _ = mimetypes.guess_type(str(path))
    if mime:
        return mime
    with open(path, "rb") as fp:
        head = fp.read(16)
    sigs = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg",
            b"GIF8": "image/gif", b"PK\x03\x04": "application/zip", b"ID3": "audio/mpeg", b"fLaC": "audio/flac",
            b"OggS": "audio/ogg", b"RIFF": "audio/wav"}
    for sig, m in sigs.items():
        if head.startswith(sig):
            return m
    if head[4:8] == b"ftyp":
        return "video/mp4"
    try:
        with open(path, "rb") as fp:
            fp.read(4096).decode("utf-8")
        return "text/plain"
    except UnicodeDecodeError:
        return "application/octet-stream"
