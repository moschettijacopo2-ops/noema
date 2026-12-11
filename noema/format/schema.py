"""Tipi di chunk standard del formato NOEMA 1.0."""
from __future__ import annotations

from .container import ContainerReader

FORMAT_NAME = "noema"
FORMAT_VERSION = "1.0"
EXTENSION = ".nma"
MIME_TYPE = "application/x-noema-archive"

# fourcc -> (nome canonico del chunk, descrizione, livello minimo, critico)
CHUNK_TYPES: dict[str, tuple[str, str, int, bool]] = {
    "MANI": ("manifest.json", "Manifesto: origine, livello, analizzatori, provenienza", 0, True),
    "SEMA": ("semantic.json", "Strato semantico: titolo, sintesi, descrizione, parole chiave, entità, fatti", 0, False),
    "LOSS": ("loss.json", "Rapporto di perdita: cosa NON è recuperabile da questo archivio", 0, False),
    "INDX": ("index.json", "Indice di ricerca BM25 su segmenti e campi semantici", 0, False),
    "META": ("metadata.json", "Metadati tecnici dell'originale (EXIF, codec, durata, autore...)", 1, False),
    "TEXT": ("content.txt", "Testo integrale / trascrizione / OCR", 1, False),
    "SEGM": ("segments.json", "Segmenti allineati a pagine o al tempo, con testo e descrizioni", 1, False),
    "STRU": ("structure.json", "Struttura: titoli, paragrafi, tabelle, stili, scene, palette, inviluppo audio", 2, False),
    "PREV": ("", "Anteprime a bassa risoluzione (miniatura, fotogrammi chiave, contact sheet)", 2, False),
    "PRXY": ("", "Proxy percettivo a bassa qualità (immagine/audio/video)", 3, False),
    "EXTN": ("", "Chunk di estensione dei plugin (ignorabili dai lettori che non li conoscono)", 0, False),
}

ContainerReader.KNOWN_TYPES = set(CHUNK_TYPES)

KINDS = ("text", "document", "image", "audio", "video")
