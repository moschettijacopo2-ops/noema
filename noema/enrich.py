"""Arricchimento di un archivio esistente (senza l'originale).

Permette a un assistente di aggiungere/correggere lo strato semantico di un
archivio già creato. Non può aggiungere informazioni che il livello
dell'archivio non prevede (es. una trascrizione in un archivio L0).
"""
from __future__ import annotations

import json
from pathlib import Path

from .analyzers.base import Analysis
from .builder import _j, apply_enrichment, load_enrichment, now
from .engine.index import index_docs as _index_docs
from .format.spans import pack_spans, unpack_spans
from .engine.index import build_index
from .format import ContainerReader, ContainerWriter, CODEC_RAW
from .levels import loss_report


def enrich_archive(archive: str | Path, enrichment, output: str | Path | None = None) -> dict:
    archive = Path(archive)
    r = ContainerReader(archive)
    chunks = {(e.fourcc, e.name): (e, r.read_entry(e)) for e in r.entries}
    manifest = json.loads(chunks[("MANI", "manifest.json")][1])
    sem = json.loads(chunks[("SEMA", "semantic.json")][1])
    level, kind = manifest["level"], manifest["kind"]
    text = chunks[("TEXT", "content.txt")][1].decode("utf-8") if ("TEXT", "content.txt") in chunks else ""
    segs = json.loads(chunks[("SEGM", "segments.json")][1]) if ("SEGM", "segments.json") in chunks else []
    segs = unpack_spans(segs, text)
    stru = None
    if ("STRU", "structure.json") in chunks:
        stru = unpack_spans(json.loads(chunks[("STRU", "structure.json")][1]), text)
    enr = load_enrichment(enrichment)
    if level < 1:
        enr.pop("transcript", None)
        enr.pop("segments", None)
    prov = manifest.get("provenance", {})
    segs, text, provided = apply_enrichment(sem, prov, segs, text, enr, level, kind)
    if level < 1:
        from .builder import _l0_semantic
        sem = _l0_semantic(sem)
    manifest["provenance"] = prov
    manifest.setdefault("enrichment", []).append({"by": enr.get("by", {}), "at": now(), "fields": provided})
    old_loss = json.loads(chunks[("LOSS", "loss.json")][1])
    # rimuove dalle perdite quelle risolte dall'arricchimento
    from .levels import LOSS_MATRIX
    base = set(LOSS_MATRIX.get(kind, LOSS_MATRIX["document"])[level])
    extra = [x for x in old_loss.get("not_recoverable", []) if x not in base]
    resolved_prefix = []
    if "description" in provided:
        resolved_prefix.append("Contenuto visivo (soggetti")
    if "transcript" in provided:
        resolved_prefix.append("Parlato NON trascritto")
    if "scene_descriptions" in provided:
        resolved_prefix.append("Contenuto visivo delle scene")
    extra = [x for x in extra if not any(x.startswith(p) for p in resolved_prefix)]
    loss = loss_report(kind, level, extra)
    w = ContainerWriter()
    w.add("MANI", "manifest.json", _j(manifest), critical=True)
    w.add("SEMA", "semantic.json", _j(sem))
    w.add("LOSS", "loss.json", _j(loss))
    if ("INDX", "index.json") in chunks:
        w.add("INDX", "index.json", _j(build_index(_index_docs(sem, segs, level >= 1))))
    if level >= 1:
        if text:
            w.add("TEXT", "content.txt", text.encode("utf-8"))
        if segs:
            w.add("SEGM", "segments.json", _j(pack_spans(segs, text)))
        if stru is not None:
            w.add("STRU", "structure.json", _j(pack_spans(stru, text)))
    for (fcc, name), (e, data) in chunks.items():
        if fcc in ("MANI", "SEMA", "LOSS", "INDX", "TEXT", "SEGM", "STRU"):
            continue
        w.add(fcc, name, data, codec=e.codec if fcc in ("PREV", "PRXY") else None, critical=e.critical)
    out = Path(output) if output else archive
    w.save(out)
    return {"path": str(out), "fields": provided}


__all__ = ["enrich_archive", "Analysis"]
