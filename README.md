# NOEMA — archiviazione semantica universale

NOEMA converte **video, audio, immagini e documenti** in archivi `.nma` che conservano il *significato*
del contenuto (descrizione, testo o trascrizione, struttura, entità, scene) invece dei suoi byte.
Gli archivi sono molto più leggeri degli originali, leggibili da qualunque assistente compatibile,
interrogabili e, entro i limiti del livello scelto, ricostruibili.

Ogni archivio dichiara **esplicitamente cosa non si può più recuperare**.

| Componente | Dove | Cosa fa |
|---|---|---|
| Formato `.nma` | `noema/format/`, [docs/SPEC.md](docs/SPEC.md) | Contenitore binario a chunk, versionato, con SHA-256 per ogni chunk |
| Skill per assistenti | `noema/skill/noema-archivist/` | Insegna a un assistente ad analizzare, arricchire, creare e leggere archivi |
| Motore | `noema/engine/` | Legge, descrive, cerca (BM25 multilingua), trascrive e ricostruisce |
| Programma desktop | `noema desktop` | Gestione della libreria: creare, sfogliare, cercare, ricostruire, arricchire |
| Server MCP | `noema mcp` | Espone gli stessi strumenti a qualsiasi assistente compatibile MCP |
| CLI e API Python | `noema …`, `import noema` | Tutto quanto sopra da terminale o da codice |

## Installazione

Da GitHub, in qualunque macchina o sessione cloud (sostituire `UTENTE/REPO`):

```bash
pip install "noema-archive[full] @ git+https://github.com/UTENTE/REPO"
noema doctor                      # verifica gli strumenti opzionali
noema install-skill               # installa la skill per l'assistente
```

Da una copia locale del repository:

```bash
pip install -e ".[full]"          # Python ≥ 3.10; Pillow, pypdf, pypdfium2, python-docx
```

### Usare gli archivi in un'altra sessione dell'assistente

1. Installa NOEMA come sopra (la skill da sola non basta: usa il programma `noema`).
2. Rendi disponibile il file `.nma` (caricalo nella sessione o tienilo nel repository).
3. Chiedi all'assistente, ad esempio: *«cosa c'è in archivi/foto.jpg.nma?»*.

Strumenti opzionali (la loro assenza diventa una **perdita dichiarata**, non un errore):

| Strumento | Serve per |
|---|---|
| `ffmpeg` / `ffprobe` | audio e video: metadati, scene, fotogrammi, inviluppo, proxy |
| `tesseract` (+ lingue, es. `tesseract-ocr-ita`) | testo in immagini, PDF scansionati, testo a schermo |
| `faster-whisper` o `openai-whisper` (`pip install -e ".[transcription]"`) | trascrizione locale del parlato |
| `pywebview` (`pip install -e ".[window]"`) | finestra nativa per il programma desktop (altrimenti si apre il browser) |

## Livelli di conservazione

| Livello | Conserva | Tipicamente |
|---|---|---|
| **L0 · Impronta** | titolo, sintesi breve, parole chiave, entità, impronta SHA-256 | 1–2 KB per file |
| **L1 · Semantico** | + testo integrale/trascrizione/OCR, descrizione completa, segmenti con pagina o tempo, metadati | pochi KB |
| **L2 · Strutturale** *(predefinito)* | + struttura (titoli, tabelle, stili), miniature, fotogrammi chiave, palette, inviluppo audio | 3–20 KB |
| **L3 · Proxy percettivo** | + immagine ≤768 px, audio Opus 24 kbit/s mono, video ≤360p | decine–centinaia di KB |

**Nessun livello conserva l'originale bit-per-bit.** Un archivio non può essere promosso a un livello
superiore senza l'originale. La matrice completa di ciò che si perde è in [docs/LIVELLI.md](docs/LIVELLI.md)
oppure con `noema loss`.

Risultati reali sui file d'esempio (`examples/originali`, generati con `examples/make_samples.py`):

| File | Originale | L0 | L1 | L2 | L3 |
|---|---|---|---|---|---|
| Foto PNG 512×512 | 773 KB | 1.5 KB | 1.7 KB | 6.1 KB | 23 KB |
| Audio FLAC 11 s | 1.1 MB | 1.3 KB | 2.0 KB | 2.4 KB | 35 KB |
| Video MP4 11 s, 720p | 842 KB | 1.4 KB | 2.2 KB | 16 KB | 117 KB |
| DOCX con tabella e immagine | 42 KB | 1.7 KB | 3.4 KB | 4.4 KB | 7.1 KB |
| PDF scansionato (OCR) | 85 KB | 1.5 KB | 2.2 KB | 3.2 KB | 14 KB |
| Markdown 2.4 KB | 2.4 KB | 1.6 KB | 3.9 KB | 4.4 KB | 4.4 KB |

Nota onesta: per **file di testo molto piccoli** l'archivio può superare l'originale, perché aggiunge
sintesi, entità, segmenti e rapporto di perdita. Il guadagno cresce con la dimensione e la "ricchezza"
binaria dell'originale (media, PDF, Office).

