# Specifica del formato NOEMA 1.0 (`.nma`)

Stato: stabile · Tipo MIME: `application/x-noema-archive` · Estensione: `.nma`

NOEMA è un contenitore binario a chunk per archivi **semantici**: non conserva i byte dell'originale ma il
suo significato (descrizione, testo, struttura, entità) e, a seconda del livello, rappresentazioni
percettive ridotte. Ogni archivio dichiara esplicitamente cosa **non** è recuperabile.

## 1. Struttura binaria

Tutti gli interi sono little-endian.

```
+---------------------------+  offset 0
| HEADER (32 byte)          |
+---------------------------+  offset 32
| payload chunk 1           |
| payload chunk 2           |
| ...                       |
+---------------------------+  toc_offset
| TOC                       |
+---------------------------+
| FOOTER (8 byte)           |
+---------------------------+
```

### Header

| Offset | Tipo | Campo | Valore |
|---|---|---|---|
| 0 | 8 byte | magic | `4E 4F 45 4D 41 1A 0D 0A` (`NOEMA\x1a\r\n`) |
| 8 | u16 | versione maggiore | `1` |
| 10 | u16 | versione minore | `0` |
| 12 | u32 | flag | `0` (riservato) |
| 16 | u64 | toc_offset | posizione della TOC |
| 24 | u32 | toc_length | lunghezza della TOC in byte |
| 28 | u32 | toc_crc32 | CRC-32 (IEEE) della TOC |

Il magic contiene `\x1a\r\n` per rilevare trasferimenti in modalità testo (come PNG).

### TOC

```
u32 count
ripetuto count volte:
  4 byte  fourcc       tipo del chunk, ASCII (es. "SEMA")
  u8      codec        0 = nessuno, 1 = zlib, 2 = xz/LZMA2, 3 = bzip2
  u8      flags        bit 0 = CRITICO
  u16     name_len
  u64     offset       posizione assoluta del payload
  u64     stored_len   lunghezza compressa
  u64     raw_len      lunghezza decompressa
  32 byte sha256       SHA-256 dei byte DECOMPRESSI
  name_len byte        nome del chunk, UTF-8 (es. "frames/0003.webp")
```

La coppia (fourcc, nome) è unica nell'archivio.

### Footer

`41 4D 45 4F 4E 00 00 00` (`AMEON` + 3 zeri). Se manca, il file è troncato.

### Regole per i lettori

