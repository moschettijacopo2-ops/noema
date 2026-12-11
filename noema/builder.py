"""Pipeline di creazione degli archivi: analisi -> semantica -> arricchimento -> codifica per livello."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import json
import shutil
import tempfile
import uuid
from dataclasses import asdict
from pathlib import Path

from . import __version__, nlp
from .analyzers import REGISTRY, Analysis, Asset, Context, guess_mime
from .engine.index import build_index, index_docs as _index_docs
from .format.spans import pack_spans
from .format import ContainerWriter, FORMAT_VERSION, CODEC_RAW
from .levels import LEVELS, loss_report

ENRICH_FIELDS = ("title", "language", "summary_short", "summary_long", "description", "keywords", "topics",
                 "entities", "facts", "segments", "transcript", "visual", "notes", "confidence")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for block in iter(lambda: fp.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def now() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


# ----------------------------------------------------------------------------- analisi
def analyze(path: Path, level: int, workdir: Path, *, language: str | None = None, ocr: bool = True,
            transcribe: bool = True, sidecar: Path | None = None, options: dict | None = None) -> tuple[Analysis, dict]:
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    mime = guess_mime(path)
    analyzer = REGISTRY.find(path, mime)
    workdir.mkdir(parents=True, exist_ok=True)
    ctx = Context(level=level, workdir=workdir, language=language, ocr=ocr, transcribe=transcribe,
                  sidecar_transcript=sidecar, options=options or {})
    if analyzer is None:
        a = Analysis(kind="document", mime=mime, analyzer="generic/1.0")
        a.missing.append(f"Nessun analizzatore per il tipo '{mime}': conservati solo metadati di base.")
    else:
        ctx.log(f"analizzatore: {analyzer.name}")
        a = analyzer.analyze(path, mime, ctx)
    st = path.stat()
    source = {"filename": path.name, "mime": mime, "bytes": st.st_size, "sha256": sha256_file(path),
              "modified": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).replace(microsecond=0).isoformat()}
    return a, source


def heuristic_semantics(a: Analysis, source: dict) -> tuple[dict, dict]:
    """Strato semantico locale. Ritorna (semantic, provenance)."""
    text = a.text or ""
    sem: dict = {}
    prov: dict = {}
    lang = nlp.detect_language(text) if text else "und"
    sem["language"] = lang
    prov["language"] = "heuristic"
    stem = Path(source["filename"]).stem.replace("_", " ").replace("-", " ")
    title = a.title or (nlp.guess_title(text, stem) if a.kind in ("text", "document") and text else stem)
    sem["title"] = title.strip()[:200]
    prov["title"] = "extractor" if a.title else "heuristic"
    if a.semantic.get("description"):
        sem["description"] = a.semantic["description"]
        prov["description"] = "extractor"
    if len(text.split()) >= 25:
        short = nlp.summarize(text, n=2, max_chars=320)
        long = nlp.summarize(text, n=7, max_chars=1800)
        sem["summary"] = {"short": short, "long": long}
        prov["summary"] = "heuristic"
        if "description" not in sem:
            sem["description"] = long
            prov["description"] = "heuristic"
    else:
        desc = sem.get("description") or (text.strip()[:300] if text.strip() else f"File {source['mime']}")
        sem["summary"] = {"short": desc[:320], "long": desc}
        prov["summary"] = prov.get("description", "heuristic")
    kw_src = text if text.strip() else ""
    kw = nlp.keywords(kw_src, lang, 15) if kw_src else []
    sem["keywords"] = kw
    prov["keywords"] = "heuristic"
    sem["topics"] = [k["term"] for k in kw[:5]]
    prov["topics"] = "heuristic"
    sem["entities"] = nlp.entities(text) if text else []
    prov["entities"] = "heuristic"
    sem["facts"] = []
    for k in ("visual", "audio", "video", "table_header", "json_keys"):
        if k in a.semantic:
            sem[k] = a.semantic[k]
    return sem, prov


def load_enrichment(path_or_obj) -> dict:
    if isinstance(path_or_obj, dict):
        e = path_or_obj
    else:
        e = json.loads(Path(path_or_obj).read_text(encoding="utf-8"))
    unknown = [k for k in e if k not in ENRICH_FIELDS and k not in ("noema_enrichment", "by", "$schema")]
    if unknown:
        raise ValueError(f"campi di arricchimento sconosciuti: {', '.join(unknown)} (ammessi: {', '.join(ENRICH_FIELDS)})")
    return e


def apply_enrichment(sem: dict, prov: dict, segments: list[dict], text: str, enr: dict, level: int,
                     kind: str) -> tuple[list[dict], str, list[str]]:
    """Fonde l'arricchimento dell'assistente. Ritorna (segmenti, testo, campi forniti)."""
    provided = []
    tag = "assistant"

    def setf(key, value, field=None):
        sem[key] = value
        prov[field or key] = tag
        provided.append(field or key)

    if enr.get("title"):
        setf("title", str(enr["title"])[:200])
    if enr.get("language"):
        setf("language", enr["language"])
    if enr.get("summary_short") or enr.get("summary_long"):
        s = dict(sem.get("summary", {}))
        if enr.get("summary_short"):
            s["short"] = enr["summary_short"]
        if enr.get("summary_long"):
            s["long"] = enr["summary_long"]
        setf("summary", s)
    if enr.get("description"):
        setf("description", enr["description"])
    if enr.get("keywords"):
        setf("keywords", [k if isinstance(k, dict) else {"term": k, "score": round(1 - i * 0.04, 3)}
                          for i, k in enumerate(enr["keywords"])])
    if enr.get("topics"):
        setf("topics", list(enr["topics"]))
    if enr.get("entities"):
        ents = [e if isinstance(e, dict) else {"text": e, "type": "other"} for e in enr["entities"]]
        # mantiene le entità euristiche strutturate (date, importi, email) non coperte dall'assistente
        have = {nlp.normalize(e["text"]) for e in ents}
        ents += [e for e in sem.get("entities", []) if e["type"] in ("date", "amount", "email", "url", "percent")
                 and nlp.normalize(e["text"]) not in have]
        setf("entities", ents)
    if enr.get("facts"):
        setf("facts", [f if isinstance(f, dict) else {"text": f} for f in enr["facts"]])
    if enr.get("visual"):
        v = dict(sem.get("visual", {}))
        v.update(enr["visual"])
        setf("visual", v)
    if enr.get("notes"):
        setf("notes", enr["notes"])
    if enr.get("confidence") is not None:
        sem["confidence"] = enr["confidence"]
    if enr.get("transcript") and level >= 1:
        tr = [{"kind": "speech", "start": t.get("start"), "end": t.get("end"), "text": t["text"],
               **({"speaker": t["speaker"]} if t.get("speaker") else {})} for t in enr["transcript"]]
        segments = [s for s in segments if s.get("kind") not in ("speech", "activity")] + tr
        for s in segments:
            if s.get("kind") == "scene":
                s["text"] = " ".join(t["text"] for t in tr if t.get("start") is not None
                                     and s["start"] <= t["start"] < s["end"])
        text = "\n".join(t["text"] for t in tr)
        prov["transcript"] = tag
        provided.append("transcript")
    if enr.get("segments"):
        n = 0
        for upd in enr["segments"]:
            m = upd.get("match", {})
            target = None
            if "index" in m and 0 <= int(m["index"]) < len(segments):
                target = segments[int(m["index"])]
            else:
                for s in segments:
                    if all(s.get(k) == v for k, v in m.items()):
                        target = s
                        break
            if target is not None:
                for k in ("description", "speaker", "title"):
                    if upd.get(k):
                        target[k] = upd[k]
                target["by"] = tag
                n += 1
        if n:
            prov["segments"] = tag
            provided.append("segment_descriptions")
            if any(s.get("kind") == "scene" for s in segments):
                provided.append("scene_descriptions")
    return segments, text, provided


# ----------------------------------------------------------------------------- codifica
def _l0_semantic(sem: dict) -> dict:
    out = {k: sem[k] for k in ("title", "language", "topics", "confidence") if k in sem}
    out["summary"] = {"short": sem.get("summary", {}).get("short", "")}
    out["keywords"] = sem.get("keywords", [])[:10]
    out["entities"] = sem.get("entities", [])[:10]
    if sem.get("description"):
        d = sem["description"]
        out["description"] = d if len(d) <= 400 else d[:400].rsplit(" ", 1)[0] + "…"
    if "visual" in sem:
        out["visual"] = {k: v for k, v in sem["visual"].items() if k in ("palette", "orientation", "objects",
                                                                          "setting")}
    return out


def encode(out: Path, a: Analysis, source: dict, sem: dict, prov: dict, level: int,
           enrichment_meta: list[dict], missing_extra: list[str], store_index: bool = False) -> dict:
    w = ContainerWriter()
    report = loss_report(a.kind, level, a.missing + missing_extra)
    segments = a.segments
    if level < 2:
        segments = [{k: v for k, v in s.items() if k != "frame"} for s in segments]
    manifest = {
        "format": "noema", "format_version": FORMAT_VERSION, "id": str(uuid.uuid4()), "created": now(),
        "generator": f"noema/{__version__}", "level": level, "level_name": LEVELS[level].name,
        "kind": a.kind, "source": source, "analyzer": a.analyzer, "capabilities": sorted(set(a.capabilities)),
        "provenance": prov, "enrichment": enrichment_meta, "warnings": a.warnings,
        "stats": {"text_chars": len(a.text) if level >= 1 else 0, "segments": len(segments) if level >= 1 else 0},
    }
    w.add("MANI", "manifest.json", _j(manifest), critical=True)
    w.add("SEMA", "semantic.json", _j(sem if level >= 1 else _l0_semantic(sem)))
    if store_index:  # facoltativo: i lettori ricostruiscono l'indice se manca
        idx_sem = sem if level >= 1 else _l0_semantic(sem)
        w.add("INDX", "index.json", _j(build_index(_index_docs(idx_sem, segments, level >= 1))))
    text = a.text if level >= 1 else ""
    if level >= 1:
        w.add("META", "metadata.json", _j(a.metadata))
        if text:
            w.add("TEXT", "content.txt", text.encode("utf-8"))
        if segments:
            w.add("SEGM", "segments.json", _j(pack_spans(segments, text)))
    if level >= 2 and a.structure:
        w.add("STRU", "structure.json", _j(pack_spans(a.structure, text)))
    assets = [x for x in a.assets if x.min_level <= level]
    proxy_bytes = sum(len(x.data) for x in assets if x.fourcc == "PRXY")
    if proxy_bytes and proxy_bytes > 0.5 * source["bytes"]:
        # il proxy non avrebbe senso: sarebbe pesante quanto l'originale (es. PDF vettoriali)
        assets = [x for x in assets if x.fourcc != "PRXY"]
        report["not_recoverable"].append(
            "Proxy percettivo omesso: avrebbe occupato più della metà dell'originale; restano le miniature L2.")
    for asset in assets:
        w.add(asset.fourcc, asset.name, asset.data, codec=CODEC_RAW)
    w.add("LOSS", "loss.json", _j(report))
    size = w.save(out)
    return {"path": str(out), "bytes": size, "source_bytes": source["bytes"], "level": level, "kind": a.kind,
            "ratio": round(source["bytes"] / size, 2) if size else None, "id": manifest["id"],
            "title": sem.get("title"), "not_recoverable": report["not_recoverable"]}


def _j(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


# ----------------------------------------------------------------------------- cache dell'analisi
def save_analysis(workdir: Path, a: Analysis, source: dict, level: int, sem: dict, prov: dict) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    adir = workdir / "assets"
    adir.mkdir(exist_ok=True)
    d = asdict(a)
    assets = []
    for i, asset in enumerate(a.assets):
        fn = f"{i:04d}_{asset.fourcc}_{asset.name.replace('/', '__')}"
        (adir / fn).write_bytes(asset.data)
        assets.append({"fourcc": asset.fourcc, "name": asset.name, "mime": asset.mime, "min_level": asset.min_level,
                       "file": fn})
    d["assets"] = assets
    payload = {"noema_analysis": 1, "generator": __version__, "level": level, "source": source, "analysis": d,
               "heuristic_semantic": sem, "provenance": prov}
    p = workdir / "analysis.json"
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return p


def load_analysis(workdir: Path) -> tuple[Analysis, dict, int, dict, dict]:
    payload = json.loads((workdir / "analysis.json").read_text(encoding="utf-8"))
    d = payload["analysis"]
    assets = [Asset(x["fourcc"], x["name"], (workdir / "assets" / x["file"]).read_bytes(), x["mime"], x["min_level"])
              for x in d.pop("assets")]
    a = Analysis(**d)
    a.assets = assets
    return a, payload["source"], payload["level"], payload["heuristic_semantic"], payload["provenance"]


def enrichment_template(a: Analysis, sem: dict) -> dict:
    """Modello di arricchimento precompilato che l'assistente completa."""
    seg_hint = []
    for i, s in enumerate(a.segments[:200]):
        if s.get("kind") in ("scene", "page", "region"):
            h = {"match": {"index": i}, "description": s.get("description", "")}
            if s.get("start") is not None:
                h["_time"] = f"{s.get('start')}–{s.get('end')} s"
            seg_hint.append(h)
    return {
        "noema_enrichment": "1.0",
        "by": {"agent": "", "model": "", "skill": "noema-archivist/1.0"},
        "title": sem.get("title", ""),
        "language": sem.get("language", ""),
        "summary_short": "",
        "summary_long": "",
        "description": "",
        "keywords": [k["term"] for k in sem.get("keywords", [])[:10]],
        "topics": sem.get("topics", []),
        "entities": [{"text": e["text"], "type": e["type"]} for e in sem.get("entities", [])[:15]],
        "facts": [],
        "segments": [s for s in seg_hint if not s["description"]][:120],
        "notes": "",
        "confidence": 0.8,
    }