## Uso rapido

```bash
noema pack video.mp4 -l 2                    # crea video.mp4.nma
noema pack cartella/ -o archivi/ -l 1        # intera cartella
noema describe video.mp4.nma                 # cosa contiene + cosa NON è recuperabile
noema text intervista.m4a.nma -f srt         # trascrizione in sottotitoli
noema search archivi/ "chi ha firmato il contratto"
noema reconstruct report.pdf.nma             # elenca le ricostruzioni possibili
noema reconstruct report.pdf.nma docx -o out/
noema verify report.pdf.nma report.pdf       # integrità + è davvero l'originale?
noema desktop archivi/                       # programma desktop
```

### Con un assistente (la modalità migliore)

L'analisi locale estrae ciò che il software sa estrarre; l'**assistente** aggiunge ciò che richiede
comprensione (cosa mostra un'immagine o una scena, una sintesi fedele, fatti, entità).

```bash
noema install-skill                          # copia la skill in ~/.claude/skills/noema-archivist
# oppure: noema install-skill --target project   (./.claude/skills)
```

Poi basta chiedere all'assistente, ad esempio: *«archivia questo video a livello 2»*. Il flusso che la
skill segue:

1. `noema prepare file -w lavoro/` → fotogrammi/pagine da osservare + modello `enrichment.json`
2. l'assistente osserva, legge e compila l'arricchimento (schema in
   `noema/skill/noema-archivist/references/enrichment-schema.md`)
3. `noema pack file -w lavoro/ -e lavoro/enrichment.json` → archivio con provenienza `assistant`

Esempi di arricchimenti reali prodotti così: `examples/arricchimenti/`. Si può arricchire anche dopo:
`noema enrich archivio.nma arricchimento.json` (anche dal programma desktop, scheda *Arricchisci*).

### Server MCP (altri assistenti)

```json
{"mcpServers": {"noema": {"command": "noema", "args": ["mcp", "/percorso/archivi"]}}}
```

Strumenti: `noema_list`, `noema_describe`, `noema_read`, `noema_search`, `noema_segments`,
`noema_reconstruct`, `noema_create`, `noema_prepare`, `noema_enrich`, `noema_levels`; gli archivi sono
esposti anche come risorse `noema://…`.

### API Python

```python
import noema
r = noema.pack("riunione.mp4", level=2, enrichment="arricchimento.json")
ar = noema.open(r["path"])
print(ar.describe())
for hit in ar.search("budget 2027"):
    print(hit.get("time"), hit["snippet"])
ar.reconstruct("srt", "riunione.srt")
noema.Library("archivi/").search("Marta Bellandi")
```

## Tipi supportati

| Tipo | Formati | Estrazione locale |
|---|---|---|
| Testo | txt, md, csv, tsv, json, html, xml, srt, vtt, codice sorgente | testo, struttura Markdown/HTML, tabelle |
| Documenti | pdf, docx, pptx, odt, odp | testo per pagina, titoli, elenchi, tabelle, metadati, immagini incorporate, OCR delle pagine scansionate |
| Immagini | jpg, png, webp, gif, tiff, bmp… | EXIF (anche GPS), palette, luce/contrasto, OCR, griglia colori |
| Audio | mp3, wav, flac, m4a, ogg, opus… | metadati/tag, inviluppo, segmenti di attività, trascrizione (locale, file affiancato `.srt/.vtt/.txt`, o assistente) |
| Video | mp4, mkv, mov, webm, avi… | scene, fotogrammi chiave, sottotitoli incorporati, testo a schermo (OCR), audio come sopra |

Nuovi tipi si aggiungono con plugin: vedi [docs/ARCHITETTURA.md](docs/ARCHITETTURA.md) e l'esempio
`plugins/esempio_eml.py` (email `.eml`).

## Limiti noti (da leggere)

- **Senza assistente** la semantica è euristica ed estrattiva: buona per testi, povera per immagini e
  video (colori, luce, testo OCR, scene; non *cosa* si vede). Il rapporto di perdita lo dichiara.
- **Senza trascrittore** il parlato di audio/video è perso, salvo sottotitoli incorporati o file
  affiancati. Gli assistenti di solito non "ascoltano" l'audio: la skill vieta di inventare trascrizioni.
- L'OCR dipende da tesseract e dalla qualità della scansione.
- Le ricostruzioni sono approssimazioni (struttura sì, impaginazione/font no; pixel solo da L2).
- Il programma desktop è un'interfaccia web locale (127.0.0.1, protetta da token) aperta in una finestra
  nativa se c'è `pywebview`, altrimenti nel browser.

## Test

```bash
pip install -e ".[full,dev]"
python examples/make_samples.py   # rigenera i file d'esempio (servono anche le 4 immagini/audio scaricati)
python -m pytest tests -q
```

File d'esempio di terzi: `astronaut.png`, `coffee.png`, `chelsea.png` dal progetto scikit-image (pubblico
dominio / CC0), `jfk.flac` dai test di openai/whisper (discorso pubblico, 1961).
