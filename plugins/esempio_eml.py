"""Plugin di esempio: analizzatore per email (.eml).

Installazione: copiare in ~/.noema/plugins/ oppure impostare NOEMA_PLUGIN_PATH alla cartella.
Ogni plugin espone register(registry) e può registrare analizzatori e ricostruttori.
"""
from email import policy
from email.parser import BytesParser
from pathlib import Path

from noema.analyzers.base import Analysis, Context


class EmlAnalyzer:
    name = "eml"
    version = "1.0"
    priority = 60  # più alto del generico analizzatore di testo

    def accepts(self, path: Path, mime: str) -> bool:
        return path.suffix.lower() == ".eml"

    def analyze(self, path: Path, mime: str, ctx: Context) -> Analysis:
        msg = BytesParser(policy=policy.default).parse(path.open("rb"))
        body = msg.get_body(preferencelist=("plain", "html"))
        text = body.get_content() if body else ""
        a = Analysis(kind="document", mime="message/rfc822", analyzer=f"{self.name}/{self.version}")
        a.title = str(msg["subject"] or path.stem)
        a.metadata = {k: str(msg[k]) for k in ("from", "to", "cc", "date", "subject") if msg[k]}
        a.metadata["attachments"] = [p.get_filename() for p in msg.iter_attachments()]
        a.text = text
        a.segments = [{"kind": "paragraph", "text": p.strip()} for p in text.split("\n\n") if p.strip()]
        a.structure = {"blocks": [{"type": "heading", "level": 1, "text": a.title}]
                       + [{"type": "paragraph", "text": s["text"]} for s in a.segments]}
        if a.metadata["attachments"]:
            a.missing.append("Contenuto degli allegati non archiviato (archiviarli separatamente).")
        return a


def to_eml_summary(ar, out: Path) -> Path:
    """Ricostruttore d'esempio: un .eml con intestazioni e testo conservati."""
    md = ar.metadata
    out.write_text("\n".join(f"{k.title()}: {md[k]}" for k in ("from", "to", "date", "subject") if k in md)
                   + "\n\n" + ar.text, encoding="utf-8")
    return out


def register(registry) -> None:
    registry.register(EmlAnalyzer())
    registry.register_reconstructor("document", "eml", "Email ricostruita (intestazioni e testo)", to_eml_summary)
