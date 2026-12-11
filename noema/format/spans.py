"""Deduplicazione del testo: i chunk SEGM/STRU fanno riferimento a intervalli del chunk TEXT.

Una stringa lunga presente anche in TEXT viene sostituita da {"$s": [inizio, fine]}.
Il lettore ricompone i valori in modo trasparente.
"""
from __future__ import annotations

MIN_LEN = 24


class _Packer:
    def __init__(self, text: str) -> None:
        self.text = text
        self.cursor = 0

    def find(self, s: str) -> int:
        i = self.text.find(s, self.cursor)
        if i < 0:
            i = self.text.find(s)
        if i >= 0:
            self.cursor = i + len(s)
        return i

    def pack(self, obj):
        if isinstance(obj, str):
            if len(obj) >= MIN_LEN:
                i = self.find(obj)
                if i >= 0:
                    return {"$s": [i, i + len(obj)]}
            return obj
        if isinstance(obj, list):
            return [self.pack(x) for x in obj]
        if isinstance(obj, dict):
            return {k: (self.pack(v) if k in ("text", "items", "rows", "blocks", "screen_text") or
                        isinstance(v, (list, dict)) else v) for k, v in obj.items()}
        return obj


def pack_spans(obj, text: str):
    if not text:
        return obj
    return _Packer(text).pack(obj)


def unpack_spans(obj, text: str):
    if isinstance(obj, dict):
        if len(obj) == 1 and "$s" in obj:
            a, b = obj["$s"]
            return text[a:b]
        return {k: unpack_spans(v, text) for k, v in obj.items()}
    if isinstance(obj, list):
        return [unpack_spans(x, text) for x in obj]
    return obj
