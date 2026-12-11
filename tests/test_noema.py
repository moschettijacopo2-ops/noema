"""Test end-to-end di NOEMA. Esegui: python -m pytest tests -q"""
import json
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import noema  # noqa: E402
from noema.format import ContainerReader, ContainerWriter, NoemaFormatError  # noqa: E402
from noema.format.spans import pack_spans, unpack_spans  # noqa: E402

SAMPLES = ROOT / "examples" / "originali"
HAS_FFMPEG = shutil.which("ffmpeg") is not None


# ------------------------------------------------------------------ contenitore
def test_container_roundtrip(tmp_path):
    w = ContainerWriter()
    w.add("MANI", "manifest.json", b'{"format":"noema"}', critical=True)
    w.add("TEXT", "content.txt", "ciao è".encode() * 500)
    w.add("PREV", "a.webp", b"\x00\x01" * 10, codec=0)
    p = tmp_path / "x.nma"
    w.save(p)
    r = ContainerReader(p)
    assert r.read("TEXT") == "ciao è".encode() * 500
    assert r.read("PREV", "a.webp") == b"\x00\x01" * 10
    assert r.find("MANI")[0].critical
    assert r.verify() == []


def test_container_detects_corruption(tmp_path):
    w = ContainerWriter()
    w.add("TEXT", "content.txt", b"x" * 1000, codec=0)
    p = tmp_path / "x.nma"
    w.save(p)
    data = bytearray(p.read_bytes())
    data[40] ^= 0xFF  # dentro il payload
    p.write_bytes(bytes(data))
    assert any("corrotto" in x for x in ContainerReader(p).verify())
    p.write_bytes(bytes(data[:-20]))  # troncato
    with pytest.raises(NoemaFormatError):
        ContainerReader(p)
    p.write_bytes(b"PK\x03\x04" + bytes(100))
    with pytest.raises(NoemaFormatError):
        ContainerReader(p)


def test_unknown_critical_chunk_is_reported(tmp_path):
    w = ContainerWriter()
    w.add("ZZZZ", "future", b"data", critical=True)
    p = tmp_path / "x.nma"
    w.save(p)
    assert any("critico sconosciuto" in x for x in ContainerReader(p).verify())


def test_header_layout(tmp_path):
    w = ContainerWriter()
    w.add("SEMA", "semantic.json", b"{}")
    p = tmp_path / "x.nma"
    w.save(p)
    head = p.read_bytes()[:32]
    magic, vmaj, vmin, _, toc_off, toc_len, _ = struct.unpack("<8sHHIQII", head)
    assert magic == b"NOEMA\x1a\r\n" and (vmaj, vmin) == (1, 0)
    assert p.read_bytes()[-8:] == b"AMEON\x00\x00\x00"


def test_spans_roundtrip():
    text = "Primo paragrafo abbastanza lungo da essere indicizzato.\nSecondo paragrafo anch'esso molto lungo."
    obj = [{"text": "Primo paragrafo abbastanza lungo da essere indicizzato.", "page": 1},
           {"items": ["Secondo paragrafo anch'esso molto lungo.", "corto"]}]
    packed = pack_spans(obj, text)
    assert "$s" in json.dumps(packed)
    assert unpack_spans(packed, text) == obj


# ------------------------------------------------------------------ pipeline
@pytest.fixture(scope="module")
def out(tmp_path_factory):
    return tmp_path_factory.mktemp("arch")


@pytest.mark.parametrize("level", [0, 1, 2, 3])
def test_markdown_all_levels(out, level):
    r = noema.pack(SAMPLES / "piano_idrico_valfonda.md", out / f"md{level}.nma", level)
    ar = noema.open(r["path"])
    assert ar.level == level and ar.kind == "text"
    assert ar.semantic["title"] == "Piano idrico del Comune di Valfonda 2026"
    assert ar.loss["not_recoverable"] and ar.loss["never_recoverable"]
    assert ar.verify()["ok"]
    if level == 0:
        assert ar.text == "" and not ar.container.has("TEXT")
        with pytest.raises(LookupError):
            ar.transcript()
    else:
        assert "Marta Bellandi" in ar.text
        hits = ar.search("chi coordina il piano")
        assert any("Bellandi" in h.get("snippet", "") for h in hits)
    assert ar.verify(SAMPLES / "piano_idrico_valfonda.md")["original_matches"]
    assert not ar.verify(SAMPLES / "verbale_aurora.docx")["ok"]


