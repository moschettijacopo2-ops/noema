"""Server MCP (Model Context Protocol) su stdio, senza dipendenze.

Rende gli archivi NOEMA leggibili da qualsiasi assistente compatibile MCP:
elencare, descrivere, leggere, cercare, ricostruire, creare e arricchire archivi.

Configurazione tipica (client MCP):
    {"mcpServers": {"noema": {"command": "noema", "args": ["mcp", "/percorso/archivi"]}}}
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import Path

from . import __version__
from .levels import LEVELS, LOSS_MATRIX

PROTOCOL = "2025-06-18"

TOOLS = [
    {"name": "noema_list", "description": "Elenca gli archivi NOEMA (.nma) della libreria con titolo, tipo, livello e sintesi.",
     "inputSchema": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["text", "document", "image", "audio", "video"]}}}},
    {"name": "noema_describe", "description": "Descrizione completa di un archivio: sintesi, descrizione, entità, metadati e cosa NON è recuperabile.",
     "inputSchema": {"type": "object", "properties": {"archive": {"type": "string", "description": "percorso relativo alla libreria o assoluto"}}, "required": ["archive"]}},
    {"name": "noema_read", "description": "Testo integrale o trascrizione di un archivio (livello >= L1). Formati: txt, md, srt, vtt. Supporta paginazione per caratteri.",
     "inputSchema": {"type": "object", "properties": {"archive": {"type": "string"}, "format": {"type": "string", "enum": ["txt", "md", "srt", "vtt"]},
                                                     "offset": {"type": "integer"}, "max_chars": {"type": "integer"}}, "required": ["archive"]}},
    {"name": "noema_search", "description": "Ricerca a testo libero (multilingua) in un archivio o in tutta la libreria; restituisce estratti con pagina/istante.",
     "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}, "archive": {"type": "string", "description": "facoltativo: limita a un archivio"},
                                                     "limit": {"type": "integer"}}, "required": ["query"]}},
    {"name": "noema_segments", "description": "Segmenti di un archivio (pagine, scene, battute) con tempi, descrizioni e testo; filtrabili per intervallo di tempo o pagina.",
     "inputSchema": {"type": "object", "properties": {"archive": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"},
                                                     "page": {"type": "integer"}, "kind": {"type": "string"}}, "required": ["archive"]}},
    {"name": "noema_reconstruct", "description": "Ricostruisce il contenuto in un file (md, html, json, txt, docx, image, svg, srt, vtt, audio, video, slideshow, contactsheet). Senza 'target' elenca i formati disponibili.",
     "inputSchema": {"type": "object", "properties": {"archive": {"type": "string"}, "target": {"type": "string"}, "output": {"type": "string"}}, "required": ["archive"]}},
    {"name": "noema_create", "description": "Crea un archivio da un file locale. level: 0 impronta, 1 semantico, 2 strutturale, 3 proxy. 'enrichment' è l'oggetto di arricchimento semantico (vedi skill).",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "level": {"type": "integer", "minimum": 0, "maximum": 3},
                                                     "output": {"type": "string"}, "enrichment": {"type": "object"}, "language": {"type": "string"}}, "required": ["path"]}},
    {"name": "noema_prepare", "description": "Fase 1 dell'archiviazione assistita: analizza il file e restituisce i fotogrammi/pagine da osservare e il modello di arricchimento da compilare.",
     "inputSchema": {"type": "object", "properties": {"path": {"type": "string"}, "workdir": {"type": "string"}, "level": {"type": "integer"}}, "required": ["path", "workdir"]}},
    {"name": "noema_enrich", "description": "Aggiunge o corregge lo strato semantico di un archivio esistente con un oggetto di arricchimento.",
     "inputSchema": {"type": "object", "properties": {"archive": {"type": "string"}, "enrichment": {"type": "object"}}, "required": ["archive", "enrichment"]}},
    {"name": "noema_levels", "description": "Livelli di conservazione e matrice di ciò che NON è recuperabile per tipo di contenuto.",
     "inputSchema": {"type": "object", "properties": {}}},
]


class Server:
    def __init__(self, folder: str) -> None:
        from .engine import Library
        self.root = Path(folder).expanduser()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lib = Library(self.root)

    def _path(self, p: str) -> Path:
        q = Path(p).expanduser()
        return q if q.is_absolute() else self.root / q

    def _ar(self, p: str):
        return self.lib.archive(self._path(p))

    # ------------------------------------------------------------------ strumenti
    def noema_list(self, kind=None):
        return [{k: c.get(k) for k in ("rel", "title", "kind", "level", "summary", "keywords", "ratio", "error")}
                for c in self.lib.catalog() if not kind or c.get("kind") == kind]

    def noema_describe(self, archive):
        return self._ar(archive).describe()

    def noema_read(self, archive, format="txt", offset=0, max_chars=20000):
        t = self._ar(archive).transcript(format)
        part = t[offset:offset + max_chars]
        more = offset + max_chars < len(t)
        return part + (f"\n\n[… continua: offset={offset + max_chars}, totale {len(t)} caratteri]" if more else "")

    def noema_search(self, query, archive=None, limit=10):
        if archive:
            return self._ar(archive).search(query, limit)
        return self.lib.search(query, limit=limit)

    def noema_segments(self, archive, start=None, end=None, page=None, kind=None):
        out = []
        for i, s in enumerate(self._ar(archive).segments):
            if kind and s.get("kind") != kind:
                continue
            if page is not None and s.get("page") != page:
                continue
            if start is not None and (s.get("end") or 0) < start:
                continue
            if end is not None and (s.get("start") or 0) > end:
                continue
            out.append({"index": i, **s})
        return out[:500]

    def noema_reconstruct(self, archive, target=None, output=None):
        ar = self._ar(archive)
        if not target:
            return ar.reconstruct_targets()
        out = Path(output).expanduser() if output else self.root / "ricostruzioni"
        if not output:
            out.mkdir(exist_ok=True)
        p = ar.reconstruct(target, out)
        return {"output": str(p), "note": "Ricostruzione approssimata: vedi la sezione 'Cosa NON è recuperabile'.",
                "not_recoverable": ar.loss.get("not_recoverable", [])}

    def noema_create(self, path, level=2, output=None, enrichment=None, language=None):
        from .builder import pack
        src = Path(path).expanduser()
        out = Path(output).expanduser() if output else self.root / (src.name + ".nma")
        return pack(src, out, int(level), enrichment=enrichment, language=language)

    def noema_prepare(self, path, workdir, level=2):
        from .builder import prepare
        return prepare(Path(path).expanduser(), Path(workdir).expanduser(), int(level))

    def noema_enrich(self, archive, enrichment):
        from .enrich import enrich_archive
        return enrich_archive(self._path(archive), enrichment)

    def noema_levels(self):
        return {"levels": {n: {"name": l.name, "purpose": l.purpose, "keeps": l.keeps} for n, l in LEVELS.items()},
                "not_recoverable": LOSS_MATRIX}

    # ------------------------------------------------------------------ JSON-RPC
    def handle(self, msg: dict) -> dict | None:
        mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
        if method == "initialize":
            return self._ok(mid, {"protocolVersion": params.get("protocolVersion", PROTOCOL),
                                  "capabilities": {"tools": {"listChanged": False}, "resources": {}},
                                  "serverInfo": {"name": "noema", "version": __version__},
                                  "instructions": "Archivi semantici NOEMA (.nma). Ogni archivio dichiara cosa NON è "
                                                  "recuperabile: riportalo sempre all'utente quando ricostruisci o citi."})
        if method in ("notifications/initialized", "notifications/cancelled") or mid is None:
            return None
        if method == "ping":
            return self._ok(mid, {})
        if method == "tools/list":
            return self._ok(mid, {"tools": TOOLS})
        if method == "resources/list":
            return self._ok(mid, {"resources": [
                {"uri": f"noema://{c['rel']}", "name": c.get("title") or c["rel"], "mimeType": "text/markdown",
                 "description": c.get("summary", "")[:200]} for c in self.lib.catalog() if not c.get("error")]})
        if method == "resources/read":
            rel = params["uri"].removeprefix("noema://")
            return self._ok(mid, {"contents": [{"uri": params["uri"], "mimeType": "text/markdown",
                                                "text": self._ar(rel).context()}]})
        if method == "tools/call":
            name, args = params.get("name"), params.get("arguments") or {}
            if not any(t["name"] == name for t in TOOLS):
                return self._err(mid, -32602, f"strumento sconosciuto: {name}")
            try:
                res = getattr(self, name)(**args)
                text = res if isinstance(res, str) else json.dumps(res, ensure_ascii=False, indent=1)
                return self._ok(mid, {"content": [{"type": "text", "text": text}], "isError": False})
            except Exception as exc:  # noqa: BLE001
                return self._ok(mid, {"content": [{"type": "text", "text": f"Errore: {exc}"}], "isError": True})
        return self._err(mid, -32601, f"metodo non supportato: {method}")

    @staticmethod
    def _ok(mid, result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    @staticmethod
    def _err(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}


def main(folder: str) -> None:
    srv = Server(folder)
    stdin = sys.stdin.buffer if hasattr(sys.stdin, "buffer") else sys.stdin
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = Server._err(None, -32700, "JSON non valido")
        else:
            try:
                out = srv.handle(msg)
            except Exception as exc:  # noqa: BLE001
                traceback.print_exc(file=sys.stderr)
                out = Server._err(msg.get("id"), -32603, str(exc))
        if out is not None:
            sys.stdout.write(json.dumps(out, ensure_ascii=False) + "\n")
            sys.stdout.flush()
