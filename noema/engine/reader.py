"""Motore di lettura e interpretazione degli archivi NOEMA."""
from __future__ import annotations

import functools
import json
import os
from pathlib import Path

from ..format import ContainerReader, NoemaFormatError
from ..levels import LEVELS
from ..tools import fmt_time
from ..format.spans import unpack_spans
from .index import build_index, index_docs, query_index


class NoemaArchive:
    """Archivio aperto in sola lettura. I chunk sono caricati pigramente e messi in cache."""

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = Path(path)
        self.container = ContainerReader(self.path)
        if not self.container.has("MANI"):
            raise NoemaFormatError("manifesto mancante")
        self.manifest: dict = self._json("MANI")
        if self.manifest.get("format") != "noema":
            raise NoemaFormatError("manifesto non valido")

    # ------------------------------------------------------------------ accesso ai chunk
    @functools.lru_cache(maxsize=None)
    def _json(self, fourcc: str):
        raw = self.container.read(fourcc)
        return json.loads(raw) if raw is not None else None

    @property
    def level(self) -> int:
        return int(self.manifest["level"])

    @property
    def kind(self) -> str:
        return self.manifest["kind"]

    @property
    def semantic(self) -> dict:
        return self._json("SEMA") or {}

    @property
    def loss(self) -> dict:
        return self._json("LOSS") or {}

    @property
    def metadata(self) -> dict:
        return self._json("META") or {}

    @functools.cached_property
    def segments(self) -> list[dict]:
        return unpack_spans(self._json("SEGM") or [], self.text)

    @functools.cached_property
    def structure(self) -> dict:
        return unpack_spans(self._json("STRU") or {}, self.text)

    @functools.cached_property
    def text(self) -> str:
        raw = self.container.read("TEXT")
        return raw.decode("utf-8") if raw else ""

    @functools.cached_property
    def index(self) -> dict:
        idx = self._json("INDX")
        if idx:
            return idx
        return build_index(index_docs(self.semantic, self.segments, self.level >= 1))

    def assets(self, fourcc: str | None = None) -> list[dict]:
        return [e.to_dict() for e in self.container.entries if e.fourcc in ("PREV", "PRXY", "EXTN")
                and (fourcc is None or e.fourcc == fourcc)]

    def has_proxy(self, name: str) -> bool:
        return self.container.has("PRXY", name)

    def asset(self, fourcc: str, name: str) -> bytes | None:
        return self.container.read(fourcc, name)

    def thumbnail(self) -> tuple[bytes, str] | None:
        for fcc, name in (("PREV", "thumb.webp"), ("PRXY", "proxy.webp")):
            d = self.asset(fcc, name)
            if d:
                return d, "image/webp"
        prev = [e for e in self.container.entries if e.fourcc == "PREV" and e.name.endswith(".webp")]
        if prev:
            return self.container.read_entry(prev[0]), "image/webp"
        return None

    # ------------------------------------------------------------------ interpretazione
    def info(self) -> dict:
        src = self.manifest["source"]
        size = self.container.size
        return {
            "path": str(self.path), "id": self.manifest["id"], "title": self.semantic.get("title"),
            "kind": self.kind, "level": self.level, "level_name": self.manifest.get("level_name"),
            "source": src, "archive_bytes": size,
            "ratio": round(src["bytes"] / size, 2) if size else None,
            "created": self.manifest.get("created"), "generator": self.manifest.get("generator"),
            "language": self.semantic.get("language"),
            "enriched_by_assistant": bool(self.manifest.get("enrichment")),
            "chunks": [e.to_dict() for e in self.container.entries],
        }

    def verify(self, original: str | os.PathLike | None = None) -> dict:
        problems = self.container.verify()
        res = {"ok": not problems, "problems": problems}
        if original is not None:
            from ..builder import sha256_file
            h = sha256_file(Path(original))
            res["original_matches"] = h == self.manifest["source"]["sha256"]
            res["ok"] = res["ok"] and res["original_matches"]
        return res

    def describe(self, fmt: str = "text") -> str:
        """Descrizione leggibile: cosa è il contenuto, cosa contiene, cosa NON è recuperabile."""
        s, m = self.semantic, self.manifest
        if fmt == "json":
            return json.dumps({"manifest": m, "semantic": s, "loss": self.loss}, ensure_ascii=False, indent=2)
        L = []
        L.append(f"# {s.get('title') or m['source']['filename']}")
        L.append("")
        L.append(f"- Tipo: {self.kind} ({m['source']['mime']}) · Livello: {m.get('level_name')}")
        L.append(f"- Originale: {m['source']['filename']} · {_hsize(m['source']['bytes'])} → archivio "
                 f"{_hsize(self.container.size)} (×{self.info()['ratio']})")
        if s.get("language") and s["language"] != "und":
            L.append(f"- Lingua: {s['language']}")
        if m.get("enrichment"):
            by = m["enrichment"][-1].get("by", {})
            L.append(f"- Semantica arricchita da: {by.get('agent') or 'assistente'} {by.get('model') or ''}".rstrip())
        else:
            L.append("- Semantica: generata localmente (euristica, estrattiva)")
        L.append("")
        summ = s.get("summary", {})
        if summ.get("short"):
            L += ["## Sintesi", summ["short"], ""]
        if summ.get("long") and summ.get("long") != summ.get("short"):
            L += ["## Sintesi estesa", summ["long"], ""]
        if s.get("description") and s.get("description") not in (summ.get("long"), summ.get("short")):
            L += ["## Descrizione", s["description"], ""]
        vis = s.get("visual") or {}
        if vis:
            extra = []
            for k, lab in (("setting", "Ambiente"), ("people", "Persone"), ("objects", "Oggetti"), ("style", "Stile")):
                if vis.get(k):
                    v = vis[k]
                    extra.append(f"- {lab}: {', '.join(v) if isinstance(v, list) else v}")
            if vis.get("palette"):
                extra.append("- Colori: " + ", ".join(f"{p['name']} {round(p['share'] * 100)}%" for p in vis["palette"]))
            if extra:
                L += ["## Aspetto visivo"] + extra + [""]
        if s.get("keywords"):
            L += ["## Parole chiave", ", ".join(k["term"] for k in s["keywords"]), ""]
        if s.get("topics"):
            L += ["## Argomenti", ", ".join(s["topics"]), ""]
        if s.get("entities"):
            L += ["## Entità", ", ".join(f"{e['text']} ({e.get('type', '?')})" for e in s["entities"][:25]), ""]
        if s.get("facts"):
            L += ["## Fatti"] + [f"- {f['text']}" for f in s["facts"]] + [""]
        scenes = [x for x in self.segments if x.get("kind") == "scene" and (x.get("description") or x.get("text"))]
        if scenes:
            L.append("## Scene")
            for sc in scenes[:60]:
                d = sc.get("description") or sc.get("text", "")[:160]
                L.append(f"- [{fmt_time(sc.get('start'))}–{fmt_time(sc.get('end'))}] {d}")
            L.append("")
        md = self.metadata
        tech = {k: v for k, v in md.items() if k not in ("streams", "exif") and not isinstance(v, (dict, list))}
        if tech:
            L += ["## Metadati tecnici"] + [f"- {k}: {v}" for k, v in list(tech.items())[:20]] + [""]
        if md.get("exif"):
            L += ["## EXIF"] + [f"- {k}: {v}" for k, v in md["exif"].items()] + [""]
        L += self._loss_lines()
        return "\n".join(L).strip() + "\n"

    def _loss_lines(self) -> list[str]:
        lo = self.loss
        L = ["## Cosa NON è recuperabile da questo archivio"]
        L += [f"- {x}" for x in lo.get("not_recoverable", [])]
        L += [f"- {x}" for x in lo.get("never_recoverable", [])]
        return L + [""]

    def transcript(self, fmt: str = "txt") -> str:
        """Testo integrale / trascrizione. fmt: txt | md | srt | vtt."""
        if self.level < 1:
            raise LookupError("Archivio di livello L0: il testo integrale non è stato conservato.")
        timed = [s for s in self.segments if s.get("kind") == "speech" and s.get("start") is not None]
        if fmt in ("srt", "vtt"):
            if not timed:
                raise LookupError("Nessuna trascrizione temporizzata in questo archivio.")

            def ts(t: float, sep: str) -> str:
                h, r = divmod(t, 3600)
                m, s = divmod(r, 60)
                return f"{int(h):02d}:{int(m):02d}:{int(s):02d}{sep}{int(round((s % 1) * 1000)):03d}"
            sep = "," if fmt == "srt" else "."
            out = [] if fmt == "srt" else ["WEBVTT", ""]
            for i, s in enumerate(timed, 1):
                if fmt == "srt":
                    out.append(str(i))
                end = s.get("end") or s["start"] + 2
                out += [f"{ts(s['start'], sep)} --> {ts(end, sep)}", s["text"], ""]
            return "\n".join(out)
        if fmt == "md" and timed:
            return "\n".join(f"**[{fmt_time(s['start'])}]**{' ' + s['speaker'] + ':' if s.get('speaker') else ''} "
                             f"{s['text']}  " for s in timed)
        return self.text

    def search(self, query: str, limit: int = 10) -> list[dict]:
        """Ricerca a testo libero (BM25, multilingua con stemming) con estratti di contesto."""
        hits = query_index(self.index, query, limit)
        segs = self.segments
        out = []
        for h in hits:
            ref = h["ref"]
            item = {"score": h["score"], "field": h["field"], "ref": ref, "matched": h["matched"]}
            if ref.startswith("seg:"):
                s = segs[int(ref[4:])] if int(ref[4:]) < len(segs) else {}
                txt = " ".join(x for x in (s.get("text"), s.get("description"), s.get("screen_text")) if x)
                item["snippet"] = _snippet(txt, h["matched"])
                for k in ("page", "start", "end", "kind", "section", "id", "frame"):
                    if s.get(k) is not None:
                        item[k] = s[k]
                if s.get("start") is not None:
                    item["time"] = fmt_time(s["start"])
            elif ref.startswith("fact:"):
                item["snippet"] = self.semantic.get("facts", [])[int(ref[5:])].get("text", "")
            else:
                v = self.semantic.get(ref)
                if isinstance(v, dict):
                    v = " ".join(str(x) for x in v.values() if isinstance(x, str))
                elif isinstance(v, list):
                    v = ", ".join(x.get("term") or x.get("text") or "" if isinstance(x, dict) else str(x) for x in v)
                item["snippet"] = _snippet(str(v or ""), h["matched"])
            out.append(item)
        return out

    def context(self, max_chars: int = 24000) -> str:
        """Pacchetto di contesto per un assistente: descrizione completa + testo, troncato a max_chars."""
        head = self.describe()
        if self.level >= 1 and self.text:
            body = self.transcript("md") if self.kind in ("audio", "video") else self.text
            room = max_chars - len(head) - 200
            if room > 500:
                cut = body[:room]
                head += "\n## Contenuto testuale\n" + cut + ("\n\n[… troncato …]" if len(body) > room else "") + "\n"
        return head[:max_chars]

    def reconstruct(self, target: str, out: str | os.PathLike) -> Path:
        from .reconstruct import reconstruct
        return reconstruct(self, target, Path(out))

    def reconstruct_targets(self) -> list[dict]:
        from .reconstruct import available_targets
        return available_targets(self)


def _snippet(text: str, matched: list[str], width: int = 220) -> str:
    from ..nlp import normalize, stem
    if not text:
        return ""
    low = normalize(text)
    pos = -1
    for m in matched:
        pos = low.find(m)
        if pos >= 0:
            break
    if pos < 0 or len(text) <= width:
        return text[:width] + ("…" if len(text) > width else "")
    a = max(0, pos - width // 3)
    return ("…" if a else "") + text[a:a + width].strip() + ("…" if a + width < len(text) else "")


def _hsize(n: float) -> str:
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024 or u == "GB":
            return f"{n:.0f} {u}" if u == "B" else f"{n:.1f} {u}"
        n /= 1024
    return str(n)


def open_archive(path) -> NoemaArchive:
    return NoemaArchive(path)


def level_name(n: int) -> str:
    return LEVELS[n].name