# ----------------------------------------------------------------------------- API di alto livello
def pack(path: str | Path, out: str | Path | None = None, level: int = 2, *, enrichment=None,
         workdir: str | Path | None = None, language: str | None = None, ocr: bool = True, transcribe: bool = True,
         sidecar: str | Path | None = None, options: dict | None = None) -> dict:
    """Crea un archivio .nma da un file. Ritorna un riepilogo (dimensioni, rapporto, perdite)."""
    path = Path(path)
    out = Path(out) if out else path.with_name(path.name + ".nma")
    tmp = None
    wd = Path(workdir) if workdir else None
    cached = wd is not None and (wd / "analysis.json").exists()
    if cached:
        a, source, alevel, sem, prov = load_analysis(wd)
        if source["sha256"] != sha256_file(path):
            raise ValueError("l'analisi nella cartella di lavoro appartiene a un file diverso")
        if alevel < level:
            cached = False
    if not cached:
        if wd is None:
            tmp = Path(tempfile.mkdtemp(prefix="noema_"))
            wd = tmp
        a, source = analyze(path, level, wd, language=language, ocr=ocr, transcribe=transcribe,
                            sidecar=Path(sidecar) if sidecar else None, options=options)
        sem, prov = heuristic_semantics(a, source)
    try:
        enrichment_meta, provided = [], []
        if enrichment is not None:
            enr = load_enrichment(enrichment)
            a.segments, a.text, provided = apply_enrichment(sem, prov, a.segments, a.text, enr, level, a.kind)
            if "transcript" in provided:
                sem2, _ = heuristic_semantics(a, source)  # ricalcola parole chiave/entità sul nuovo testo
                for k in ("keywords", "topics", "entities", "summary"):
                    if prov.get(k) != "assistant":
                        sem[k] = sem2[k]
            enrichment_meta.append({"by": enr.get("by", {}), "at": now(), "fields": provided})
        missing_extra = [msg for field, msg in a.needs_enrichment.items()
                         if field not in provided and not (field == "description" and "description" in provided)]
        return encode(out, a, source, sem, prov, level, enrichment_meta, missing_extra,
                      store_index=bool((options or {}).get("store_index")))
    finally:
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)


