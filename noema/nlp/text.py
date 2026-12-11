"""Elaborazione del linguaggio senza dipendenze esterne.

Fornisce un livello semantico *euristico* (estrattivo), usato quando non è
disponibile un assistente compatibile per l'arricchimento. Ogni campo
prodotto qui è marcato come provenienza "heuristic" nel manifesto.
"""
from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter

STOPWORDS: dict[str, set[str]] = {
    "it": set("""a ad al alla alle allo agli ai anche avere aveva c che chi ci con come cosa così da dal dalla dalle
        dai degli dei del della delle dello di dove e è ed era erano essere fa fra gli ha hanno ho i il in io la le
        lei lo loro lui ma me mi mia mio ne nei nel nella nelle nello noi non nostro o per perché più poi può quale
        quando quello questa questi questo qui se sei si sia siamo sono su sua sue sui sul sulla suo tra tu tutti
        tutto un una uno vi voi già molto ogni stato stata essere fatto anche ancora solo sempre dopo prima tutta
        delle quella quelli quelle cui ciò senza mentre stesso però oppure""".split()),
    "en": set("""a about above after again all also am an and any are as at be because been before being below
        between both but by can could did do does doing down during each few for from further had has have having
        he her here hers him his how i if in into is it its itself just me more most my no nor not now of off on
        once only or other our out over own same she should so some such than that the their them then there these
        they this those through to too under until up very was we were what when where which while who whom why
        will with would you your yours one also may might must shall upon""".split()),
    "fr": set("""au aux avec ce ces dans de des du elle en et eux il je la le les leur lui ma mais me même mes moi
        mon ne nos notre nous on ou par pas pour qu que qui sa se ses son sur ta te tes toi ton tu un une vos votre
        vous est sont été être avoir fait plus comme aussi cette tout""".split()),
    "de": set("""aber als am an auch auf aus bei bin bis bist da dann der den des dem die das dass du er es ein eine
        einem einen einer eines für hat hatte ich ihr im in ist ja kein mit nach nicht noch nur oder sein sich sie
        sind so über um und uns von vor war was wie wir zu zum zur werden wird""".split()),
    "es": set("""a al algo como con de del el ella ellos en entre era es esta este esto fue ha hay la las le les lo
        los mas me mi muy no nos o para pero por que se sin sobre su sus también te tu un una uno y ya está son""".split()),
}
ALL_STOP = set().union(*STOPWORDS.values())

_WORD = re.compile(r"[^\W\d_][\w'’\-]*[^\W_]|[^\W\d_]", re.UNICODE)
_SENT = re.compile(r"(?<=[\.\!\?…])\s+(?=[\"'«“(\[]?[A-ZÀ-ÖØ-Þ0-9])")


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    return "".join(c for c in s if not unicodedata.combining(c))


def words(text: str) -> list[str]:
    return [w.strip("'’-") for w in _WORD.findall(text)]


