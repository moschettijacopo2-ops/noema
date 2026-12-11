"""Programma desktop NOEMA: server locale + interfaccia web in una finestra.

Se è installato `pywebview` l'interfaccia si apre in una finestra nativa, altrimenti nel browser
predefinito. Il server ascolta solo su 127.0.0.1 e richiede un token casuale per ogni chiamata API.
"""
from __future__ import annotations

import json
import mimetypes
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
import traceback
import uuid
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

from .. import __version__
from ..engine import Library
from ..levels import LEVELS, LOSS_MATRIX, ALWAYS_LOST

STATIC = Path(__file__).parent / "static"


class State:
    def __init__(self, folder: str) -> None:
        self.token = secrets.token_urlsafe(24)
        self.set_folder(folder)
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()
        self.upload_dir = Path(tempfile.mkdtemp(prefix="noema_upload_"))

    def set_folder(self, folder: str) -> None:
        p = Path(folder).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        self.folder = p
        self.lib = Library(p)

    def safe_rel(self, rel: str) -> Path:
        p = (self.folder / rel).resolve()
        if self.folder not in p.parents and p != self.folder:
            raise PermissionError("percorso fuori dalla libreria")
        return p

    def new_job(self, label: str) -> dict:
        job = {"id": uuid.uuid4().hex[:10], "label": label, "status": "in coda", "started": time.time(),
               "result": None, "error": None}
        with self.lock:
            self.jobs[job["id"]] = job
        return job


def run_pack_job(state: State, job: dict, src: Path, level: int, enrichment=None, cleanup: bool = False,
                 lang: str | None = None) -> None:
    from ..builder import pack
    try:
        job["status"] = "analisi in corso"
        files = [p for p in sorted(src.rglob("*")) if p.is_file() and p.suffix != ".nma"
                 and not p.name.startswith(".")] if src.is_dir() else [src]
        results = []
        for i, f in enumerate(files, 1):
            job["status"] = f"analisi {i}/{len(files)}: {f.name}"
            out = state.folder / (f.name + ".nma")
            n = 2
            while out.exists():
                out = state.folder / f"{f.name} ({n}).nma"
                n += 1
            try:
                r = pack(f, out, level, enrichment=enrichment, language=lang)
                r["rel"] = str(out.relative_to(state.folder))
                results.append(r)
            except Exception as exc:  # noqa: BLE001
                results.append({"file": f.name, "error": str(exc)})
        job["result"] = results
        job["status"] = "completato"
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc()
        job["error"] = str(exc)
        job["status"] = "errore"
    finally:
        if cleanup:
            shutil.rmtree(src.parent if src.is_file() else src, ignore_errors=True)


def archive_payload(state: State, rel: str) -> dict:
    ar = state.lib.archive(state.safe_rel(rel))
    info = ar.info()
    segs = ar.segments
    text = ar.text if ar.level >= 1 else ""
    return {
        "rel": rel, "info": info, "manifest": ar.manifest, "semantic": ar.semantic, "loss": ar.loss,
        "metadata": ar.metadata, "segments": segs[:3000], "segments_total": len(segs),
        "structure": {k: v for k, v in ar.structure.items() if k in ("envelope", "activity", "audio_stats",
                                                                    "color_grid", "grid_cols", "pages")},
        "has_blocks": bool(ar.structure.get("blocks")),
        "text": text[:300000], "text_total": len(text),
        "assets": ar.assets(), "targets": ar.reconstruct_targets(),
        "describe": ar.describe(),
    }


