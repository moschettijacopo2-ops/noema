"""Genera i file di esempio usati da test e dimostrazioni (testo, DOCX, PDF, PDF scansionato, poster, video).

Uso: python examples/make_samples.py [cartella]   (default: examples/originali)
Richiede: Pillow, python-docx, fpdf2, ffmpeg. Le immagini/audio reali (astronaut, coffee, chelsea, jfk) vanno
scaricati a parte (vedi README).
"""
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).parent / "originali")
OUT.mkdir(parents=True, exist_ok=True)

REPORT = """# Piano idrico del Comune di Valfonda 2026

## Sintesi

Il Comune di Valfonda ha approvato il 14 marzo 2026 il nuovo piano per la gestione dell'acqua potabile. Il piano prevede un investimento complessivo di 4,2 milioni di euro in cinque anni, finanziato per il 60% dalla Regione Toscana e per il resto dal bilancio comunale. L'obiettivo principale è ridurre le perdite della rete idrica dal 38% al 18% entro il 2031.

## Situazione attuale

La rete idrica di Valfonda è lunga 212 chilometri e serve circa 18.400 abitanti. Gran parte delle condotte risale agli anni Sessanta ed è realizzata in fibrocemento e ghisa grigia. Nel 2025 sono stati registrati 341 guasti, concentrati soprattutto nelle frazioni di Poggio Alto e Case Nuove. Durante l'estate 2025 la frazione di Poggio Alto è rimasta senza acqua per undici giorni complessivi.

Le perdite stimate ammontano al 38% dell'acqua immessa in rete, un valore superiore alla media nazionale. Ogni anno vanno quindi dispersi circa 1,1 milioni di metri cubi di acqua trattata.

## Interventi previsti

- Sostituzione di 46 chilometri di condotte in fibrocemento, a partire da Poggio Alto.
- Installazione di 7.500 contatori intelligenti con lettura a distanza.
- Suddivisione della rete in 14 distretti idrici con misura continua di portata e pressione.
- Costruzione di un nuovo serbatoio da 2.000 metri cubi in località Monte Lecco.
- Campagna di sensibilizzazione nelle scuole sul risparmio idrico.

## Tempi e costi

| Intervento | Costo (milioni di euro) | Conclusione |
|---|---|---|
| Sostituzione condotte | 2,6 | 2030 |
| Contatori intelligenti | 0,9 | 2028 |
| Distretti idrici | 0,4 | 2027 |
| Serbatoio Monte Lecco | 0,3 | 2029 |

## Responsabilità

Il coordinamento del piano è affidato all'ingegnera Marta Bellandi, responsabile dell'Ufficio Tecnico comunale. Il gestore del servizio, Acque del Serchio S.p.A., eseguirà i lavori sulla rete. Il sindaco Paolo Venturini presenterà ogni anno al Consiglio comunale una relazione sullo stato di avanzamento.

## Rischi

Il rischio principale riguarda l'aumento dei prezzi dei materiali, che potrebbe ridurre i chilometri di condotte sostituiti. Un secondo rischio è la disponibilità delle imprese, già impegnate in altri cantieri della provincia di Lucca. Per ridurre i disagi, i lavori nelle frazioni saranno programmati fuori dalla stagione estiva.

Per informazioni: ufficio.tecnico@comune.valfonda.example oppure https://www.comune.valfonda.example/acqua
"""


def font(size, bold=False):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else
              "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "DejaVuSans.ttf", "arial.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def make_markdown():
    (OUT / "piano_idrico_valfonda.md").write_text(REPORT, encoding="utf-8")


