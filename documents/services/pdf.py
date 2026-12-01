"""The certified translation as a print-ready A4 PDF.

Layout, top to bottom: letterhead and title of the document in the target language, the translation in the
original's reading order (label/value rows, paragraphs, headings; a bracketed note where the photograph is), the
machine-readable zone as printed, "End of translation", the translator's certification, the notary's
certification with a place for the seal and the electronic-signature details with a QR code, then a copy of the
original as an annex. Every page carries a running header (language pair, certificate number) and "Page n of m".
"""
import io
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (BaseDocTemplate, CondPageBreak, Flowable, Frame, Image, KeepTogether, NextPageTemplate,
                                PageBreak, PageTemplate, Paragraph, Spacer, Table, TableStyle)

from .document import build, split_scripts

FONT_DIR = Path(__file__).resolve().parent.parent / "fonts"
INK = colors.HexColor("#1B2A33")
MUTED = colors.HexColor("#5E6B72")
RULE = colors.HexColor("#C9D2D0")
TINT = colors.HexColor("#F2F5F4")
ACCENT = colors.HexColor("#14313D")
W, H = A4
ML, MR, MT, MB = 22 * mm, 22 * mm, 27 * mm, 24 * mm


# ------------------------------------------------------------------ fonts
@lru_cache(maxsize=1)
def register_fonts():
    files = {
        "DLSerif": "NotoSerif-Regular.ttf", "DLSerif-Bold": "NotoSerif-Bold.ttf",
        "DLSerif-Italic": "NotoSerif-Italic.ttf",
        "DLSerifArm": "NotoSerifArmenian-Regular.ttf", "DLSerifArm-Bold": "NotoSerifArmenian-Bold.ttf",
        "DLSans": "NotoSans-Regular.ttf", "DLSans-Bold": "NotoSans-Bold.ttf",
        "DLSansArm": "NotoSansArmenian-Regular.ttf", "DLSansArm-Bold": "NotoSansArmenian-Bold.ttf",
        "DLMono": "IBMPlexMono-Regular.ttf",
    }
    for name, fn in files.items():
        if name not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(name, str(FONT_DIR / fn)))
    from reportlab.pdfbase.pdfmetrics import registerFontFamily
    registerFontFamily("DLSerif", normal="DLSerif", bold="DLSerif-Bold", italic="DLSerif-Italic",
                       boldItalic="DLSerif-Bold")
    registerFontFamily("DLSerifArm", normal="DLSerifArm", bold="DLSerifArm-Bold", italic="DLSerifArm",
                       boldItalic="DLSerifArm-Bold")
    registerFontFamily("DLSans", normal="DLSans", bold="DLSans-Bold", italic="DLSans", boldItalic="DLSans-Bold")
    registerFontFamily("DLSansArm", normal="DLSansArm", bold="DLSansArm-Bold", italic="DLSansArm",
                       boldItalic="DLSansArm-Bold")
    return True


def mk(text, family="serif"):
    """Escape text for a Paragraph and switch to the Armenian face for Armenian runs."""
    arm = "DLSerifArm" if family == "serif" else "DLSansArm"
    out = []
    for is_arm, run in split_scripts(text or ""):
        r = escape(run)
        out.append(f'<font face="{arm}">{r}</font>' if is_arm else r)
    return "".join(out)


def text_width(text, size, family="sans", bold=False):
    total = 0.0
    for is_arm, run in split_scripts(text):
        total += pdfmetrics.stringWidth(run, _face(family, is_arm, bold), size)
    return total


def _face(family, arm, bold):
    base = {"serif": "DLSerif", "sans": "DLSans"}[family] + ("Arm" if arm else "")
    return base + ("-Bold" if bold else "")


def draw_text(c, x, y, text, size, family="sans", bold=False, align="left", color=MUTED):
    if align != "left":
        w = text_width(text, size, family, bold)
        x = x - w if align == "right" else x - w / 2
    c.setFillColor(color)
    for is_arm, run in split_scripts(text):
        face = _face(family, is_arm, bold)
        c.setFont(face, size)
        c.drawString(x, y, run)
        x += pdfmetrics.stringWidth(run, face, size)


