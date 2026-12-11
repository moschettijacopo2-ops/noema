"""Livelli di conservazione e matrice delle perdite.

Ogni livello include tutto ciò che contengono i livelli inferiori.
Nessun livello conserva l'originale bit-per-bit: NOEMA è un formato di
archiviazione *semantica*. L'impronta SHA-256 dell'originale è però sempre
salvata, così è possibile verificare se un file è l'originale di un archivio.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Level:
    number: int
    key: str
    name: str
    purpose: str
    keeps: tuple[str, ...]


LEVELS: dict[int, Level] = {
    0: Level(0, "index", "L0 · Impronta",
             "Catalogare e ritrovare: sapere cosa era il contenuto.",
             ("metadati essenziali e impronta SHA-256 dell'originale", "titolo, sintesi breve",
              "parole chiave, argomenti, entità principali", "indice di ricerca sui campi semantici")),
    1: Level(1, "semantic", "L1 · Semantico",
             "Conservare il significato: leggere, citare, cercare dentro il contenuto.",
             ("tutto L0", "testo integrale / trascrizione / testo OCR", "sintesi estesa e descrizione dettagliata",
              "segmenti allineati a pagine o al tempo", "metadati tecnici completi (EXIF, codec, autore...)",
              "fatti ed entità con riferimento al segmento")),
    2: Level(2, "structural", "L2 · Strutturale",
             "Ricostruire in modo approssimato: forma e organizzazione del contenuto.",
             ("tutto L1", "struttura del documento (titoli, elenchi, tabelle, stili di base)",
              "miniature e fotogrammi chiave a bassa risoluzione", "palette colori, scene video, inviluppo audio")),
    3: Level(3, "proxy", "L3 · Proxy percettivo",
             "Rivedere/riascoltare il contenuto in qualità ridotta.",
             ("tutto L2", "immagine proxy (max 768 px, WebP)", "audio proxy (mono, Opus 24 kbit/s)",
              "video proxy (max 360p, H.264/AV1 a bassa velocità)")),
}

DEFAULT_LEVEL = 2

# Ciò che resta SEMPRE irrecuperabile, a qualunque livello.
ALWAYS_LOST = (
    "Il file originale bit-per-bit (è conservata solo la sua impronta SHA-256 per verifica).",
    "Firme digitali, DRM, metadati proprietari non riconosciuti dagli analizzatori.",
)

# Matrice delle perdite: tipo -> livello -> informazioni NON recuperabili a quel livello.
LOSS_MATRIX: dict[str, dict[int, tuple[str, ...]]] = {
    "text": {
        0: ("Il testo integrale: restano solo sintesi, parole chiave ed entità.",),
        1: ("Codifica, fine riga e spaziature esatte possono essere normalizzate.",),
        2: ("Codifica e spaziature esatte possono essere normalizzate.",),
        3: ("Codifica e spaziature esatte possono essere normalizzate.",),
    },
    "document": {
        0: ("Il testo integrale e la sua formulazione esatta.", "Impaginazione, caratteri, immagini incorporate.",
            "Tabelle e valori numerici non citati nella sintesi."),
        1: ("Impaginazione, font, colori, interlinea, intestazioni/piè di pagina grafici.",
            "Immagini, grafici e disegni incorporati (solo eventuale testo/descrizione).",
            "Struttura delle tabelle (il contenuto testuale resta).",
            "Formule, campi calcolati, macro, revisioni, commenti nascosti."),
        2: ("Impaginazione esatta, font, colori, posizionamento assoluto degli elementi.",
            "Immagini incorporate oltre la miniatura a bassa risoluzione.",
            "Formule, macro, cronologia revisioni, oggetti incorporati (OLE)."),
        3: ("Impaginazione esatta e font originali (ricostruzione con stile generico).",
            "Formule, macro, cronologia revisioni, oggetti incorporati (OLE)."),
    },
    "image": {
        0: ("Tutti i pixel: l'immagine non è visualizzabile, solo descritta in breve.",
            "Composizione, colori, dettagli non citati."),
        1: ("Tutti i pixel: resta descrizione testuale, testo OCR, metadati EXIF e palette dei colori.",
            "Composizione esatta, proporzioni degli oggetti, sfumature, texture."),
        2: ("Dettaglio oltre la miniatura (max 160 px): volti, testo minuto, texture non riconoscibili.",
            "Fedeltà cromatica (compressione con perdita)."),
        3: ("Dettaglio oltre 768 px di lato; fedeltà cromatica e gamma dinamica originali.",
            "Profondità colore >8 bit, canale alfa di precisione, livelli (PSD/RAW)."),
    },
    "audio": {
        0: ("Tutto il suono: resta solo la descrizione sintetica.",),
        1: ("Il suono: timbro delle voci, intonazione, musica, rumori ed effetti.",
            "Parole non riconosciute dal trascrittore (se assente: tutto il parlato).",
            "Sovrapposizioni tra parlanti e attribuzione certa dei parlanti."),
        2: ("Il suono: resta l'inviluppo di volume (forma d'onda grossolana) e i segmenti di attività.",
            "Timbro, intonazione, musica."),
        3: ("Qualità audio: mono, banda ridotta (~8-12 kHz), artefatti di compressione.",
            "Stereo/spazializzazione, dinamica originale, frequenze alte."),
    },
    "video": {
        0: ("Immagini e suono: resta solo la descrizione sintetica.",),
        1: ("Tutte le immagini e il suono: restano trascrizione, sottotitoli, elenco scene e descrizioni.",
            "Movimento, gesti, espressioni, testo a schermo non OCR-izzato."),
        2: ("Movimento: restano solo fotogrammi chiave a bassa risoluzione per scena.",
            "Il suono (resta l'inviluppo di volume e la trascrizione)."),
        3: ("Risoluzione (max 360p), fluidità (fps ridotti), qualità audio (mono a bassa velocità).",
            "Dettagli fini, testo piccolo a schermo, tracce audio/sottotitoli secondarie."),
    },
}


def loss_report(kind: str, level: int, missing_capabilities: list[str] | None = None,
                extra: list[str] | None = None) -> dict:
    """Costruisce il rapporto di perdita per un archivio concreto."""
    kind = kind if kind in LOSS_MATRIX else "document"
    lost = list(LOSS_MATRIX[kind][level])
    for m in missing_capabilities or []:
        lost.append(m)
    lost.extend(extra or [])
    lvl = LEVELS[level]
    return {
        "level": level,
        "level_name": lvl.name,
        "kind": kind,
        "kept": list(lvl.keeps),
        "not_recoverable": lost,
        "never_recoverable": list(ALWAYS_LOST),
        "upgrade_possible": "Solo ripartendo dall'originale: un archivio non può mai essere promosso a un livello superiore.",
    }


def level_from_any(value) -> int:
    if isinstance(value, int) or (isinstance(value, str) and value.isdigit()):
        n = int(value)
        if n in LEVELS:
            return n
    if isinstance(value, str):
        v = value.lower().lstrip("l")
        if v.isdigit() and int(v) in LEVELS:
            return int(v)
        for lvl in LEVELS.values():
            if lvl.key == value.lower():
                return lvl.number
    raise ValueError(f"livello non valido: {value!r} (usa 0-3 o index/semantic/structural/proxy)")