def prepare(path: str | Path, workdir: str | Path, level: int = 2, **kw) -> dict:
    """Fase 1 del flusso con assistente: analizza e prepara i file da ispezionare e il modello di arricchimento."""
    wd = Path(workdir)
    a, source = analyze(Path(path), level, wd, language=kw.get("language"), ocr=kw.get("ocr", True),
                        transcribe=kw.get("transcribe", True),
                        sidecar=Path(kw["sidecar"]) if kw.get("sidecar") else None, options=kw.get("options"))
    sem, prov = heuristic_semantics(a, source)
    save_analysis(wd, a, source, level, sem, prov)
    tpl = enrichment_template(a, sem)
    (wd / "enrichment.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8")
    excerpt = a.text[:6000]
    (wd / "text_excerpt.txt").write_text(excerpt, encoding="utf-8")
    return {
        "workdir": str(wd), "kind": a.kind, "mime": a.mime, "analyzer": a.analyzer, "level": level,
        "title_guess": sem.get("title"), "language_guess": sem.get("language"),
        "text_chars": len(a.text), "segments": len(a.segments),
        "inspect_files": a.inspect_files, "text_excerpt": str(wd / "text_excerpt.txt"),
        "enrichment_template": str(wd / "enrichment.json"),
        "needs_enrichment": a.needs_enrichment, "missing": a.missing, "warnings": a.warnings,
        "capabilities": a.capabilities,
    }


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")