# ------------------------------------------------------------------ styles
def styles():
    s = {}
    s["body"] = ParagraphStyle("body", fontName="DLSerif", fontSize=10.5, leading=14.5, textColor=INK)
    s["value"] = ParagraphStyle("value", parent=s["body"], fontSize=11, leading=14.5)
    s["label"] = ParagraphStyle("label", fontName="DLSans", fontSize=8, leading=10.5, textColor=MUTED)
    s["heading"] = ParagraphStyle("heading", parent=s["body"], fontName="DLSerif-Bold", fontSize=10.5,
                                  spaceBefore=4)
    s["letterhead"] = ParagraphStyle("letterhead", fontName="DLSans-Bold", fontSize=9.5, leading=13,
                                     alignment=TA_CENTER, textColor=ACCENT)
    s["title"] = ParagraphStyle("title", fontName="DLSerif-Bold", fontSize=21, leading=26, alignment=TA_CENTER,
                                textColor=ACCENT, spaceBefore=4)
    s["subtitle"] = ParagraphStyle("subtitle", fontName="DLSerif-Italic", fontSize=9.5, leading=13,
                                   alignment=TA_CENTER, textColor=MUTED)
    s["section"] = ParagraphStyle("section", fontName="DLSans-Bold", fontSize=10, leading=13, textColor=ACCENT,
                                  spaceAfter=5)
    s["small"] = ParagraphStyle("small", fontName="DLSans", fontSize=8, leading=10.5, textColor=MUTED)
    s["mono"] = ParagraphStyle("mono", fontName="DLMono", fontSize=8.6, leading=12, textColor=INK)
    s["monosmall"] = ParagraphStyle("monosmall", fontName="DLMono", fontSize=7, leading=9, textColor=INK)
    s["end"] = ParagraphStyle("end", fontName="DLSerif-Italic", fontSize=9.5, leading=12, alignment=TA_CENTER,
                              textColor=MUTED)
    s["photo"] = ParagraphStyle("photo", fontName="DLSerif-Italic", fontSize=8.5, leading=11, alignment=TA_CENTER,
                                textColor=MUTED)
    return s


def P(text, style, family=None):
    fam = family or ("sans" if style.fontName.startswith("DLSans") else "serif")
    return Paragraph(mk(text, fam), style)


# ------------------------------------------------------------------ flowables
class Rule(Flowable):
    def __init__(self, width=None, color=RULE, thickness=0.6, space=4):
        super().__init__()
        self.w, self.color, self.t, self.space = width, color, thickness, space

    def wrap(self, aw, ah):
        self.aw = self.w or aw
        return self.aw, self.space * 2

    def draw(self):
        self.canv.setStrokeColor(self.color)
        self.canv.setLineWidth(self.t)
        x0 = (self.canv._pagesize[0] - ML - MR - self.aw) / 2 if self.w else 0
        self.canv.line(x0, self.space, x0 + self.aw, self.space)


class EndMark(Flowable):
    """Centered "End of translation" between two short rules."""

    def __init__(self, text, style):
        super().__init__()
        self.text, self.style = text, style

    def wrap(self, aw, ah):
        self.aw = aw
        return aw, 22

    def draw(self):
        c, cx, y = self.canv, self.aw / 2, 8
        tw = text_width(self.text, 9.5, "serif")
        c.setStrokeColor(RULE)
        c.setLineWidth(0.6)
        c.line(cx - tw / 2 - 40, y + 3, cx - tw / 2 - 10, y + 3)
        c.line(cx + tw / 2 + 10, y + 3, cx + tw / 2 + 40, y + 3)
        c.setFillColor(MUTED)
        x = cx - tw / 2
        for is_arm, run in split_scripts(self.text):
            face = "DLSerifArm" if is_arm else "DLSerif-Italic"
            c.setFont(face, 9.5)
            c.drawString(x, y, run)
            x += pdfmetrics.stringWidth(run, face, 9.5)


class SealPlace(Flowable):
    """Dashed circle where the notary's ink seal goes."""

    def __init__(self, label, size=27 * mm):
        super().__init__()
        self.label, self.size = label, size

    def wrap(self, aw, ah):
        return self.size, self.size

    def draw(self):
        c, r = self.canv, self.size / 2
        c.setStrokeColor(RULE)
        c.setDash(2, 2)
        c.setLineWidth(0.8)
        c.circle(r, r, r - 1)
        c.setDash()
        draw_text(c, r, r - 3, self.label, 9, "sans", align="center", color=colors.HexColor("#9AA6AB"))


class PhotoBox(Flowable):
    def __init__(self, text, style, w=30 * mm, h=40 * mm):
        super().__init__()
        self.text, self.style, self.bw, self.bh = text, style, w, h

    def wrap(self, aw, ah):
        return self.bw, self.bh

    def draw(self):
        c = self.canv
        c.setStrokeColor(RULE)
        c.setFillColor(TINT)
        c.setLineWidth(0.6)
        c.roundRect(0, 0, self.bw, self.bh, 3, stroke=1, fill=1)
        p = P(self.text, self.style)
        w, h = p.wrap(self.bw - 8, self.bh)
        p.drawOn(c, 4, (self.bh - h) / 2)


