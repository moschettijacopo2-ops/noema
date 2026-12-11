# NOEMA enrichment schema (v1.0)

The enrichment is a JSON object written by an assistant and merged into the archive's semantic layer.
Every field is optional. Unknown fields are rejected (so typos are caught).

```json
{
  "noema_enrichment": "1.0",
  "by": {"agent": "Claude", "model": "<model id>", "skill": "noema-archivist/1.0"},
  "title": "Human title of the content",
  "language": "it",
  "summary_short": "One or two sentences.",
  "summary_long": "A dense paragraph with the key facts, figures, names and conclusions.",
  "description": "What the content is and, for visual media, what is visible.",
  "keywords": ["term", "term"],
  "topics": ["broad topic", "broad topic"],
  "entities": [{"text": "Marta Bellandi", "type": "person"}],
  "facts": [{"text": "Losses must fall from 38% to 18% by 2031.", "segment": "page:1"}],
  "visual": {"setting": "...", "people": "...", "objects": ["..."], "style": "...", "text": "visible text"},
  "segments": [{"match": {"index": 0}, "description": "One sentence about this scene/page."}],
  "transcript": [{"start": 0.0, "end": 3.2, "text": "...", "speaker": "A"}],
  "notes": "Uncertainties, unreadable parts, assumptions.",
  "confidence": 0.85
}
```

## Field rules

| Field | Rule |
|---|---|
| `entities[].type` | `person`, `org`, `place`, `date`, `amount`, `product`, `work`, `event`, `other` |
| `segments[].match` | Copy exactly from the template: `{"index": n}` refers to the n-th segment. You may also match by `{"id": "scene3"}` or `{"page": 2}`. |
| `transcript` | Replaces the archive transcript. Only if you truly have the words. Ignored at level 0. |
| `facts[].segment` | `page:N`, `t:SECONDS`, or a scene id. |
| `confidence` | 0–1, your overall confidence in the enrichment. |
| `visual` | Merged with the measured visual data (palette, brightness) — do not repeat those. |

## Provenance

The archive records, per field, whether it came from an `extractor` (exact, e.g. PDF text), a `heuristic`
(local NLP), or the `assistant`. Readers show this, so be accurate rather than exhaustive.