def make_docx():
    import docx
    from docx.shared import Inches
    d = docx.Document()
    d.core_properties.title = "Verbale riunione progetto Aurora"
    d.core_properties.author = "Giulia Ferri"
    d.add_heading("Verbale riunione progetto Aurora", 0)
    d.add_paragraph("Data: 3 novembre 2026 — Luogo: sede di Bologna, sala Volta. Presenti: Giulia Ferri "
                    "(project manager), Luca Moretti (sviluppo), Sara Conti (design), Ahmed Rahimi (qualità).")
    d.add_heading("1. Stato del progetto", 1)
    d.add_paragraph("Il progetto Aurora, la nuova applicazione di prenotazione per le biblioteche civiche, è al "
                    "72% delle attività pianificate. Il rilascio della versione beta è confermato per il 15 gennaio "
                    "2027. Il budget utilizzato è di 184.000 euro su 250.000 euro previsti.")
    d.add_heading("2. Problemi emersi", 1)
    for t in ("L'integrazione con il catalogo regionale restituisce errori sul 4% delle richieste.",
              "I test di accessibilità hanno rilevato contrasti insufficienti in tre schermate.",
              "Il fornitore delle notifiche SMS ha aumentato le tariffe del 20%."):
        d.add_paragraph(t, style="List Bullet")
    d.add_heading("3. Decisioni", 1)
    d.add_paragraph("Si decide di sostituire le notifiche SMS con notifiche push e email. Sara Conti rivedrà la "
                    "palette dei colori entro il 20 novembre. Luca Moretti aprirà una segnalazione formale al "
                    "catalogo regionale.")
    d.add_heading("4. Azioni", 1)
    t = d.add_table(rows=1, cols=3)
    t.style = "Table Grid"
    for i, h in enumerate(("Azione", "Responsabile", "Scadenza")):
        t.rows[0].cells[i].text = h
    for row in (("Nuova palette accessibile", "Sara Conti", "20/11/2026"),
                ("Segnalazione catalogo regionale", "Luca Moretti", "10/11/2026"),
                ("Piano test beta", "Ahmed Rahimi", "01/12/2026")):
        c = t.add_row().cells
        for i, v in enumerate(row):
            c[i].text = v
    # immagine incorporata: un piccolo schema
    im = Image.new("RGB", (600, 300), "#f4f6fb")
    dr = ImageDraw.Draw(im)
    for i, (lab, col) in enumerate((("Analisi", "#4c6ef5"), ("Sviluppo", "#12b886"), ("Beta", "#fab005"))):
        dr.rounded_rectangle((30 + i * 190, 110, 190 + i * 190, 190), 14, fill=col)
        dr.text((55 + i * 190, 140), lab, fill="white", font=font(24, True))
    im.save(OUT / "_schema.png")
    d.add_picture(str(OUT / "_schema.png"), width=Inches(5))
    (OUT / "_schema.png").unlink()
    d.add_paragraph("Prossima riunione: 1 dicembre 2026.")
    d.save(OUT / "verbale_aurora.docx")