# ------------------------------------------------------------------ page decoration
class NumberedCanvas(rl_canvas.Canvas):
    """Draws "Page n of m" once the total is known."""

    def __init__(self, *args, model=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._saved, self.model = [], model

    def showPage(self):
        self._saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved)
        for state in self._saved:
            self.__dict__.update(state)
            self._footer(total)
            super().showPage()
        super().save()

    def _footer(self, total):
        m = self.model
        n = self._pageNumber
        draw_text(self, W / 2, 12 * mm, m.t["page"].format(n=n, m=total), 8, "sans", align="center")
        self.setStrokeColor(RULE)
        self.setLineWidth(0.5)
        self.line(ML, 17 * mm, W - MR, 17 * mm)
        if m.certified:
            draw_text(self, ML, 12 * mm, m.cert_no, 7.5, "sans")
            draw_text(self, W - MR, 12 * mm, "SHA-256 " + m.content_hash[:16], 7.5, "sans", align="right")


def _decorate(model, annex=False):
    def on_page(c, doc):
        c.saveState()
        draw_text(c, ML, H - 15 * mm, model.header_left, 8, "sans")
        draw_text(c, W - MR, H - 15 * mm, model.header_right, 8, "sans", bold=not model.certified or model.revoked,
                  align="right", color=colors.HexColor("#A23B2C") if (not model.certified or model.revoked) else MUTED)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.5)
        c.line(ML, H - 17.5 * mm, W - MR, H - 17.5 * mm)
        if (not model.certified or model.revoked) and not annex:
            c.translate(W / 2, H / 2)
            c.rotate(32)
            text = model.t["revoked"] if model.revoked else model.t["draft"]
            draw_text(c, 0, 0, text, 40, "sans", bold=True, align="center",
                      color=colors.Color(0.64, 0.23, 0.17, alpha=0.10))
        c.restoreState()
    return on_page


# ------------------------------------------------------------------ content
def _items_table(model, s, width):
    rows, style_cmds = [], []
    label_w = width * 0.36
    for it in model.items:
        r = len(rows)
        if it.kind == "field":
            rows.append([P(it.label, s["label"]), P(it.value, s["value"])])
            style_cmds.append(("LINEBELOW", (0, r), (-1, r), 0.4, RULE))
        elif it.kind == "heading":
            rows.append([P(it.value, s["heading"]), ""])
            style_cmds.append(("SPAN", (0, r), (-1, r)))
        else:
            rows.append([P(it.value, s["body"]), ""])
            style_cmds.append(("SPAN", (0, r), (-1, r)))
    if not rows:
        return None
    t = Table(rows, colWidths=[label_w, width - label_w], hAlign="LEFT")
    t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                           ("RIGHTPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 5),
                           ("BOTTOMPADDING", (0, 0), (-1, -1), 6)] + style_cmds))
    return t


def _mrz_block(model, s, width):
    lines = "<br/>".join(escape(x) for x in model.mrz)
    box = Table([[P(model.t["mrz"], s["label"])], [Paragraph(lines, s["mono"])]], colWidths=[width])
    box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT), ("LEFTPADDING", (0, 0), (-1, -1), 10),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 10), ("TOPPADDING", (0, 0), (0, 0), 8),
                             ("BOTTOMPADDING", (0, -1), (-1, -1), 9), ("ROUNDEDCORNERS", [4, 4, 4, 4])]))
    return box


def _signature_row(cells, s, width):
    """Row of 'Label / value' blocks above a line (name, signature, date)."""
    out = []
    for label, value in cells:
        out.append([P(value or " ", s["value"]), P(label, s["label"])])
    t = Table([[Table([c[0:1], c[1:2]], colWidths=[width / len(cells) - 10]) for c in out]],
              colWidths=[width / len(cells)] * len(cells))
    inner = TableStyle([("LINEBELOW", (0, 0), (-1, 0), 0.6, MUTED), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 2),
                        ("BOTTOMPADDING", (0, 0), (-1, 0), 3)])
    for cell in t._cellvalues[0]:
        cell.setStyle(inner)
    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                           ("VALIGN", (0, 0), (-1, -1), "BOTTOM")]))
    return t