def test_docx_structure_and_reconstruction(out):
    r = noema.pack(SAMPLES / "verbale_aurora.docx", out / "doc.nma", 2)
    ar = noema.open(r["path"])
    assert r["ratio"] > 3
    blocks = ar.structure["blocks"]
    assert any(b["type"] == "table" for b in blocks)
    assert any(b["type"] == "heading" and "Decisioni" in b["text"] for b in blocks)
    names = {e["text"] for e in ar.semantic["entities"]}
    assert {"Luca Moretti", "Sara Conti"} <= names
    p = ar.reconstruct("docx", out / "rec.docx")
    import docx
    d = docx.Document(str(p))
    assert "Verbale riunione progetto Aurora" in "\n".join(x.text for x in d.paragraphs)
    assert len(d.tables) == 1


def test_scanned_pdf_ocr(out):
    if not shutil.which("tesseract"):
        pytest.skip("tesseract assente")
    r = noema.pack(SAMPLES / "ricevuta_scansione.pdf", out / "scan.nma", 1)
    ar = noema.open(r["path"])
    assert "1.525,00" in ar.text
    assert any(e["type"] == "amount" for e in ar.semantic["entities"])


def test_pdf_pages_and_proxy_guard(out):
    r = noema.pack(SAMPLES / "manutenzione_bici.pdf", out / "pdf.nma", 3)
    ar = noema.open(r["path"])
    hits = ar.search("pressione pneumatici")
    assert hits and any(h.get("page") == 2 for h in hits)
    assert ar.assets("PREV")
    # proxy delle pagine più pesante dell'originale -> omesso e dichiarato
    assert not ar.assets("PRXY")
    assert any("Proxy percettivo omesso" in x for x in ar.loss["not_recoverable"])


def test_image_levels(out):
    l1 = noema.open(noema.pack(SAMPLES / "locandina_festival.jpg", out / "img1.nma", 1)["path"])
    l3 = noema.open(noema.pack(SAMPLES / "locandina_festival.jpg", out / "img3.nma", 3)["path"])
    assert l1.semantic["visual"]["palette"]
    assert l1.thumbnail() is None and l3.has_proxy("proxy.webp")
    assert any("pixel" in x.lower() for x in l1.loss["not_recoverable"])
    with pytest.raises(LookupError):
        l1.reconstruct("image", out / "x.png")
    assert l3.reconstruct("image", out / "x.png").stat().st_size > 1000
    assert l1.reconstruct("svg", out / "x.svg").read_text().startswith("<svg")
    assert any("Contenuto visivo" in x for x in l1.loss["not_recoverable"])


def test_enrichment_flow(out, tmp_path):
    wd = tmp_path / "work"
    prep = noema.prepare(SAMPLES / "coffee.png", wd, 2)
    assert prep["inspect_files"] and Path(prep["enrichment_template"]).exists()
    enr = {"by": {"agent": "test"}, "title": "Tazza di caffè espresso",
           "description": "Una tazza di espresso su piattino rosso, su un tavolo di legno.",
           "entities": [{"text": "espresso", "type": "product"}], "confidence": 0.9}
    r = noema.pack(SAMPLES / "coffee.png", out / "coffee.nma", 2, enrichment=enr, workdir=wd)
    ar = noema.open(r["path"])
    assert ar.semantic["title"] == "Tazza di caffè espresso"
    assert ar.manifest["provenance"]["description"] == "assistant"
    assert not any("Contenuto visivo" in x for x in ar.loss["not_recoverable"])
    assert ar.search("piattino rosso")[0]["field"] in ("description", "summary")
    with pytest.raises(ValueError):
        noema.pack(SAMPLES / "coffee.png", out / "bad.nma", 2, enrichment={"titel": "x"})


