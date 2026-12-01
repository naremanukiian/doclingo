"""Review PDF (original and translation side by side, for checking), JSON export and shared helpers.

The finished certified translation is produced by pdf.py and docx_out.py."""
import io
import os
from functools import lru_cache

from django.utils import timezone

from .taxonomy import get_schema

LANG_NAMES = {
    "en": {"en": "English", "hy": "Armenian", "ru": "Russian", "fr": "French", "de": "German"},
    "hy": {"en": "անգլերեն", "hy": "հայերեն", "ru": "ռուսերեն", "fr": "ֆրանսերեն", "de": "գերմաներեն"},
    "ru": {"en": "английского", "hy": "армянского", "ru": "русского", "fr": "французского", "de": "немецкого"},
    "fr": {"en": "anglais", "hy": "arménien", "ru": "russe", "fr": "français", "de": "allemand"},
    "de": {"en": "Englisch", "hy": "Armenisch", "ru": "Russisch", "fr": "Französisch", "de": "Deutsch"},
}
RU_TARGET = {"en": "английский", "hy": "армянский", "ru": "русский", "fr": "французский", "de": "немецкий"}

CERT_STATEMENT = {
    "en": "I, the undersigned notary, certify that this is a complete and accurate translation of the attached "
          "document from {src} into {tgt}.",
    "hy": "Ես՝ ստորագրող նոտարս, հավաստում եմ, որ սույնը կից փաստաթղթի {src}ից {tgt} ամբողջական և ճշգրիտ "
          "թարգմանությունն է։",
    "ru": "Я, нижеподписавшийся нотариус, удостоверяю, что настоящий перевод прилагаемого документа с {src} "
          "языка на {tgt} язык является полным и точным.",
    "fr": "Je soussigné(e), notaire, certifie que la présente traduction du document ci-joint {src} vers "
          "le {tgt} est complète et fidèle.",
    "de": "Ich, der unterzeichnende Notar, bestätige, dass dies eine vollständige und richtige Übersetzung des "
          "beigefügten Dokuments aus dem {src} ins {tgt} ist.",
}
DE_DATIVE = {"en": "Englischen", "hy": "Armenischen", "ru": "Russischen", "fr": "Französischen", "de": "Deutschen"}
DE_ACCUSATIVE = {"en": "Englische", "hy": "Armenische", "ru": "Russische", "fr": "Französische", "de": "Deutsche"}
UI = {
    "en": {"field": "Field", "original": "Original", "translation": "Translation", "text": "Other text on the document",
           "draft": "DRAFT — NOT CERTIFIED", "cert": "Notarial certification", "no": "Certificate No.",
           "notary": "Notary", "date": "Date", "hash": "Content fingerprint (SHA-256)", "sign": "Signature / seal"},
    "hy": {"field": "Դաշտ", "original": "Բնօրինակ", "translation": "Թարգմանություն",
           "text": "Փաստաթղթի այլ տեքստ", "draft": "ՆԱԽԱԳԻԾ — ՎԱՎԵՐԱՑՎԱԾ ՉԷ", "cert": "Նոտարական վավերացում",
           "no": "Վկայագրի համար", "notary": "Նոտար", "date": "Ամսաթիվ", "hash": "Բովանդակության հեշ (SHA-256)",
           "sign": "Ստորագրություն / կնիք"},
    "ru": {"field": "Поле", "original": "Оригинал", "translation": "Перевод", "text": "Прочий текст документа",
           "draft": "ПРОЕКТ — НЕ ЗАВЕРЕНО", "cert": "Нотариальное удостоверение", "no": "Номер удостоверения",
           "notary": "Нотариус", "date": "Дата", "hash": "Отпечаток содержания (SHA-256)", "sign": "Подпись / печать"},
    "fr": {"field": "Champ", "original": "Original", "translation": "Traduction", "text": "Autre texte du document",
           "draft": "PROJET — NON CERTIFIÉ", "cert": "Certification notariale", "no": "N° de certification",
           "notary": "Notaire", "date": "Date", "hash": "Empreinte du contenu (SHA-256)", "sign": "Signature / sceau"},
    "de": {"field": "Feld", "original": "Original", "translation": "Übersetzung", "text": "Weiterer Text im Dokument",
           "draft": "ENTWURF — NICHT BEGLAUBIGT", "cert": "Notarielle Beglaubigung", "no": "Beglaubigungsnr.",
           "notary": "Notar", "date": "Datum", "hash": "Inhalts-Fingerabdruck (SHA-256)",
           "sign": "Unterschrift / Siegel"},
}


