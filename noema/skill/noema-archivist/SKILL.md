---
name: noema-archivist
description: Archive videos, audio, images and documents into NOEMA semantic archives (.nma), much lighter than the originals, and read, search, describe, transcribe or reconstruct existing .nma archives. Use when the user asks to archive, compress semantically, catalogue or "save the meaning of" files or folders, or when they hand you a .nma file or a NOEMA library and ask what it contains, to search it, to quote it, or to rebuild the content.
---

# NOEMA Archivist

NOEMA stores the *meaning* of a file (description, text/transcript, structure, entities, keyframes) in a
`.nma` container, at one of four preservation levels. You are the semantic engine: the local analyzers extract
what software can (text, OCR, metadata, scenes, keyframes, subtitles), and you add what needs understanding
(what an image or scene shows, an accurate summary, entities, facts). Then the archive is readable by any
compatible assistant through the same CLI, the Python API or the MCP server.

## 0. Make sure the engine is available

```bash
python3 -m noema doctor        # or: noema doctor
```

If the module is missing, install it from the project folder (`pip install -e <noema-folder>`) or with
`pip install noema-archive` if the user has it published. `doctor` lists which optional tools are present
(ffmpeg, tesseract, local transcription). Missing tools are not fatal: they become declared losses.

## 1. Choose the level

| Level | Use when | Keeps |
|---|---|---|
| `0` Impronta | cataloguing only | title, short summary, keywords, entities |
| `1` Semantico | keep the meaning, smallest useful | + full text/transcript, detailed description, segments, metadata |
| `2` Strutturale (default) | approximate reconstruction | + structure, thumbnails, keyframes, palette, audio envelope |
| `3` Proxy | re-watch/re-listen at low quality | + low-quality image/audio/video proxy |

Default to **2** unless the user states a size or quality preference. Never claim a level preserves the
original: no level does.

## 2. Archive a file (assisted flow — preferred)

1. **Prepare** (local analysis, nothing is written to the archive yet):
   ```bash
   python3 -m noema prepare "<file>" -w "<workdir>" -l 2
   ```
   The JSON output lists `inspect_files` (page renders, keyframes, the image itself), `text_excerpt`,
   `enrichment_template` and `needs_enrichment` (what will be declared lost if you do not provide it).

2. **Inspect**: open every file in `inspect_files` with your image-viewing tool and read `text_excerpt`.
   For long documents, read more text with `python3 -m noema` only if needed; the excerpt plus pages is
   usually enough for a summary.

3. **Fill `<workdir>/enrichment.json`** following `references/enrichment-schema.md`. Rules:
   - Describe only what you actually see/read. Never invent names, numbers, dates or speakers.
   - Write in the content's language (or the user's language if the content has no language).
   - `summary_short`: 1–2 sentences. `summary_long`: a dense paragraph with the key facts and figures.
   - `description`: for images/videos, what is visible (subjects, setting, actions, text, style); for
     documents, what kind of document it is and how it is organised.
   - `segments`: for video scenes and PDF pages listed in the template, add a one-sentence `description`
     per entry (keep `match` as given).
   - `facts`: atomic, verifiable statements with a `segment` reference when possible
     (`"page:2"`, `"t:12.5"`, `"scene3"`).
   - Put doubts in `notes` and lower `confidence`. Set `by.agent`/`by.model` to who you are.
   - Only provide `transcript` if you actually have the words (e.g. from a document or the user). You
     usually cannot hear audio: leave it out and the loss stays declared.
   - Delete template fields you leave empty rather than leaving placeholder text.

4. **Pack**:
   ```bash
   python3 -m noema pack "<file>" -w "<workdir>" -e "<workdir>/enrichment.json" -l 2 -o "<out>.nma"
   ```

5. **Report** to the user: output path, size before → after (ratio), level, and the **"Non recuperabile"**
   list printed by `pack`. Always state the losses; never hide them.

Quick flow without your enrichment (folders, bulk jobs, or when the user wants speed):
`python3 -m noema pack <file-or-folder> -o <dest>/ -l 2` — the semantics will be heuristic (extractive).
You can enrich later: `python3 -m noema enrich <archive.nma> enrichment.json`.

Useful options: `--lang it` (OCR/transcription hint), `--transcript file.srt` (use an existing transcript),
`--no-ocr`, `--no-transcribe`.

## 3. Read and use an existing archive

| Need | Command |
|---|---|
| What is it? | `python3 -m noema describe a.nma` |
| Everything you need in one go (for answering questions) | `python3 -m noema context a.nma --max-chars 20000` |
| Full text / transcript | `python3 -m noema text a.nma -f txt\|md\|srt\|vtt` |
| Find information | `python3 -m noema search a.nma "query"` or `search <folder> "query"` |
| What cannot be recovered | `python3 -m noema loss a.nma` |
| Rebuild content | `python3 -m noema reconstruct a.nma` (lists targets) then `reconstruct a.nma html -o out/` |
| Integrity / is this the original? | `python3 -m noema verify a.nma [original-file]` |

When answering from an archive: cite page or timestamp from search results, distinguish heuristic fields
from assistant-provided ones (`describe` says which), and if the user asks for something the level does not
keep (e.g. exact layout from L1, pixels from L1, audio from L2), say plainly it is not recoverable and why.

## 4. Reconstruction targets

`md`, `html`, `json` (all kinds) · `txt`, `docx` (documents/text, ≥L1) · `image` (≥L2), `svg` (any) for
images · `srt`, `vtt`, `txt` (timed transcripts) · `audio` (≥L3) · `video` (L3) · `slideshow`,
`contactsheet` (video/documents, ≥L2). Reconstructions are approximations; say so.

## 5. Other assistants

The same capabilities are exposed through MCP: `noema mcp <library-folder>` (tools `noema_list`,
`noema_describe`, `noema_read`, `noema_search`, `noema_segments`, `noema_reconstruct`, `noema_create`,
`noema_prepare`, `noema_enrich`, `noema_levels`). The file format is documented in `references/format.md`.
