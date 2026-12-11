"""Interfaccia a riga di comando `noema`."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .levels import DEFAULT_LEVEL, LEVELS, LOSS_MATRIX, level_from_any


def _print(obj, as_json: bool) -> None:
    if as_json:
        print(json.dumps(obj, ensure_ascii=False, indent=2))
    elif isinstance(obj, str):
        print(obj)
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def _hs(n: int) -> str:
    from .engine.reader import _hsize
    return _hsize(n)


def cmd_pack(a) -> int:
    from .builder import pack
    level = level_from_any(a.level)
    files = [Path(f) for f in a.files]
    rc = 0
    for f in files:
        if f.is_dir():
            targets = [p for p in sorted(f.rglob("*")) if p.is_file() and p.suffix != ".nma"
                       and not p.name.startswith(".")]
        else:
            targets = [f]
        for t in targets:
            out = None
            if a.output:
                o = Path(a.output)
                as_dir = o.is_dir() or a.output.endswith(("/", "\\")) or len(targets) > 1 or len(files) > 1
                out = o / (t.name + ".nma") if as_dir else o
                if out.parent:
                    out.parent.mkdir(parents=True, exist_ok=True)
            try:
                r = pack(t, out, level, enrichment=a.enrich, workdir=a.workdir, language=a.lang,
                         ocr=not a.no_ocr, transcribe=not a.no_transcribe, sidecar=a.transcript,
                         options={"verbose": a.verbose, "whisper_model": a.whisper_model})
            except Exception as exc:  # noqa: BLE001
                print(f"✗ {t}: {exc}", file=sys.stderr)
                rc = 1
                continue
            if a.json:
                _print(r, True)
            else:
                print(f"✓ {t.name} → {r['path']}")
                print(f"  {LEVELS[level].name} · {_hs(r['source_bytes'])} → {_hs(r['bytes'])} (×{r['ratio']})")
                if not a.quiet:
                    print("  Non recuperabile:")
                    for x in r["not_recoverable"]:
                        print(f"   - {x}")
    return rc


def cmd_prepare(a) -> int:
    from .builder import prepare
    r = prepare(a.file, a.workdir, level_from_any(a.level), language=a.lang, ocr=not a.no_ocr,
                transcribe=not a.no_transcribe, sidecar=a.transcript, options={"verbose": a.verbose})
    _print(r, True)
    return 0


def cmd_describe(a) -> int:
    from .engine import NoemaArchive
    ar = NoemaArchive(a.archive)
    print(ar.describe("json" if a.json else "text"))
    return 0


def cmd_context(a) -> int:
    from .engine import NoemaArchive
    print(NoemaArchive(a.archive).context(a.max_chars))
    return 0


def cmd_text(a) -> int:
    from .engine import NoemaArchive
    try:
        print(NoemaArchive(a.archive).transcript(a.format))
    except LookupError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2
    return 0


def cmd_search(a) -> int:
    from .engine import Library, NoemaArchive
    p = Path(a.target)
    if p.is_dir():
        res = Library(p).search(a.query, limit=a.limit, kind=a.kind)
        if a.json:
            _print(res, True)
            return 0
        if not res:
            print("Nessun risultato.")
        for r in res:
            print(f"■ {r['title']}  [{r['kind']}, L{r['level']}]  {r['archive']}  (punteggio {r['score']:.2f})")
            for h in r["hits"]:
                loc = f"p.{h['page']} " if h.get("page") else f"{h['time']} " if h.get("time") else ""
                print(f"    · {loc}{h.get('snippet', '')[:200]}")
        return 0
    hits = NoemaArchive(p).search(a.query, a.limit)
    if a.json:
        _print(hits, True)
        return 0
    if not hits:
        print("Nessun risultato.")
    for h in hits:
        loc = f"p.{h['page']} " if h.get("page") else f"{h['time']} " if h.get("time") else f"[{h['field']}] "
        print(f"· {loc}{h.get('snippet', '')[:240]}  ({h['score']:.2f})")
    return 0


def cmd_reconstruct(a) -> int:
    from .engine import NoemaArchive
    ar = NoemaArchive(a.archive)
    if a.list or not a.target:
        for t in ar.reconstruct_targets():
            mark = "✓" if t["available"] else "✗"
            print(f"{mark} {t['target']:<13} {t['description']}" + ("" if t["available"] else f"  ({t['reason']})"))
        return 0
    out = Path(a.output) if a.output else Path.cwd()
    try:
        p = ar.reconstruct(a.target, out)
    except LookupError as exc:
        print(f"✗ {exc}", file=sys.stderr)
        return 2
    print(f"✓ ricostruito: {p}")
    print("  Nota: ricostruzione approssimata. Vedi 'noema loss' per ciò che non è recuperabile.")
    return 0


def cmd_info(a) -> int:
    from .engine import NoemaArchive
    ar = NoemaArchive(a.archive)
    i = ar.info()
    if a.json:
        _print(i, True)
        return 0
    print(f"{i['title']}\n  id {i['id']} · {i['kind']} · {i['level_name']} · creato {i['created']} da {i['generator']}")
    print(f"  originale {i['source']['filename']} ({_hs(i['source']['bytes'])}, sha256 {i['source']['sha256'][:16]}…)")
    print(f"  archivio {_hs(i['archive_bytes'])} (×{i['ratio']})  arricchito da assistente: "
          f"{'sì' if i['enriched_by_assistant'] else 'no'}")
    print("  chunk:")
    for c in i["chunks"]:
        print(f"    {c['type']} {c['name']:<28} {_hs(c['stored_bytes']):>9} ({c['codec']})")
    return 0


def cmd_loss(a) -> int:
    if a.archive:
        from .engine import NoemaArchive
        lo = NoemaArchive(a.archive).loss
        if a.json:
            _print(lo, True)
            return 0
        print(f"{lo['level_name']} · tipo {lo['kind']}\nConservato:")
        for x in lo["kept"]:
            print(f"  + {x}")
        print("NON recuperabile:")
        for x in lo["not_recoverable"] + lo["never_recoverable"]:
            print(f"  - {x}")
        return 0
    for kind, rows in LOSS_MATRIX.items():
        print(f"\n== {kind} ==")
        for n, items in rows.items():
            print(f"  {LEVELS[n].name}")
            for x in items:
                print(f"    - {x}")
    return 0


def cmd_levels(a) -> int:
    for lvl in LEVELS.values():
        print(f"{lvl.name}  ({lvl.key})\n  {lvl.purpose}")
        for k in lvl.keeps:
            print(f"   + {k}")
    print(f"\nLivello predefinito: L{DEFAULT_LEVEL}. Per le perdite dettagliate: noema loss")
    return 0


def cmd_verify(a) -> int:
    from .engine import NoemaArchive
    r = NoemaArchive(a.archive).verify(a.original)
    if r["ok"]:
        print("✓ integro" + (" · l'originale corrisponde" if a.original else ""))
        return 0
    for p in r["problems"]:
        print(f"✗ {p}")
    if a.original and not r.get("original_matches"):
        print("✗ il file indicato NON è l'originale di questo archivio")
    return 1


def cmd_enrich(a) -> int:
    from .enrich import enrich_archive
    r = enrich_archive(a.archive, a.enrichment, a.output)
    print(f"✓ arricchito: {r['path']} · campi: {', '.join(r['fields'])}")
    return 0


def cmd_library(a) -> int:
    from .engine import Library
    lib = Library(a.folder)
    if a.json:
        _print({"stats": lib.stats(), "archives": lib.catalog()}, True)
        return 0
    s = lib.stats()
    print(f"{s['archives']} archivi · originali {_hs(s['source_bytes'])} → {_hs(s['archive_bytes'])} (×{s['ratio']})")
    for c in lib.catalog():
        if c.get("error"):
            print(f"  ✗ {c['rel']}: {c['error']}")
        else:
            print(f"  L{c['level']} {c['kind']:<8} {c['title'][:60]:<60} {c['rel']}")
    return 0


def cmd_desktop(a) -> int:
    from .desktop.server import serve
    serve(a.folder, port=a.port, open_window=not a.no_open)
    return 0


def cmd_mcp(a) -> int:
    from .mcp_server import main
    main(a.folder)
    return 0


def cmd_install_skill(a) -> int:
    from .skill_install import install, package_zip
    if a.target == "zip":
        print(f"✓ skill impacchettata: {package_zip(a.dest or 'noema-archivist.zip')}")
        return 0
    for p in install(a.target, a.dest):
        print(f"✓ skill installata in {p}")
    return 0


def cmd_doctor(a) -> int:
    from . import tools
    from .analyzers import REGISTRY
    checks = [("ffmpeg (audio/video)", bool(tools.which("ffmpeg"))),
              ("tesseract (OCR)", bool(tools.which("tesseract"))),
              ("Pillow (immagini)", tools.has_pillow()),
              ("trascrizione locale", tools.transcriber_available() or False)]
    for mod, label in (("pypdf", "pypdf (PDF)"), ("pypdfium2", "pypdfium2 (miniature PDF)"),
                       ("docx", "python-docx (DOCX)")):
        try:
            __import__(mod)
            checks.append((label, True))
        except ImportError:
            checks.append((label, False))
    for label, ok in checks:
        print(f"  {'✓' if ok else '✗'} {label}{': ' + ok if isinstance(ok, str) else ''}")
    if tools.which("tesseract"):
        print(f"    lingue OCR: {', '.join(tools.tesseract_langs())}")
    plugins = REGISTRY.load_plugins()
    print(f"  analizzatori: {', '.join(x.name for x in REGISTRY.analyzers)}")
    if plugins:
        print(f"  plugin: {', '.join(plugins)}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    P = argparse.ArgumentParser(prog="noema", description="NOEMA — archiviazione semantica universale (.nma)")
    P.add_argument("--version", action="version", version=f"noema {__version__}")
    sub = P.add_subparsers(dest="cmd", required=True)

    def common_analysis(p):
        p.add_argument("-l", "--level", default=str(DEFAULT_LEVEL), help="0-3 o index/semantic/structural/proxy")
        p.add_argument("--lang", help="lingua prevalente (it, en, ...) per OCR e trascrizione")
        p.add_argument("--no-ocr", action="store_true")
        p.add_argument("--no-transcribe", action="store_true")
        p.add_argument("--transcript", help="file di trascrizione/sottotitoli da usare (srt, vtt, txt)")
        p.add_argument("-v", "--verbose", action="store_true")

    p = sub.add_parser("pack", help="crea archivi .nma da file o cartelle")
    p.add_argument("files", nargs="+")
    p.add_argument("-o", "--output", help="file o cartella di destinazione")
    p.add_argument("-e", "--enrich", help="JSON di arricchimento semantico prodotto da un assistente")
    p.add_argument("-w", "--workdir", help="cartella di lavoro di 'prepare' (riusa l'analisi)")
    p.add_argument("--whisper-model", default="small")
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--json", action="store_true")
    common_analysis(p)
    p.set_defaults(fn=cmd_pack)

    p = sub.add_parser("prepare", help="analizza e prepara i file per l'arricchimento da parte di un assistente")
    p.add_argument("file")
    p.add_argument("-w", "--workdir", required=True)
    common_analysis(p)
    p.set_defaults(fn=cmd_prepare)

    p = sub.add_parser("enrich", help="aggiunge/aggiorna lo strato semantico di un archivio esistente")
    p.add_argument("archive")
    p.add_argument("enrichment")
    p.add_argument("-o", "--output")
    p.set_defaults(fn=cmd_enrich)

    for name, fn, hlp in (("describe", cmd_describe, "descrizione leggibile del contenuto e delle perdite"),
                          ("info", cmd_info, "informazioni tecniche e chunk")):
        p = sub.add_parser(name, help=hlp)
        p.add_argument("archive")
        p.add_argument("--json", action="store_true")
        p.set_defaults(fn=fn)

    p = sub.add_parser("context", help="pacchetto di contesto compatto per un assistente")
    p.add_argument("archive")
    p.add_argument("--max-chars", type=int, default=24000)
    p.set_defaults(fn=cmd_context)

    p = sub.add_parser("text", help="testo integrale / trascrizione")
    p.add_argument("archive")
    p.add_argument("-f", "--format", default="txt", choices=["txt", "md", "srt", "vtt"])
    p.set_defaults(fn=cmd_text)

    p = sub.add_parser("search", help="cerca in un archivio o in una cartella di archivi")
    p.add_argument("target", help="archivio .nma o cartella")
    p.add_argument("query")
    p.add_argument("-n", "--limit", type=int, default=10)
    p.add_argument("--kind", choices=["text", "document", "image", "audio", "video"])
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_search)

    p = sub.add_parser("reconstruct", help="ricostruisce il contenuto (elenca i formati senza argomenti)")
    p.add_argument("archive")
    p.add_argument("target", nargs="?")
    p.add_argument("-o", "--output")
    p.add_argument("--list", action="store_true")
    p.set_defaults(fn=cmd_reconstruct)

    p = sub.add_parser("loss", help="cosa NON è recuperabile (per un archivio o la matrice completa)")
    p.add_argument("archive", nargs="?")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_loss)

    p = sub.add_parser("levels", help="descrive i livelli di conservazione")
    p.set_defaults(fn=cmd_levels)

    p = sub.add_parser("verify", help="verifica integrità (e opzionalmente corrispondenza con l'originale)")
    p.add_argument("archive")
    p.add_argument("original", nargs="?")
    p.set_defaults(fn=cmd_verify)

    p = sub.add_parser("library", help="catalogo di una cartella di archivi")
    p.add_argument("folder")
    p.add_argument("--json", action="store_true")
    p.set_defaults(fn=cmd_library)

    p = sub.add_parser("desktop", help="avvia il programma desktop di gestione")
    p.add_argument("folder", nargs="?", default=str(Path.home() / "NoemaArchivi"))
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--no-open", action="store_true")
    p.set_defaults(fn=cmd_desktop)

    p = sub.add_parser("mcp", help="server MCP (stdio) per assistenti compatibili")
    p.add_argument("folder", nargs="?", default=str(Path.home() / "NoemaArchivi"))
    p.set_defaults(fn=cmd_mcp)

    p = sub.add_parser("install-skill", help="installa la skill 'noema-archivist' per un assistente")
    p.add_argument("--target", default="claude", choices=["claude", "project", "folder", "zip"])
    p.add_argument("--dest", help="cartella di destinazione (con --target folder)")
    p.set_defaults(fn=cmd_install_skill)

    p = sub.add_parser("doctor", help="verifica gli strumenti opzionali disponibili")
    p.set_defaults(fn=cmd_doctor)
    return P


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    a = build_parser().parse_args(argv)
    return a.fn(a) or 0


if __name__ == "__main__":
    sys.exit(main())