def test_enrich_existing_archive(out):
    from noema.enrich import enrich_archive
    p = noema.pack(SAMPLES / "chelsea.png", out / "cat.nma", 0)["path"]
    enrich_archive(p, {"title": "Gatto tigrato", "description": "Primo piano di un gatto tigrato.",
                       "transcript": [{"start": 0, "end": 1, "text": "ignorato a L0"}]})
    ar = noema.open(p)
    assert ar.semantic["title"] == "Gatto tigrato" and ar.level == 0
    assert not ar.container.has("TEXT")
    assert ar.verify()["ok"]


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg assente")
def test_audio_with_sidecar_transcript(out):
    r = noema.pack(SAMPLES / "jfk.flac", out / "jfk.nma", 3)
    ar = noema.open(r["path"])
    assert "ask not what your country" in ar.text
    assert "-->" in ar.transcript("srt")
    assert ar.structure["envelope"] and ar.has_proxy("proxy.opus")
    assert r["ratio"] > 20


@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg assente")
def test_video_scenes_subtitles_slideshow(out):
    r = noema.pack(SAMPLES / "discorso_jfk.mp4", out / "v.nma", 2)
    ar = noema.open(r["path"])
    scenes = [s for s in ar.segments if s["kind"] == "scene"]
    assert len(scenes) == 3 and all(s.get("frame") for s in scenes)
    assert "fellow Americans" in ar.text  # sottotitoli incorporati
    assert any(h.get("time") is not None for h in ar.search("fellow Americans"))
    assert ar.reconstruct("slideshow", out / "s.mp4").stat().st_size > 10000
    with pytest.raises(LookupError):
        ar.reconstruct("video", out / "v.mp4")


def test_library_search(out):
    from noema import Library
    lib = Library(out)
    cat = lib.catalog()
    assert len(cat) >= 3 and all(not c.get("error") for c in cat)
    res = lib.search("Luca Moretti")
    assert res and res[0]["archive"].startswith("doc")
    assert lib.stats()["ratio"] > 1


# ------------------------------------------------------------------ interfacce
def test_cli(out):
    def run(*a):
        return subprocess.run([sys.executable, "-m", "noema", *a], capture_output=True, text=True, cwd=ROOT)
    r = run("pack", str(SAMPLES / "piano_idrico_valfonda.md"), "-o", str(out / "cli") + "/", "-l", "1")
    assert r.returncode == 0 and "Non recuperabile" in r.stdout
    arc = str(out / "cli" / "piano_idrico_valfonda.md.nma")
    assert "Cosa NON è recuperabile" in run("describe", arc).stdout
    assert "Bellandi" in run("search", arc, "coordinamento").stdout
    assert run("verify", arc).returncode == 0
    assert "docx" in run("reconstruct", arc).stdout
    assert run("text", arc, "-f", "srt").returncode == 2


def test_mcp_server(out):
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
             "params": {"name": "noema_search", "arguments": {"query": "Sara Conti"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
             "params": {"name": "noema_describe", "arguments": {"archive": "doc.nma"}}}]
    p = subprocess.run([sys.executable, "-m", "noema", "mcp", str(out)], input="\n".join(json.dumps(m) for m in msgs),
                       capture_output=True, text=True, cwd=ROOT)
    res = [json.loads(l) for l in p.stdout.splitlines()]
    assert [r["id"] for r in res] == [1, 2, 3, 4]
    assert len(res[1]["result"]["tools"]) >= 9
    assert "doc.nma" in res[2]["result"]["content"][0]["text"]
    assert "Verbale" in res[3]["result"]["content"][0]["text"]


def test_desktop_api(out):
    import threading
    import urllib.request
    from noema.desktop.server import make_server
    srv, st = make_server(str(out), 0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(base + "/api/library")  # senza token
        req = urllib.request.Request(base + "/api/library", headers={"X-Noema-Token": st.token})
        data = json.load(urllib.request.urlopen(req))
        assert data["stats"]["archives"] >= 3
        req = urllib.request.Request(base + "/api/archive?rel=doc.nma", headers={"X-Noema-Token": st.token})
        assert json.load(urllib.request.urlopen(req))["semantic"]["title"].startswith("Verbale")
        req = urllib.request.Request(base + "/api/archive?rel=../../etc/passwd", headers={"X-Noema-Token": st.token})
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(req)
    finally:
        srv.shutdown()


def test_skill_install(tmp_path):
    from noema.skill_install import install
    p = install("folder", str(tmp_path))[0]
    text = (p / "SKILL.md").read_text()
    assert text.startswith("---\nname: noema-archivist")
    assert (p / "references" / "enrichment-schema.md").exists()