def _certification(model, s, width):
    t = model.t
    out = [Spacer(1, 8 * mm)]

    tr = [P(t["translator_heading"], s["section"]), P(model.translator_statement, s["body"]), Spacer(1, 9 * mm),
          _signature_row([(t["translator"], model.translator_name), (t["signature"], ""),
                          (t["date"], model.certified_on)], s, width)]
    out.append(KeepTogether(tr))
    out.append(Spacer(1, 9 * mm))

    seal = SealPlace(t["seal"])
    no = [P(t["notary_heading"], s["section"]), P(model.notary_statement, s["body"]), Spacer(1, 6 * mm)]
    sig = _signature_row([(t["notary"], model.notary_name), (t["signature"], "")], s, width - 34 * mm)
    row = Table([[sig, seal]], colWidths=[width - 32 * mm, 32 * mm])
    row.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "BOTTOM"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                             ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    no.append(row)
    no.append(Spacer(1, 7 * mm))
    if model.certified:
        from .rendering import qr_png
        qr = Image(qr_png(model.verify_url), 27 * mm, 27 * mm)
        details = [
            [P(t["cert_no"], s["label"]), P(model.cert_no, s["value"])],
            [P(t["date"], s["label"]), P(model.certified_on, s["value"])],
            [P(t["key"], s["label"]), Paragraph(escape(model.key_fp), s["monosmall"])],
            [P(t["fingerprint"], s["label"]), Paragraph(escape(model.content_hash), s["monosmall"])],
            [P(t["e_signature"], s["label"]), Paragraph(escape(model.signature), s["monosmall"])],
        ]
        dt = Table(details, colWidths=[38 * mm, width - 38 * mm - 34 * mm])
        dt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("TOPPADDING", (0, 0), (-1, -1), 1.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
        verify = [P(t["verify"], s["small"]), Paragraph(escape(model.verify_url), s["monosmall"])]
        box = Table([[[dt, Spacer(1, 3), *verify], qr]], colWidths=[width - 32 * mm, 32 * mm])
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 10), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                 ("TOPPADDING", (0, 0), (-1, -1), 9), ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
                                 ("ROUNDEDCORNERS", [4, 4, 4, 4])]))
        no.append(box)
        if model.revoked_note:
            no += [Spacer(1, 4), P(model.revoked_note, ParagraphStyle("rv", parent=s["small"],
                                                                      textColor=colors.HexColor("#A23B2C")))]
    else:
        no.append(P(t["not_certified"], s["small"]))
    out.append(KeepTogether(no))
    return out


def _annex(model, s, width, height):
    out = []
    n = len(model.annex)
    for i, png in enumerate(model.annex, start=1):
        out += [PageBreak(), P(model.t["annex"], s["section"]),
                P(model.t["annex_page"].format(n=i, m=n), s["small"]), Spacer(1, 4 * mm)]
        reader = ImageReader(io.BytesIO(png))
        iw, ih = reader.getSize()
        scale = min(width / iw, (height - 22 * mm) / ih)
        img = Image(io.BytesIO(png), iw * scale, ih * scale)
        img.hAlign = "CENTER"
        out.append(img)
    return out


def render(job):
    register_fonts()
    model = build(job)
    s = styles()
    buf = io.BytesIO()
    width, height = W - ML - MR, H - MT - MB
    doc = BaseDocTemplate(buf, pagesize=A4, leftMargin=ML, rightMargin=MR, topMargin=MT, bottomMargin=MB,
                          title=f"{model.title} — {model.subtitle}", author=model.translator_name or "DocLingo",
                          subject=model.cert_no or "Draft translation", creator="DocLingo")
    frame = Frame(ML, MB, width, height, id="f", leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)
    doc.addPageTemplates([PageTemplate("main", [frame], onPage=_decorate(model)),
                          PageTemplate("annex", [frame], onPage=_decorate(model, annex=True))])

    story = [Spacer(1, 2 * mm)]
    for line in model.letterhead:
        story.append(P(line, s["letterhead"]))
    story += [Spacer(1, 3 * mm), P(model.title.upper(), s["title"]), Spacer(1, 1.5 * mm),
              P(model.subtitle, s["subtitle"]), Spacer(1, 3 * mm), Rule(width=40 * mm, color=ACCENT, thickness=0.8),
              Spacer(1, 6 * mm)]

    if model.photo:
        table = _items_table(model, s, width - 38 * mm)
        body = Table([[PhotoBox(model.t["photo"], s["photo"]), table or ""]], colWidths=[38 * mm, width - 38 * mm])
        body.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                  ("RIGHTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 4)]))
        story.append(body)
    else:
        table = _items_table(model, s, width)
        if table:
            story.append(table)
    if model.mrz:
        story += [Spacer(1, 6 * mm), _mrz_block(model, s, width)]
    story += [Spacer(1, 7 * mm), EndMark(model.t["end"], s["end"])]
    story += _certification(model, s, width)
    if model.annex:
        story.insert(len(story), NextPageTemplate("annex"))
        story += _annex(model, s, width, height)

    doc.build(story, canvasmaker=lambda *a, **k: NumberedCanvas(*a, model=model, **k))
    return buf.getvalue()