def certification_text(job):
    s, t = job.source_lang, job.target_lang
    if t == "ru":
        return CERT_STATEMENT["ru"].format(src=LANG_NAMES["ru"][s], tgt=RU_TARGET[t])
    if t == "de":
        return CERT_STATEMENT["de"].format(src=DE_DATIVE[s], tgt=DE_ACCUSATIVE[t])
    if t == "fr":
        name = LANG_NAMES["fr"][s]
        src = f"de l'{name}" if name[0] in "aeiou" else f"du {name}"
        return CERT_STATEMENT["fr"].format(src=src, tgt=LANG_NAMES["fr"][t])
    return CERT_STATEMENT[t].format(src=LANG_NAMES[t][s], tgt=LANG_NAMES[t][t])


REVOKED = {"en": "CERTIFICATE REVOKED", "hy": "ՎԿԱՅԱԳԻՐԸ ՉԵՂԱՐԿՎԱԾ Է", "ru": "УДОСТОВЕРЕНИЕ ОТОЗВАНО",
           "fr": "CERTIFICATION RÉVOQUÉE", "de": "BEGLAUBIGUNG WIDERRUFEN"}


def verify_url(job):
    from django.conf import settings
    return f"{settings.DOCLINGO['SITE_URL'].rstrip('/')}/verify/{job.certificate_number}/"


def qr_png(data):
    import qrcode
    img = qrcode.make(data, box_size=6, border=1)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf


@lru_cache(maxsize=1)
def _font_paths():
    candidates = [
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/Library/Fonts/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf"),
        ("C:/Windows/Fonts/arialuni.ttf", "C:/Windows/Fonts/arialuni.ttf"),
    ]
    env = os.environ.get("DOCLINGO_FONT")
    if env:
        candidates.insert(0, (env, os.environ.get("DOCLINGO_FONT_BOLD", env)))
    for regular, bold in candidates:
        if os.path.exists(regular):
            return regular, bold if os.path.exists(bold) else regular
    return None, None


def _register_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    regular, bold = _font_paths()
    if not regular:
        return "Helvetica", "Helvetica-Bold"
    if "DL" not in pdfmetrics.getRegisteredFontNames():
        pdfmetrics.registerFont(TTFont("DL", regular))
        pdfmetrics.registerFont(TTFont("DL-Bold", bold))
    return "DL", "DL-Bold"