def stem(w: str) -> str:
    """Stemmer leggero multi-lingua (rimozione suffissi comuni). Serve solo alla ricerca."""
    w = normalize(w)
    if len(w) <= 4:
        return w
    for suf in ("azioni", "azione", "amento", "amenti", "mente", "ations", "ation", "ments", "ment", "ness",
                "ing", "ies", "ied", "ers", "ed", "es", "s", "i", "e", "a", "o"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def tokens(text: str) -> list[str]:
    """Token per l'indicizzazione: minuscoli, senza accenti, senza stopword, con stemming."""
    out = []
    for w in words(text):
        n = normalize(w)
        if len(n) < 2 or n in ALL_STOP:
            continue
        out.append(stem(n))
    return out


def detect_language(text: str) -> str:
    sample = [normalize(w) for w in words(text[:20000])]
    if len(sample) < 3:
        return "und"
    scores = {lang: sum(1 for w in sample if w in sw) for lang, sw in STOPWORDS.items()}
    lang, best = max(scores.items(), key=lambda kv: kv[1])
    return lang if best >= max(2, len(sample) * 0.03) else "und"


_NOISE_LINE = re.compile(r"^\s*(#|\||```|\[pagina \d+\]|---)")


def prose(text: str) -> str:
    """Testo senza titoli Markdown, tabelle, blocchi di codice, URL ed email (per sintesi e parole chiave)."""
    lines = [l for l in text.splitlines() if not _NOISE_LINE.match(l)]
    return _URL.sub(" ", _EMAIL.sub(" ", "\n".join(lines)))


def sentences(text: str) -> list[str]:
    out = []
    for para in re.split(r"\n\s*\n|\n(?=[-•*#\d])", text):
        para = " ".join(para.split())
        if not para:
            continue
        out.extend(s.strip() for s in _SENT.split(para) if s.strip())
    return out


def keywords(text: str, lang: str = "und", k: int = 15) -> list[dict]:
    """Parole chiave e frasi chiave (n-grammi di parole non-stopword) con punteggio normalizzato."""
    stop = STOPWORDS.get(lang, ALL_STOP) | ALL_STOP
    text = prose(text)
    toks = [normalize(w) for w in words(text)]
    orig = words(text)
    counts: Counter[str] = Counter()
    display: dict[str, Counter] = {}
    phrase: list[int] = []

    def flush():
        if not phrase:
            return
        for n in (1, 2, 3):
            for i in range(len(phrase) - n + 1):
                idx = phrase[i:i + n]
                key = " ".join(toks[j] for j in idx)
                if n == 1 and len(key) < 4:
                    continue
                counts[key] += 1.0 * (1.6 if n > 1 else 1.0)
                display.setdefault(key, Counter())[" ".join(orig[j] for j in idx)] += 1

    for i, t in enumerate(toks):
        if t in stop or len(t) < 2 or t.isdigit():
            flush()
            phrase = []
        else:
            phrase.append(i)
    flush()
    # le frasi chiave (n>1) devono ripetersi; le singole parole solo nei testi lunghi
    min_c = 2 if len(toks) > 400 else 1
    items = [(key, c) for key, c in counts.items()
             if (c >= 2 * 1.6 if " " in key else c >= min_c)]
    # penalizza gli unigrammi contenuti in frasi forti
    items.sort(key=lambda kv: -kv[1] * (1 + 0.15 * kv[0].count(" ")))
    chosen: list[tuple[str, float]] = []
    for key, c in items:
        if any(key in other for other, _ in chosen if " " in other) and " " not in key:
            continue
        chosen.append((key, c))
        if len(chosen) >= k:
            break
    if not chosen:
        return []
    top = chosen[0][1]
    res = []
    for key, c in chosen:
        disp = display[key].most_common(1)[0][0]
        if disp.islower() is False and disp.isupper() is False and not disp[0].isupper():
            disp = disp.lower()
        res.append({"term": disp, "score": round(c / top, 3)})
    return res


_ENTITY = re.compile(r"\b(?:[A-ZÀ-ÖØ-Þ][\w’'\-]+(?:\s+(?:di|de|del|della|von|van|da|of|the|la|le|du)?\s*[A-ZÀ-ÖØ-Þ][\w’'\-]+)*)")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_DATE = re.compile(r"\b(?:\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre|january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{4})\b", re.I)
_MONEY = re.compile(r"(?:[€$£]\s?\d[\d.,]*|\b\d[\d.,]*\s?(?:€|EUR|USD|euro|dollari|dollars)\b)")
_PERCENT = re.compile(r"\b\d+(?:[.,]\d+)?\s?%")


def entities(text: str, k: int = 30) -> list[dict]:
    """Entità euristiche: nomi propri (sequenze maiuscole non a inizio frase), date, importi, email, URL."""
    found: Counter[tuple[str, str]] = Counter()
    for rx, typ in ((_EMAIL, "email"), (_URL, "url"), (_DATE, "date"), (_MONEY, "amount"), (_PERCENT, "percent")):
        for m in rx.findall(text):
            found[(m.strip().rstrip(".,;"), typ)] += 1
    names: Counter[str] = Counter()
    for line in text.splitlines():
        for sent in sentences(line):
            for m in _ENTITY.finditer(sent):
                ent = m.group(0).strip()
                if sent[m.end():m.end() + 1] == ":":
                    continue  # etichetta ("Totale:", "Cliente:")
                first_word = m.start() == 0 or sent[:m.start()].rstrip().endswith((":", "-", "•", "—"))
                parts = ent.split()
                if first_word and len(parts) == 1:
                    continue
                if first_word and normalize(parts[0]) in ALL_STOP:
                    ent = " ".join(parts[1:])
                    if not ent or not ent[0].isupper():
                        continue
                if normalize(ent) in ALL_STOP or len(ent) < 3 or ent.isupper() and len(ent) > 12:
                    continue
                names[ent] += 1
    for ent, c in names.items():
        if " " in ent or c >= 2 or ent.isupper():
            found[(ent, "name")] += c
    items = sorted(found.items(), key=lambda kv: (-kv[1], kv[0][0]))
    return [{"text": t, "type": typ, "count": c} for (t, typ), c in items[:k]]


def summarize(text: str, n: int = 3, max_chars: int = 900) -> str:
    """Sintesi estrattiva: frasi più rappresentative (centralità TF), mantenute in ordine originale."""
    sents = [s for s in sentences(prose(text)) if 30 <= len(s) <= 600]
    if not sents:
        flat = " ".join(text.split())
        return flat[:max_chars] + ("…" if len(flat) > max_chars else "")
    if len(sents) <= n:
        return " ".join(sents)[:max_chars]
    df: Counter[str] = Counter()
    sent_toks = [tokens(s) for s in sents]
    for st in sent_toks:
        df.update(set(st))
    N = len(sents)
    doc_tf = Counter(t for st in sent_toks for t in st)
    scores = []
    for i, st in enumerate(sent_toks):
        if not st:
            scores.append(0.0)
            continue
        sc = sum(doc_tf[t] * math.log(1 + N / df[t]) for t in set(st)) / (len(st) ** 0.6)
        if i < 3:
            sc *= 1.25 - 0.08 * i  # le prime frasi tendono a essere introduttive
        scores.append(sc)
    best = sorted(sorted(range(N), key=lambda i: -scores[i])[:n])
    out = " ".join(sents[i] for i in best)
    return out if len(out) <= max_chars else out[:max_chars].rsplit(" ", 1)[0] + "…"


def guess_title(text: str, fallback: str) -> str:
    for line in text.splitlines()[:15]:
        line = line.strip().lstrip("#").strip()
        if 3 <= len(line) <= 120 and not line.endswith((".", ",", ";")) and len(words(line)) <= 16:
            return line
    return fallback