class Handler(BaseHTTPRequestHandler):
    server_version = f"NoemaDesktop/{__version__}"
    state: State

    def log_message(self, fmt, *args):  # silenzioso
        if os.environ.get("NOEMA_DEBUG"):
            super().log_message(fmt, *args)

    # ------------------------------------------------------------------ helper
    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, code: int, msg: str) -> None:
        self._json({"error": msg}, code)

    def _auth(self, q: dict) -> bool:
        tok = self.headers.get("X-Noema-Token") or (q.get("t") or [""])[0]
        if not secrets.compare_digest(tok, self.state.token):
            self._error(403, "token non valido")
            return False
        return True

    def _body(self) -> bytes:
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    # ------------------------------------------------------------------ GET
    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        q = parse_qs(u.query)
        S = self.state
        try:
            if u.path in ("/", "/index.html"):
                html = (STATIC / "index.html").read_text(encoding="utf-8")
                html = html.replace("__TOKEN__", S.token).replace("__VERSION__", __version__)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8",
                                  {"Content-Security-Policy": "default-src 'self'; img-src 'self' data: blob:; "
                                   "media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self'"})
            if u.path.startswith("/static/"):
                f = (STATIC / u.path[len("/static/"):]).resolve()
                if STATIC.resolve() not in f.parents or not f.is_file():
                    return self._error(404, "non trovato")
                return self._send(200, f.read_bytes(), mimetypes.guess_type(str(f))[0] or "application/octet-stream")
            if not u.path.startswith("/api/") or not self._auth(q):
                return None if u.path.startswith("/api/") else self._error(404, "non trovato")
            p = u.path[5:]
            if p == "library":
                return self._json({"folder": str(S.folder), "stats": S.lib.stats(), "archives": S.lib.catalog()})
            if p == "archive":
                return self._json(archive_payload(S, q["rel"][0]))
            if p in ("asset", "thumb"):
                ar = S.lib.archive(S.safe_rel(q["rel"][0]))
                if p == "thumb":
                    t = ar.thumbnail()
                    if not t:
                        return self._error(404, "nessuna anteprima")
                    data, mime = t
                else:
                    data = ar.asset(q["fourcc"][0], q["name"][0])
                    if data is None:
                        return self._error(404, "risorsa assente")
                    name = q["name"][0]
                    mime = {"opus": "audio/ogg", "webp": "image/webp", "mp4": "video/mp4"}.get(
                        name.rsplit(".", 1)[-1], "application/octet-stream")
                return self._send(200, data, mime, {"Cache-Control": "private, max-age=3600"})
            if p == "search":
                kind = (q.get("kind") or [None])[0] or None
                return self._json(S.lib.search(q["q"][0], limit=50, kind=kind))
            if p == "jobs":
                return self._json(sorted(S.jobs.values(), key=lambda j: -j["started"])[:30])
            if p == "levels":
                return self._json({"levels": {n: {"name": l.name, "key": l.key, "purpose": l.purpose,
                                                  "keeps": l.keeps} for n, l in LEVELS.items()},
                                   "loss": LOSS_MATRIX, "always": ALWAYS_LOST})
            if p == "download":
                f = S.safe_rel(q["rel"][0])
                if not f.is_file():
                    return self._error(404, "file assente")
                return self._send(200, f.read_bytes(), mimetypes.guess_type(str(f))[0] or "application/octet-stream",
                                  {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(f.name)}"})
            return self._error(404, "endpoint sconosciuto")
        except KeyError as exc:
            return self._error(400, f"parametro mancante: {exc}")
        except PermissionError as exc:
            return self._error(403, str(exc))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._error(500, str(exc))

    # ------------------------------------------------------------------ POST
    def do_POST(self):  # noqa: N802
        u = urlparse(self.path)
        q = parse_qs(u.query)
        S = self.state
        if not u.path.startswith("/api/") or not self._auth(q):
            return
        p = u.path[5:]
        try:
            if p == "upload":
                name = Path(self.headers.get("X-Filename", "file")).name
                from urllib.parse import unquote
                name = Path(unquote(name)).name or "file"
                level = int(self.headers.get("X-Level", "2"))
                d = S.upload_dir / uuid.uuid4().hex[:8]
                d.mkdir()
                dst = d / name
                remaining = int(self.headers.get("Content-Length") or 0)
                with open(dst, "wb") as fp:
                    while remaining > 0:
                        chunk = self.rfile.read(min(1 << 20, remaining))
                        if not chunk:
                            break
                        fp.write(chunk)
                        remaining -= len(chunk)
                job = S.new_job(name)
                threading.Thread(target=run_pack_job, args=(S, job, dst, level), kwargs={"cleanup": True},
                                 daemon=True).start()
                return self._json(job)
            body = json.loads(self._body() or b"{}")
            if p == "pack-path":
                src = Path(body["path"]).expanduser()
                if not src.exists():
                    return self._error(400, "percorso inesistente")
                job = S.new_job(src.name)
                threading.Thread(target=run_pack_job, args=(S, job, src, int(body.get("level", 2))),
                                 daemon=True).start()
                return self._json(job)
            if p == "folder":
                S.set_folder(body["folder"])
                return self._json({"folder": str(S.folder)})
            if p == "reconstruct":
                ar = S.lib.archive(S.safe_rel(body["rel"]))
                outdir = S.folder / "ricostruzioni"
                outdir.mkdir(exist_ok=True)
                out = ar.reconstruct(body["target"], outdir)
                return self._json({"path": str(out), "rel": str(out.relative_to(S.folder))})
            if p == "enrich":
                from ..enrich import enrich_archive
                return self._json(enrich_archive(S.safe_rel(body["rel"]), body["enrichment"]))
            if p == "verify":
                return self._json(S.lib.archive(S.safe_rel(body["rel"])).verify())
            if p == "delete":
                f = S.safe_rel(body["rel"])
                if f.suffix != ".nma":
                    return self._error(400, "si possono eliminare solo archivi .nma")
                f.unlink()
                return self._json({"deleted": body["rel"]})
            return self._error(404, "endpoint sconosciuto")
        except LookupError as exc:
            return self._error(409, str(exc))
        except (KeyError, ValueError) as exc:
            return self._error(400, str(exc))
        except PermissionError as exc:
            return self._error(403, str(exc))
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            return self._error(500, str(exc))


def make_server(folder: str, port: int = 0) -> tuple[ThreadingHTTPServer, State]:
    state = State(folder)
    handler = type("BoundHandler", (Handler,), {"state": state})
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    return srv, state


def serve(folder: str, port: int = 0, open_window: bool = True) -> None:
    srv, state = make_server(folder, port)
    url = f"http://127.0.0.1:{srv.server_address[1]}/?t={state.token}"
    print(f"NOEMA Desktop {__version__} — libreria: {state.folder}")
    print(f"Interfaccia: {url}")
    print("Ctrl+C per uscire.")
    if open_window:
        try:
            import webview  # pywebview: finestra nativa
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            webview.create_window("NOEMA — Archivi semantici", url, width=1360, height=880)
            webview.start()
            srv.shutdown()
            return
        except ImportError:
            webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        shutil.rmtree(state.upload_dir, ignore_errors=True)


if __name__ == "__main__":
    serve(sys.argv[1] if len(sys.argv) > 1 else str(Path.home() / "NoemaArchivi"))
