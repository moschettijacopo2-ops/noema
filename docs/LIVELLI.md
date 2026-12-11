# Livelli di conservazione e informazioni non recuperabili

Generato da `noema/levels.py`: è la stessa fonte usata per il rapporto di perdita di ogni archivio.

## L0 · Impronta (`index`)

Catalogare e ritrovare: sapere cosa era il contenuto.

Conserva:
- metadati essenziali e impronta SHA-256 dell'originale
- titolo, sintesi breve
- parole chiave, argomenti, entità principali
- indice di ricerca sui campi semantici

## L1 · Semantico (`semantic`)

Conservare il significato: leggere, citare, cercare dentro il contenuto.

Conserva:
- tutto L0
- testo integrale / trascrizione / testo OCR
- sintesi estesa e descrizione dettagliata
- segmenti allineati a pagine o al tempo
- metadati tecnici completi (EXIF, codec, autore...)
- fatti ed entità con riferimento al segmento

## L2 · Strutturale (`structural`)

Ricostruire in modo approssimato: forma e organizzazione del contenuto.

Conserva:
- tutto L1
- struttura del documento (titoli, elenchi, tabelle, stili di base)
- miniature e fotogrammi chiave a bassa risoluzione
- palette colori, scene video, inviluppo audio

## L3 · Proxy percettivo (`proxy`)

Rivedere/riascoltare il contenuto in qualità ridotta.

Conserva:
- tutto L2
- immagine proxy (max 768 px, WebP)
- audio proxy (mono, Opus 24 kbit/s)
- video proxy (max 360p, H.264/AV1 a bassa velocità)

## Mai recuperabile, a qualunque livello

- Il file originale bit-per-bit (è conservata solo la sua impronta SHA-256 per verifica).
- Firme digitali, DRM, metadati proprietari non riconosciuti dagli analizzatori.

## Matrice: cosa NON è recuperabile

### Testo

**L0 · Impronta**

- Il testo integrale: restano solo sintesi, parole chiave ed entità.

**L1 · Semantico**

- Codifica, fine riga e spaziature esatte possono essere normalizzate.

**L2 · Strutturale**

- Codifica e spaziature esatte possono essere normalizzate.

**L3 · Proxy percettivo**

- Codifica e spaziature esatte possono essere normalizzate.

### Documenti

**L0 · Impronta**

- Il testo integrale e la sua formulazione esatta.
- Impaginazione, caratteri, immagini incorporate.
- Tabelle e valori numerici non citati nella sintesi.

**L1 · Semantico**

- Impaginazione, font, colori, interlinea, intestazioni/piè di pagina grafici.
- Immagini, grafici e disegni incorporati (solo eventuale testo/descrizione).
- Struttura delle tabelle (il contenuto testuale resta).
- Formule, campi calcolati, macro, revisioni, commenti nascosti.

**L2 · Strutturale**

- Impaginazione esatta, font, colori, posizionamento assoluto degli elementi.
- Immagini incorporate oltre la miniatura a bassa risoluzione.
- Formule, macro, cronologia revisioni, oggetti incorporati (OLE).

**L3 · Proxy percettivo**

- Impaginazione esatta e font originali (ricostruzione con stile generico).
- Formule, macro, cronologia revisioni, oggetti incorporati (OLE).

### Immagini

**L0 · Impronta**

- Tutti i pixel: l'immagine non è visualizzabile, solo descritta in breve.
- Composizione, colori, dettagli non citati.

**L1 · Semantico**

- Tutti i pixel: resta descrizione testuale, testo OCR, metadati EXIF e palette dei colori.
- Composizione esatta, proporzioni degli oggetti, sfumature, texture.

**L2 · Strutturale**

- Dettaglio oltre la miniatura (max 160 px): volti, testo minuto, texture non riconoscibili.
- Fedeltà cromatica (compressione con perdita).

**L3 · Proxy percettivo**

- Dettaglio oltre 768 px di lato; fedeltà cromatica e gamma dinamica originali.
- Profondità colore >8 bit, canale alfa di precisione, livelli (PSD/RAW).

### Audio

**L0 · Impronta**

- Tutto il suono: resta solo la descrizione sintetica.

**L1 · Semantico**

- Il suono: timbro delle voci, intonazione, musica, rumori ed effetti.
- Parole non riconosciute dal trascrittore (se assente: tutto il parlato).
- Sovrapposizioni tra parlanti e attribuzione certa dei parlanti.

**L2 · Strutturale**

- Il suono: resta l'inviluppo di volume (forma d'onda grossolana) e i segmenti di attività.
- Timbro, intonazione, musica.

**L3 · Proxy percettivo**

- Qualità audio: mono, banda ridotta (~8-12 kHz), artefatti di compressione.
- Stereo/spazializzazione, dinamica originale, frequenze alte.

### Video

**L0 · Impronta**

- Immagini e suono: resta solo la descrizione sintetica.

**L1 · Semantico**

- Tutte le immagini e il suono: restano trascrizione, sottotitoli, elenco scene e descrizioni.
- Movimento, gesti, espressioni, testo a schermo non OCR-izzato.

**L2 · Strutturale**

- Movimento: restano solo fotogrammi chiave a bassa risoluzione per scena.
- Il suono (resta l'inviluppo di volume e la trascrizione).

**L3 · Proxy percettivo**

- Risoluzione (max 360p), fluidità (fps ridotti), qualità audio (mono a bassa velocità).
- Dettagli fini, testo piccolo a schermo, tracce audio/sottotitoli secondarie.

## Perdite aggiuntive dipendenti dall'ambiente

Ogni archivio aggiunge al proprio rapporto le perdite dovute a strumenti mancanti al momento della creazione:

- parlato non trascritto (nessun trascrittore, nessun sottotitolo, nessuna trascrizione fornita);
- testo in immagini/scansioni non estratto (tesseract assente);
- contenuto visivo non descritto (nessun arricchimento da parte di un assistente);
- proxy omesso perché più pesante della metà dell'originale.

Si evitano solo ricreando l'archivio dall'originale con gli strumenti giusti, tranne quelle semantiche, sanabili con `noema enrich`.
