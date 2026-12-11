"""Indice di ricerca BM25 memorizzato nel chunk INDX."""
from __future__ import annotations

import math
from collections import Counter

from ..nlp import tokens

K1, B = 1.4, 0.75
FIELD_BOOST = {"title": 3.0, "keywords": 2.5, "topics": 2.5, "entities": 2.0, "summary": 1.8,
               "description": 1.5, "facts": 1.6, "segment": 1.0}


def build_index(docs: list[dict]) -> dict:
    """docs: [{"ref": str, "field": str, "text": str}] -> struttura serializzabile."""
    meta, postings = [], {}
    total = 0
    for i, d in enumerate(docs):
        toks = tokens(d["text"])
        tf = Counter(toks)
        meta.append({"ref": d["ref"], "field": d["field"], "len": len(toks)})
        total += len(toks)
        for t, c in tf.items():
            postings.setdefault(t, []).append([i, c])
    return {"version": 1, "tokenizer": "noema-multilang-1", "docs": meta, "postings": postings,
            "avgdl": total / len(docs) if docs else 0}


def query_index(index: dict, query: str, limit: int = 20) -> list[dict]:
    q = tokens(query)
    if not q or not index or not index.get("docs"):
        return []
    N = len(index["docs"])
    avgdl = index["avgdl"] or 1
    scores: dict[int, float] = {}
    matched: dict[int, set] = {}
    post = index["postings"]
    for term in set(q):
        plist = post.get(term)
        if not plist:
            # prefisso: aiuta con parole parziali
            cands = [t for t in post if t.startswith(term) and len(term) >= 4][:5]
            plist = [p for t in cands for p in post[t]]
            if not plist:
                continue
        df = len({p[0] for p in plist})
        idf = math.log(1 + (N - df + 0.5) / (df + 0.5))
        for doc, tf in plist:
            d = index["docs"][doc]
            norm = tf * (K1 + 1) / (tf + K1 * (1 - B + B * d["len"] / avgdl))
            scores[doc] = scores.get(doc, 0) + idf * norm * FIELD_BOOST.get(d["field"], 1.0)
            matched.setdefault(doc, set()).add(term)
    nq = len(set(q))
    res = []
    for doc, s in scores.items():
        cover = len(matched[doc]) / nq
        res.append({"ref": index["docs"][doc]["ref"], "field": index["docs"][doc]["field"],
                    "score": round(s * (0.5 + cover), 4), "matched": sorted(matched[doc])})
    res.sort(key=lambda r: -r["score"])
    return res[:limit]


def index_docs(sem: dict, segments: list[dict], with_segments: bool) -> list[dict]:
    docs = [{"ref": "title", "field": "title", "text": sem.get("title", "")},
            {"ref": "summary", "field": "summary", "text": " ".join(sem.get("summary", {}).values())},
            {"ref": "keywords", "field": "keywords", "text": " ".join(k["term"] for k in sem.get("keywords", []))},
            {"ref": "topics", "field": "topics", "text": " ".join(sem.get("topics", []))},
            {"ref": "entities", "field": "entities", "text": " ".join(e["text"] for e in sem.get("entities", []))}]
    if sem.get("description"):
        docs.append({"ref": "description", "field": "description", "text": sem["description"]})
    for i, f in enumerate(sem.get("facts", [])):
        docs.append({"ref": f"fact:{i}", "field": "facts", "text": f.get("text", "")})
    v = sem.get("visual", {})
    vis = " ".join(str(x) for k, x in v.items() if k in ("objects", "people", "setting", "style", "scene", "text")
                   for x in (x if isinstance(x, list) else [x]))
    vis += " " + " ".join(p.get("name", "") for p in v.get("palette", []))
    if vis.strip():
        docs.append({"ref": "visual", "field": "description", "text": vis})
    if with_segments:
        for i, s in enumerate(segments):
            t = " ".join(x for x in (s.get("text"), s.get("description"), s.get("screen_text"), s.get("section"))
                         if x)
            if t.strip():
                docs.append({"ref": f"seg:{i}", "field": "segment", "text": t})
    return [d for d in docs if d["text"].strip()]


