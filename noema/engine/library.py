"""Libreria: insieme di archivi in una cartella, con catalogo e ricerca globale."""
from __future__ import annotations

import json
import os
from pathlib import Path

from ..format import EXTENSION, NoemaFormatError
from .reader import NoemaArchive

CACHE_NAME = ".noema-library.json"
CACHE_VERSION = 2


class Library:
    def __init__(self, root: str | os.PathLike, recursive: bool = True) -> None:
        self.root = Path(root).expanduser().resolve()
        self.recursive = recursive
        self._open: dict[str, tuple[float, NoemaArchive]] = {}
        self._catalog: dict[str, dict] = {}
        self._load_cache()

    def _load_cache(self) -> None:
        p = self.root / CACHE_NAME
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                self._catalog = data.get("entries", {}) if data.get("version") == CACHE_VERSION else {}
            except (json.JSONDecodeError, OSError, AttributeError):
                self._catalog = {}

    def _save_cache(self) -> None:
        try:
            (self.root / CACHE_NAME).write_text(json.dumps({"version": CACHE_VERSION, "entries": self._catalog},
                                                           ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass

    def files(self) -> list[Path]:
        if not self.root.is_dir():
            return []
        it = self.root.rglob(f"*{EXTENSION}") if self.recursive else self.root.glob(f"*{EXTENSION}")
        return sorted(p for p in it if p.is_file() and ".noema-work" not in p.parts)

    def archive(self, path: str | os.PathLike) -> NoemaArchive:
        p = Path(path)
        if not p.is_absolute():
            p = self.root / p
        key = str(p.resolve())
        mt = p.stat().st_mtime
        cached = self._open.get(key)
        if cached and cached[0] == mt:
            return cached[1]
        ar = NoemaArchive(p)
        self._open[key] = (mt, ar)
        return ar

    def catalog(self) -> list[dict]:
        out, changed, seen = [], False, set()
        for p in self.files():
            key = str(p.relative_to(self.root))
            seen.add(key)
            st = p.stat()
            c = self._catalog.get(key)
            if not c or c.get("mtime") != st.st_mtime or c.get("size") != st.st_size:
                try:
                    ar = self.archive(p)
                    s = ar.semantic
                    m = ar.manifest
                    c = {"mtime": st.st_mtime, "size": st.st_size, "rel": key, "id": m["id"],
                         "title": s.get("title"), "kind": m["kind"], "level": m["level"],
                         "summary": s.get("summary", {}).get("short", ""),
                         "keywords": [k["term"] for k in s.get("keywords", [])[:8]],
                         "source": m["source"], "created": m.get("created"),
                         "enriched": bool(m.get("enrichment")), "has_thumb": ar.thumbnail() is not None,
                         "palette": [p["hex"] for p in (s.get("visual") or {}).get("palette", [])][:6],
                         "ratio": round(m["source"]["bytes"] / st.st_size, 2)}
                except (NoemaFormatError, OSError, KeyError, ValueError) as exc:
                    c = {"mtime": st.st_mtime, "size": st.st_size, "rel": key, "error": str(exc)}
                self._catalog[key] = c
                changed = True
            out.append(c)
        for k in list(self._catalog):
            if k not in seen:
                del self._catalog[k]
                changed = True
        if changed:
            self._save_cache()
        return out

    def search(self, query: str, limit: int = 30, per_archive: int = 3, kind: str | None = None) -> list[dict]:
        results = []
        for c in self.catalog():
            if c.get("error") or (kind and c["kind"] != kind):
                continue
            try:
                ar = self.archive(c["rel"])
                hits = ar.search(query, limit=per_archive)
            except (NoemaFormatError, OSError):
                continue
            if hits:
                results.append({"archive": c["rel"], "title": c["title"], "kind": c["kind"], "level": c["level"],
                                "score": hits[0]["score"] + 0.25 * sum(h["score"] for h in hits[1:]),
                                "hits": hits})
        results.sort(key=lambda r: -r["score"])
        return results[:limit]

    def stats(self) -> dict:
        cat = [c for c in self.catalog() if not c.get("error")]
        src = sum(c["source"]["bytes"] for c in cat)
        arc = sum(c["size"] for c in cat)
        by_kind: dict[str, int] = {}
        for c in cat:
            by_kind[c["kind"]] = by_kind.get(c["kind"], 0) + 1
        return {"archives": len(cat), "source_bytes": src, "archive_bytes": arc,
                "ratio": round(src / arc, 2) if arc else None, "by_kind": by_kind}
