# Architettura

```
                ┌──────────── interfacce ────────────┐
   assistente ──┤ skill (SKILL.md)   server MCP      │
   utente ──────┤ CLI `noema`        desktop (web UI)│
                └──────────────┬─────────────────────┘
                               │ API Python (noema.pack / noema.open / Library)
          ┌────────────────────┴───────────────────────┐
          │ builder.py   analisi → semantica → arricchimento → codifica per livello
          │ enrich.py    arricchimento di archivi esistenti
          │ engine/      reader (describe, search, transcript, context), index (BM25),
          │              library (catalogo + ricerca globale), reconstruct (registro ricostruttori)
          ├─────────────────────────────────────────────┤
          │ analyzers/   registro + plugin: text, pdf, docx, office, image, audio, video
          │ nlp/         lingua, sintesi estrattiva, parole chiave, entità, stemming
          │ tools.py     ffmpeg, tesseract, whisper (facoltativi, degradazione dichiarata)
          ├─────────────────────────────────────────────┤
          │ format/      container (.nma binario), schema chunk, riferimenti $s
          │ levels.py    livelli + matrice delle perdite
          └─────────────────────────────────────────────┘
```

## Flusso di creazione

1. **Analisi** (`analyzers/`): l'analizzatore con priorità più alta che accetta il file produce un
   oggetto `Analysis`: testo, segmenti, struttura, metadati, suggerimenti semantici, risorse binarie
   (anteprime/proxy, ciascuna con livello minimo), `missing` (perdite per strumenti assenti) e
   `needs_enrichment` (perdite che un assistente può sanare).
2. **Semantica euristica** (`nlp/`): lingua, titolo, sintesi, parole chiave, entità. Provenienza
   `heuristic`, oppure `extractor` per dati esatti (es. titolo dai metadati PDF).
3. **Arricchimento** (facoltativo): JSON dell'assistente; sovrascrive i campi forniti (provenienza
   `assistant`), aggiunge descrizioni ai segmenti, può sostituire la trascrizione. Le perdite in
   `needs_enrichment` coperte vengono rimosse dal rapporto.
4. **Codifica**: si scrivono solo i chunk consentiti dal livello; i testi in `SEGM`/`STRU` diventano
   riferimenti a `TEXT`; il proxy viene omesso (e dichiarato) se supera il 50% dell'originale; ogni chunk
   è compresso col codec più efficace (xz, zlib, bzip2) o lasciato grezzo se già compresso (WebP, Opus, MP4).

`prepare` esegue 1–2 e salva l'analisi in una cartella di lavoro, così che l'assistente possa osservare i
file e `pack -w` riusi l'analisi senza rifarla.

## Estendere NOEMA

Un plugin è un modulo Python con `register(registry)`, caricato da:

- entry point `noema.plugins` (pacchetti installati),
- `~/.noema/plugins/*.py`,
- cartelle in `NOEMA_PLUGIN_PATH`.

```python
from noema.analyzers.base import Analysis, Asset, Context

class MioAnalizzatore:
    name, version, priority = "mio", "1.0", 60
    def accepts(self, path, mime): return path.suffix == ".xyz"
    def analyze(self, path, mime, ctx: Context) -> Analysis:
        a = Analysis(kind="document", mime=mime, analyzer="mio/1.0")
        a.text = ...                 # testo integrale
        a.segments = [...]           # {"kind", "text", "page"/"start"/"end", ...}
        a.structure = {"blocks": [...]}
        a.assets.append(Asset("PREV", "thumb.webp", dati, "image/webp", 2))
        a.missing.append("Cosa non sono riuscito a estrarre")
        return a

def ricostruisci_xyz(archivio, out_path): ...

def register(registry):
    registry.register(MioAnalizzatore())
    registry.register_reconstructor("document", "xyz", "Descrizione", ricostruisci_xyz)
```

Regole: dichiarare sempre in `missing` ciò che non si estrae; mettere dati di plugin non standard in
chunk `EXTN` (i lettori che non li conoscono li ignorano); non usare il flag CRITICO salvo necessità.

Esempio completo: `plugins/esempio_eml.py`.

## Sicurezza

- Il lettore verifica magic, CRC della TOC, footer e SHA-256 di ogni chunk; rifiuta versioni maggiori
  sconosciute e chunk critici sconosciuti.
- Il programma desktop ascolta solo su 127.0.0.1, richiede un token casuale per ogni API, impedisce
  percorsi fuori dalla libreria ed elimina solo file `.nma`.
- I file analizzati non vengono mai eseguiti; i processi esterni (ffmpeg, tesseract) ricevono argomenti
  come lista, senza shell.