def make_pdf():
    from fpdf import FPDF
    pdf = FPDF()
    pdf.set_title("Guida alla manutenzione della bicicletta")
    pdf.set_author("Officina Ciclica")
    pdf.add_font("DejaVu", "", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    pdf.add_font("DejaVu", "B", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    pages = [
        ("Guida alla manutenzione della bicicletta",
         ["Questa guida spiega come mantenere efficiente una bicicletta da città con pochi attrezzi. "
          "Una manutenzione regolare riduce i guasti, aumenta la sicurezza e allunga la vita dei componenti.",
          "Attrezzi necessari: chiavi a brugola da 4, 5 e 6 mm, una pompa con manometro, olio per catena, "
          "uno straccio pulito e due leve per copertoni."]),
        ("Pressione degli pneumatici",
         ["La pressione corretta è indicata sul fianco del copertone. Per una bicicletta da città il valore "
          "tipico è compreso tra 3,5 e 5 bar. Controllare la pressione ogni due settimane.",
          "Una pressione troppo bassa aumenta il rischio di forature da pizzicamento; una pressione troppo "
          "alta riduce l'aderenza sul bagnato."]),
        ("Catena e freni",
         ["Pulire la catena ogni 300 chilometri con uno straccio, poi applicare una goccia di olio su ogni "
          "maglia. Rimuovere l'olio in eccesso per non attirare la polvere.",
          "I pattini dei freni vanno sostituiti quando le scanalature non sono più visibili. Se la leva del "
          "freno arriva a toccare il manubrio, il cavo deve essere tensionato."]),
    ]
    for title, paras in pages:
        pdf.add_page()
        pdf.set_font("DejaVu", "B", 18)
        pdf.multi_cell(0, 10, title)
        pdf.ln(4)
        pdf.set_font("DejaVu", "", 12)
        for p in paras:
            pdf.multi_cell(0, 7, p)
            pdf.ln(3)
    pdf.output(str(OUT / "manutenzione_bici.pdf"))


def make_scanned_pdf():
    """PDF senza testo (solo immagine): richiede OCR."""
    im = Image.new("RGB", (1240, 1754), "white")
    dr = ImageDraw.Draw(im)
    dr.text((100, 120), "RICEVUTA DI PAGAMENTO N. 2026/0457", fill="black", font=font(40, True))
    lines = ["Data: 21 settembre 2026", "Cliente: Studio Rossi & Associati", "Descrizione: canone annuale",
             "assistenza informatica", "Importo: 1.250,00 euro", "IVA 22%: 275,00 euro", "Totale: 1.525,00 euro",
             "Pagamento con bonifico bancario."]
    for i, l in enumerate(lines):
        dr.text((100, 260 + i * 70), l, fill="black", font=font(34))
    im = im.rotate(0.6, fillcolor="white")
    im.save(OUT / "ricevuta_scansione.pdf", "PDF", resolution=150)


def make_poster():
    im = Image.new("RGB", (1200, 800), "#1b2a49")
    dr = ImageDraw.Draw(im)
    for i in range(0, 800, 4):
        dr.line((0, i, 1200, i), fill=(27 + i // 20, 42 + i // 30, 73 + i // 12))
    dr.ellipse((820, 80, 1100, 360), fill="#ffd166")
    dr.polygon([(0, 800), (300, 420), (600, 800)], fill="#2d6a4f")
    dr.polygon([(350, 800), (700, 380), (1050, 800)], fill="#40916c")
    dr.text((80, 80), "FESTIVAL DELLE STELLE", fill="white", font=font(64, True))
    dr.text((80, 170), "Osservatorio di Campo Imperatore", fill="#e0e0e0", font=font(36))
    dr.text((80, 225), "12 agosto 2026 - ore 21:30", fill="#ffd166", font=font(40, True))
    im.save(OUT / "locandina_festival.jpg", quality=92)


def make_video():
    """Video di ~11 s: tre scene (immagini) + audio jfk + sottotitoli incorporati."""
    imgs = [OUT / n for n in ("astronaut.png", "coffee.png", "chelsea.png")]
    audio = OUT / "jfk.flac"
    if not all(p.exists() for p in imgs + [audio]):
        print("video saltato: mancano astronaut/coffee/chelsea/jfk")
        return
    srt = OUT / "_jfk.srt"
    srt.write_text("1\n00:00:00,300 --> 00:00:04,000\nAnd so my fellow Americans,\n\n"
                   "2\n00:00:04,000 --> 00:00:07,800\nask not what your country can do for you,\n\n"
                   "3\n00:00:07,800 --> 00:00:11,000\nask what you can do for your country.\n", encoding="utf-8")
    inputs = []
    for p in imgs:
        inputs += ["-loop", "1", "-t", "3.7", "-i", str(p)]
    flt = ";".join(f"[{i}:v]scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,"
                   f"setsar=1,fps=25[v{i}]" for i in range(3))
    flt += ";[v0][v1][v2]concat=n=3:v=1:a=0[v]"
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs, "-i", str(audio), "-i", str(srt), "-filter_complex", flt,
           "-map", "[v]", "-map", "3:a", "-map", "4:s", "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-b:a", "192k", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng", "-shortest",
           str(OUT / "discorso_jfk.mp4")]
    subprocess.run(cmd, check=True)
    srt.unlink()
    # stessa audio come trascrizione affiancata per l'archivio audio
    (OUT / "jfk.srt").write_text(
        "1\n00:00:00,300 --> 00:00:04,000\nAnd so my fellow Americans,\n\n"
        "2\n00:00:04,000 --> 00:00:07,800\nask not what your country can do for you,\n\n"
        "3\n00:00:07,800 --> 00:00:11,000\nask what you can do for your country.\n", encoding="utf-8")


if __name__ == "__main__":
    make_markdown()
    make_docx()
    make_pdf()
    make_scanned_pdf()
    make_poster()
    make_video()
    for p in sorted(OUT.iterdir()):
        print(f"{p.stat().st_size:>10}  {p.name}")