1. Verificare magic, versione maggiore (rifiutare se maggiore di quella supportata), CRC della TOC e footer.
2. Verificare lo SHA-256 di ogni chunk letto.
3. Chunk con fourcc sconosciuto: **ignorarlo**, a meno che abbia il flag CRITICO (allora rifiutare l'archivio).
4. L'ordine dei chunk non è significativo; la TOC in coda consente scrittura in streaming e lettura casuale.

## 2. Tipi di chunk

| fourcc | Nome | Livello min. | Contenuto |
|---|---|---|---|
| `MANI` | `manifest.json` | 0 | Manifesto (CRITICO). |
| `SEMA` | `semantic.json` | 0 | Strato semantico. A L0 in forma ridotta. |
| `LOSS` | `loss.json` | 0 | Rapporto di perdita. |
| `INDX` | `index.json` | 0 | Indice BM25 precalcolato (facoltativo: se manca il lettore lo ricostruisce). |
| `META` | `metadata.json` | 1 | Metadati tecnici dell'originale (EXIF, flussi, autore, pagine…). |
| `TEXT` | `content.txt` | 1 | Testo integrale UTF-8: testo del documento, OCR, trascrizione. |
| `SEGM` | `segments.json` | 1 | Segmenti allineati a pagine/tempo. |
| `STRU` | `structure.json` | 2 | Struttura: blocchi del documento, scene, palette/griglia colori, inviluppo audio. |
| `PREV` | `thumb.webp`, `frames/NNNN.webp`, `pages/NNNN.webp`, `images/NNN.webp` | 2 | Anteprime. |
| `PRXY` | `proxy.webp`, `proxy.opus`, `proxy.mp4`, `pages/…`, `images/…` | 3 | Proxy percettivi. |
| `EXTN` | libero | — | Estensioni dei plugin. |

I chunk JSON sono UTF-8 senza BOM.

### 2.1 Riferimenti al testo (`$s`)

In `SEGM` e `STRU` una stringa può essere sostituita da `{"$s": [inizio, fine]}`: indica la sottostringa
`TEXT[inizio:fine]` (indici in caratteri Unicode). Serve a non duplicare il testo. Un lettore deve
risolverli prima dell'uso.

## 3. Schemi JSON

### MANI — manifesto

```json
{
  "format": "noema", "format_version": "1.0",
  "id": "uuid4", "created": "ISO-8601", "generator": "noema/1.0.0",
  "level": 2, "level_name": "L2 · Strutturale",
  "kind": "text | document | image | audio | video",
  "source": {"filename": "...", "mime": "...", "bytes": 123, "sha256": "...", "modified": "ISO-8601"},
  "analyzer": "pdf/1.0",
  "capabilities": ["ocr:tesseract", "scenes:ffmpeg", "transcript:sidecar(x.srt)"],
  "provenance": {"title": "extractor | heuristic | assistant", "summary": "...", "...": "..."},
  "enrichment": [{"by": {"agent": "...", "model": "...", "skill": "..."}, "at": "ISO-8601", "fields": ["..."]}],
  "warnings": ["..."],
  "stats": {"text_chars": 0, "segments": 0}
}
```

### SEMA — strato semantico

```json
{
  "title": "...", "language": "it | en | ... | und",
  "summary": {"short": "...", "long": "..."},
  "description": "...",
  "keywords": [{"term": "...", "score": 1.0}],
  "topics": ["..."],
  "entities": [{"text": "...", "type": "person|org|place|date|amount|percent|email|url|name|...", "count": 1}],
  "facts": [{"text": "...", "segment": "page:2"}],
  "visual": {"palette": [{"hex": "#aabbcc", "name": "blu", "share": 0.4}], "brightness": 0.5, "...": "..."},
  "audio": {"peak_dbfs": -1.0, "mean_dbfs": -20.0, "active_ratio": 0.8},
  "video": {"scenes": 3, "duration": 11.0, "has_audio": true},
  "notes": "...", "confidence": 0.8
}
```

A L0 sono presenti solo: `title`, `language`, `summary.short`, `keywords` (≤10), `topics`, `entities` (≤10),
`description` (≤400 caratteri), `visual` ridotto.

### SEGM — segmenti

Array di oggetti. Campi comuni: `kind` (`paragraph | heading | list | table | code | page | speech | scene |
activity | region`), `text`, `description`, `start`/`end` (secondi), `page`, `section`, `speaker`, `id`,
`frame` (nome di un chunk `PREV`), `screen_text` (OCR), `by` (`assistant` se descritto da un assistente).

### STRU — struttura

* documenti: `{"blocks": [{"type": "heading", "level": 1, "text": "..."}, {"type": "paragraph", "text": "...",
  "style": "bold"}, {"type": "list", "ordered": false, "items": ["..."]}, {"type": "table", "rows": [["..."]]},
  {"type": "code", "lang": "", "text": "..."}, {"type": "page", "number": 2}], "pages": 3, "page_previews": [...]}`
* immagini: `{"color_grid": ["#rrggbb", ...], "grid_cols": 8}`
* audio: `{"envelope": [0..1], "activity": [{"start", "end"}], "audio_stats": {...}}`
* video: `{"scenes": [{"start", "end", "frame"}], "envelope": [...]}`

### LOSS — rapporto di perdita

```json
{
  "level": 1, "level_name": "L1 · Semantico", "kind": "image",
  "kept": ["..."],
  "not_recoverable": ["perdite del livello + perdite dovute a strumenti mancanti"],
  "never_recoverable": ["Il file originale bit-per-bit ..."],
  "upgrade_possible": "Solo ripartendo dall'originale ..."
}
```

`not_recoverable` è vincolante: un lettore che ricostruisce o cita il contenuto deve poterlo mostrare.

## 4. Livelli

| Livello | Chunk presenti |
|---|---|
| L0 Impronta | MANI, SEMA (ridotto), LOSS, [INDX] |
| L1 Semantico | + META, TEXT, SEGM, SEMA completo |
| L2 Strutturale | + STRU, PREV |
| L3 Proxy percettivo | + PRXY (omesso, e dichiarato in LOSS, se supererebbe il 50% dell'originale) |

Un archivio non può essere promosso a un livello superiore senza l'originale. Può invece essere
**arricchito** (strato semantico) in qualunque momento.

## 5. Compatibilità

* Versione minore: aggiunte compatibili (nuovi chunk non critici, nuovi campi JSON). I lettori 1.x devono
  ignorare campi e chunk sconosciuti non critici.
* Versione maggiore: cambi incompatibili del contenitore.