# ------------------------------------------------------------------ PDF
def render_review_pdf(job):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen import canvas
    from reportlab.platypus import Paragraph, Table, TableStyle

    font, bold = _register_fonts()
    ui = UI[job.target_lang]
    schema = get_schema(job.document_type)
    buf = io.BytesIO()
    W, H = landscape(A4)
    c = canvas.Canvas(buf, pagesize=(W, H))
    c.setTitle(f"{schema.titles[job.target_lang]} — {job.original_filename}")
    margin, gap, header = 12 * mm, 8 * mm, 16 * mm
    col_w = (W - 2 * margin - gap) / 2
    col_h = H - 2 * margin - header

    fields = list(job.fields.all())
    blocks = list(job.blocks.all())

    def draw_header(subtitle):
        c.setFont(bold, 13)
        c.drawString(margin, H - margin - 5 * mm, schema.titles[job.target_lang])
        c.setFont(font, 8)
        c.setFillColor(colors.HexColor("#555555"))
        c.drawString(margin, H - margin - 10 * mm, subtitle)
        c.drawRightString(W - margin, H - margin - 5 * mm, f"{job.source_lang.upper()} → {job.target_lang.upper()}  ·  "
                                                             f"{job.certificate_number or job.short_id}")
        c.setFillColor(colors.black)

    def watermark():
        if job.status != "approved":
            c.saveState()
            c.setFont(bold, 46)
            c.setFillColor(colors.Color(0.85, 0.1, 0.1, alpha=0.12))
            c.translate(W / 2, H / 2)
            c.rotate(25)
            c.drawCentredString(0, 0, REVOKED[job.target_lang] if job.status == "revoked" else ui["draft"])
            c.restoreState()

    # ---- side-by-side pages
    for page in job.pages.all():
        draw_header(f"{ui['original']}  |  {ui['translation']}  —  {job.original_filename}, p. {page.number}")
        scale = min(col_w / page.width, col_h / page.height)
        pw, ph = page.width * scale, page.height * scale
        top = H - margin - header
        x_left, x_right = margin, margin + col_w + gap
        y0 = top - ph
        with page.image.open("rb") as fh:
            c.drawImage(ImageReader(io.BytesIO(fh.read())), x_left, y0, pw, ph)
        c.setStrokeColor(colors.HexColor("#999999"))
        c.rect(x_left, y0, pw, ph)
        c.rect(x_right, y0, pw, ph)

        def place(text, bbox, size_hint=None, color=colors.black, label=None):
            if not text or not bbox:
                return
            bx0, by0, bx1, by1 = bbox
            x = x_right + bx0 * scale
            y = y0 + (page.height - by1) * scale
            box_w = max((bx1 - bx0) * scale, 40)
            avail = x_right + pw - x - 2
            size = size_hint or max(5.5, min(10, (by1 - by0) * scale * 0.85))
            while size > 4.5 and c.stringWidth(text, font, size) > max(box_w * 1.6, avail):
                size -= 0.5
            if label:
                c.setFont(font, 4.8)
                c.setFillColor(colors.HexColor("#7a7a7a"))
                c.drawString(x, y + size + 1, label)
            c.setFont(font, size)
            c.setFillColor(color)
            c.drawString(x, y, text)
            c.setFillColor(colors.black)

        for b in blocks:
            if b.page == page.number:
                place(b.target_text, b.bbox, color=colors.HexColor("#333333"))
        for f in fields:
            if f.page == page.number and f.bbox:
                place(f.value_target, f.bbox, color=colors.HexColor("#0b3d91"), label=f.label_target)
        watermark()
        c.showPage()

    # ---- field table + certification page
    draw_header(f"{ui['field']} / {ui['original']} / {ui['translation']}")
    st = ParagraphStyle("c", fontName=font, fontSize=8.5, leading=10.5)
    sth = ParagraphStyle("h", fontName=bold, fontSize=8.5, leading=10.5)

    def P(t, s=st):
        from xml.sax.saxutils import escape
        return Paragraph(escape(t or "—"), s)

    rows = [[P(ui["field"], sth), P(ui["original"], sth), P(ui["translation"], sth)]]
    for f in fields:
        rows.append([P(f"{f.label_target} / {f.label_source}"), P(f.value_source), P(f.value_target)])
    if blocks:
        rows.append([P(ui["text"], sth), "", ""])
        for b in blocks:
            rows.append(["", P(b.source_text), P(b.target_text)])
    table = Table(rows, colWidths=[(W - 2 * margin) * r for r in (0.24, 0.38, 0.38)], repeatRows=1)
    table.setStyle(TableStyle([
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#bbbbbb")),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1f6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]))
    avail_h = H - 2 * margin - header - 48 * mm
    parts = table.split(W - 2 * margin, avail_h)
    for i, part in enumerate(parts):
        if i:
            draw_header(f"{ui['field']} / {ui['original']} / {ui['translation']}")
        w, h = part.wrap(W - 2 * margin, avail_h)
        part.drawOn(c, margin, H - margin - header - h)
        if i < len(parts) - 1:
            watermark()
            c.showPage()

    # certification block
    yb = margin + 40 * mm
    c.setStrokeColor(colors.HexColor("#0b3d91"))
    c.rect(margin, margin, W - 2 * margin, 40 * mm)
    c.setFont(bold, 10)
    c.drawString(margin + 4 * mm, yb - 7 * mm, ui["cert"])
    statement = Paragraph(certification_text(job), ParagraphStyle("s", fontName=font, fontSize=8.5, leading=11))
    sw, sh = statement.wrap(W / 2 - margin, 30 * mm)
    statement.drawOn(c, margin + 4 * mm, yb - 9 * mm - sh)
    c.setFont(font, 8.5)
    x2 = W / 2 + 6 * mm
    lines = [
        (ui["no"], job.certificate_number or "—"),
        (ui["notary"], (job.notary.get_full_name() or job.notary.get_username()) if job.notary else "—"),
        (ui["date"], timezone.localtime(job.certified_at).strftime("%Y-%m-%d %H:%M") if job.certified_at else "—"),
        (ui["hash"], (job.content_hash[:20] + "…") if job.content_hash else "—"),
    ]
    for i, (k, v) in enumerate(lines):
        c.drawString(x2, yb - 8 * mm - i * 5 * mm, f"{k}: {v}")
    qr_size = 30 * mm
    if job.signature:
        c.setFont(font, 6.5)
        c.setFillColor(colors.HexColor("#0b3d91"))
        c.drawString(x2, margin + 9 * mm, f"Ed25519 · key {job.signing_key.fingerprint[:16]} · sig {job.signature[:28]}…")
        c.drawString(x2, margin + 5.5 * mm, verify_url(job))
        c.setFillColor(colors.black)
        c.drawImage(ImageReader(qr_png(verify_url(job))), W - margin - qr_size - 3 * mm, margin + 5 * mm,
                    qr_size, qr_size)
    c.line(x2, margin + 3.5 * mm, W - margin - qr_size - 6 * mm, margin + 3.5 * mm)
    c.setFont(font, 7)
    c.drawString(x2, margin + 1 * mm, ui["sign"])
    watermark()
    c.showPage()
    c.save()
    return buf.getvalue()


# ------------------------------------------------------------------ JSON
def job_to_dict(job, request=None):
    def url(path):
        return request.build_absolute_uri(path) if request else path

    return {
        "id": str(job.id),
        "status": job.status,
        "stage": job.stage,
        "document_type": job.document_type,
        "classification_score": job.classification_score,
        "source_lang": job.source_lang,
        "target_lang": job.target_lang,
        "ocr_confidence": job.ocr_confidence,
        "translator": job.translator_backend,
        "attempts": job.attempts,
        "error": job.error.splitlines()[0] if job.error else "",
        "certificate_number": job.certificate_number,
        "content_hash": job.content_hash,
        "certified_at": job.certified_at.isoformat() if job.certified_at else None,
        "signature": job.signature or None,
        "signing_key": job.signing_key.fingerprint if job.signing_key else None,
        "verify_url": verify_url(job) if job.certificate_number else None,
        "priority": job.priority,
        "due_at": job.due_at.isoformat() if job.due_at else None,
        "translator_user": job.translator.get_username() if job.translator else None,
        "notary_user": job.notary.get_username() if job.notary else None,
        "metrics": job.metrics,
        "fields": [{
            "key": f.key, "kind": f.kind, "label_source": f.label_source, "label_target": f.label_target,
            "value_source": f.value_source, "value_target": f.value_target, "confidence": f.confidence,
            "extraction": f.method, "translation": f.translation_method, "flagged": f.flagged,
            "flag_reason": f.flag_reason, "edited": f.edited, "page": f.page, "bbox": f.bbox,
        } for f in job.fields.all()],
        "text_blocks": [{
            "page": b.page, "source": b.source_text, "target": b.target_text, "translation": b.translation_method,
            "confidence": b.confidence, "flagged": b.flagged, "bbox": b.bbox,
        } for b in job.blocks.all()],
        "events": [{
            "seq": e.seq, "at": e.created_at.isoformat(), "actor": e.actor_name, "action": e.action,
            "from": e.from_status, "to": e.to_status, "note": e.note, "hash": e.hash, "prev_hash": e.prev_hash,
        } for e in job.events.all()],
        "links": {
            "self": url(f"/api/jobs/{job.id}/"),
            "pdf": url(f"/jobs/{job.id}/download/pdf/"),
            "docx": url(f"/jobs/{job.id}/download/docx/"),
            "review_pdf": url(f"/jobs/{job.id}/download/review/"),
        },
    }
