"""The certified translation as an editable Word file (.docx), matching the PDF section for section.

Uses fonts that ship with Windows and macOS so it opens correctly anywhere: Sylfaen when Armenian is involved
(it covers Armenian, Latin and Cyrillic), Times New Roman otherwise, Consolas for the machine-readable zone.
Page numbers are real Word fields ("Page 1 of 3" stays correct after edits). Drafts carry a diagonal watermark.
"""
import io

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .document import build

INK = RGBColor(0x1B, 0x2A, 0x33)
MUTED = RGBColor(0x5E, 0x6B, 0x72)
ACCENT = RGBColor(0x14, 0x31, 0x3D)
RED = RGBColor(0xA2, 0x3B, 0x2C)
RULE_HEX = "C9D2D0"
TINT_HEX = "F2F5F4"


# ------------------------------------------------------------------ low-level helpers
def _font(run, name, size=None, bold=None, italic=None, color=None):
    run.font.name = name
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), name)
    if size:
        run.font.size = Pt(size)
    if bold is not None:
        run.bold = bold
    if italic is not None:
        run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    return run


def _space(p, before=0, after=0, line=None):
    pf = p.paragraph_format
    pf.space_before, pf.space_after = Pt(before), Pt(after)
    if line:
        pf.line_spacing = line
    return p


def _cell_borders(cell, **edges):
    """edges: top/bottom/left/right = (size_eighths_pt, hex) or None to clear."""
    tcPr = cell._tc.get_or_add_tcPr()
    borders = tcPr.find(qn("w:tcBorders"))
    if borders is None:
        borders = OxmlElement("w:tcBorders")
        tcPr.append(borders)
    for edge in ("top", "left", "bottom", "right"):
        el = OxmlElement(f"w:{edge}")
        spec = edges.get(edge)
        if spec:
            el.set(qn("w:val"), "single")
            el.set(qn("w:sz"), str(spec[0]))
            el.set(qn("w:color"), spec[1])
        else:
            el.set(qn("w:val"), "nil")
        borders.append(el)


def _shade(cell, hex_fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tcPr.append(shd)


def _cell_margins(table, top=60, bottom=60, left=0, right=120):
    tblPr = table._tbl.tblPr
    mar = OxmlElement("w:tblCellMar")
    for side, v in (("top", top), ("left", left), ("bottom", bottom), ("right", right)):
        el = OxmlElement(f"w:{side}")
        el.set(qn("w:w"), str(v))
        el.set(qn("w:type"), "dxa")
        mar.append(el)
    tblPr.append(mar)


def _no_table_borders(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        el = OxmlElement(f"w:{edge}")
        el.set(qn("w:val"), "nil")
        borders.append(el)
    tblPr.append(borders)


def _widths(table, widths_mm):
    table.autofit = False
    for row in table.rows:
        for cell, w in zip(row.cells, widths_mm):
            cell.width = Mm(w)
    grid = table._tbl.tblGrid
    for col, w in zip(grid.findall(qn("w:gridCol")), widths_mm):
        col.set(qn("w:w"), str(int(w / 25.4 * 1440)))


def _field(paragraph, instr, font, size, color):
    """Insert a Word field such as PAGE or NUMPAGES."""
    for kind, text in (("begin", None), ("instr", instr), ("separate", None), ("text", "1"), ("end", None)):
        run = paragraph.add_run()
        _font(run, font, size, color=color)
        if kind in ("begin", "separate", "end"):
            fc = OxmlElement("w:fldChar")
            fc.set(qn("w:fldCharType"), kind)
            run._element.append(fc)
        elif kind == "instr":
            it = OxmlElement("w:instrText")
            it.set(qn("xml:space"), "preserve")
            it.text = f" {text} "
            run._element.append(it)
        else:
            run.text = text


def _bottom_rule(paragraph, hex_color=RULE_HEX, size=4):
    pPr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:bottom")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), str(size))
    b.set(qn("w:space"), "4")
    b.set(qn("w:color"), hex_color)
    bdr.append(b)
    pPr.append(bdr)


def _top_rule(paragraph, hex_color=RULE_HEX, size=4):
    pPr = paragraph._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    b = OxmlElement("w:top")
    b.set(qn("w:val"), "single")
    b.set(qn("w:sz"), str(size))
    b.set(qn("w:space"), "4")
    b.set(qn("w:color"), hex_color)
    bdr.append(b)
    pPr.append(bdr)


def _watermark(header, text):
    """Diagonal light text behind every page (a VML WordArt shape in the header, as Word itself does it)."""
    from xml.sax.saxutils import quoteattr
    from docx.oxml import parse_xml
    xml = (
        '<w:r xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">'
        '<w:pict>'
        '<v:shapetype id="_x0000_t136" coordsize="21600,21600" o:spt="136" adj="10800" '
        'path="m@7,l@8,m@5,21600l@6,21600e">'
        '<v:path textpathok="t" o:connecttype="custom"/><v:textpath on="t" fitshape="t"/>'
        '<o:lock v:ext="edit" text="t" shapetype="t"/></v:shapetype>'
        '<v:shape id="DocLingoWatermark" o:spid="_x0000_s2049" type="#_x0000_t136" '
        'style="position:absolute;margin-left:0;margin-top:0;width:460pt;height:62pt;rotation:328;'
        'z-index:-251654144;mso-position-horizontal:center;mso-position-horizontal-relative:margin;'
        'mso-position-vertical:center;mso-position-vertical-relative:margin" '
        'o:allowincell="f" fillcolor="#EAD3CE" stroked="f">'
        '<v:fill opacity=".55"/>'
        f'<v:textpath style="font-family:&quot;Arial&quot;;font-size:1pt;font-weight:bold" string={quoteattr(text)}/>'
        '</v:shape></w:pict></w:r>'
    )
    p = header.add_paragraph()
    p._p.append(parse_xml(xml))


# ------------------------------------------------------------------ document
def render(job):
    m = build(job)
    t = m.t
    armenian = "hy" in (m.src, m.tgt)
    serif = "Sylfaen" if armenian else "Times New Roman"
    sans = "Sylfaen" if armenian else "Arial"
    mono = "Consolas"

    doc = Document()
    core = doc.core_properties
    core.title, core.subject = f"{m.title} — {m.subtitle}", m.cert_no or t["draft"]
    core.author, core.keywords = m.translator_name or "DocLingo", "certified translation"

    st = doc.styles["Normal"]
    st.font.name, st.font.size = serif, Pt(11)
    st.font.color.rgb = INK
    rf = st.element.get_or_add_rPr().get_or_add_rFonts()
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        rf.set(qn(attr), serif)
    st.paragraph_format.space_after = Pt(0)

    sec = doc.sections[0]
    sec.page_width, sec.page_height = Mm(210), Mm(297)
    sec.left_margin = sec.right_margin = Mm(22)
    sec.top_margin, sec.bottom_margin = Mm(27), Mm(24)
    sec.header_distance, sec.footer_distance = Mm(12), Mm(10)
    text_w = 210 - 44

    # header: language pair on the left, certificate number (or DRAFT) on the right
    flagged = not m.certified or m.revoked
    ht = sec.header.add_table(rows=1, cols=2, width=Mm(text_w))
    _no_table_borders(ht)
    _cell_margins(ht, top=0, bottom=60, left=0, right=0)
    left, right = ht.cell(0, 0), ht.cell(0, 1)
    _font(left.paragraphs[0].add_run(m.header_left), sans, 8, color=MUTED)
    right.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
    _font(right.paragraphs[0].add_run(m.header_right), sans, 8, bold=flagged, color=RED if flagged else MUTED)
    for c in (left, right):
        _cell_borders(c, bottom=(4, RULE_HEX))
    _widths(ht, [text_w * 0.6, text_w * 0.4])
    hp0 = sec.header.paragraphs[0]
    hp0._p.getparent().remove(hp0._p)                      # drop the empty default paragraph above the table
    if flagged:
        _watermark(sec.header, t["revoked"] if m.revoked else t["draft"])

    # footer: certificate | Page n of m | fingerprint
    ft = sec.footer.add_table(rows=1, cols=3, width=Mm(text_w))
    _no_table_borders(ft)
    _cell_margins(ft, top=60, bottom=0, left=0, right=0)
    a, b, c = ft.cell(0, 0), ft.cell(0, 1), ft.cell(0, 2)
    for cell in (a, b, c):
        _cell_borders(cell, top=(4, RULE_HEX))
    if m.certified:
        _font(a.paragraphs[0].add_run(m.cert_no), sans, 7.5, color=MUTED)
        c.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.RIGHT
        _font(c.paragraphs[0].add_run("SHA-256 " + m.content_hash[:16]), sans, 7.5, color=MUTED)
    fp = b.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    before, _, rest = t["page"].partition("{n}")
    middle, _, after = rest.partition("{m}")
    _font(fp.add_run(before), sans, 8, color=MUTED)
    _field(fp, "PAGE", sans, 8, MUTED)
    _font(fp.add_run(middle), sans, 8, color=MUTED)
    _field(fp, "NUMPAGES", sans, 8, MUTED)
    _font(fp.add_run(after), sans, 8, color=MUTED)
    _widths(ft, [text_w * 0.33, text_w * 0.34, text_w * 0.33])
    fp0 = sec.footer.paragraphs[0]
    fp0._p.getparent().remove(fp0._p)
    sec.footer.add_paragraph()

    # letterhead, title, subtitle
    for line in m.letterhead:
        p = _space(doc.add_paragraph(), 0, 2)
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        _font(p.add_run(line), sans, 9.5, bold=True, color=ACCENT)
    p = _space(doc.add_paragraph(), 8, 2)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(p.add_run(m.title.upper()), serif, 20, bold=True, color=ACCENT)
    p = _space(doc.add_paragraph(), 0, 4)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(p.add_run(m.subtitle), serif, 9.5, italic=True, color=MUTED)
    rule = _space(doc.add_paragraph(), 0, 14)
    rule.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(rule.add_run("―" * 6), serif, 9, color=ACCENT)

    # the translation itself
    photo_w = 36 if m.photo else 0
    cols = [photo_w, (text_w - photo_w) * 0.36, (text_w - photo_w) * 0.64] if m.photo \
        else [text_w * 0.36, text_w * 0.64]
    if m.items:
        table = doc.add_table(rows=len(m.items), cols=len(cols))
        _no_table_borders(table)
        _cell_margins(table)
        table.alignment = WD_TABLE_ALIGNMENT.LEFT
        off = 1 if m.photo else 0
        for r, it in enumerate(m.items):
            row = table.rows[r]
            lab, val = row.cells[off], row.cells[off + 1]
            if it.kind == "field":
                _font(lab.paragraphs[0].add_run(it.label), sans, 8, color=MUTED)
                _font(val.paragraphs[0].add_run(it.value), serif, 11)
                for c in (lab, val):
                    _cell_borders(c, bottom=(4, RULE_HEX))
            else:
                merged = lab.merge(val)
                _font(merged.paragraphs[0].add_run(it.value), serif, 11 if it.kind == "text" else 10.5,
                      bold=it.kind == "heading")
                _cell_borders(merged)
        if m.photo:
            photo = table.cell(0, 0).merge(table.cell(len(m.items) - 1, 0))
            _cell_borders(photo)
            box = photo.add_table(rows=1, cols=1)
            inner = box.cell(0, 0)
            _shade(inner, TINT_HEX)
            _cell_borders(inner, top=(4, RULE_HEX), bottom=(4, RULE_HEX), left=(4, RULE_HEX), right=(4, RULE_HEX))
            inner.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            box.rows[0].height = Mm(40)
            _widths(box, [30])
            ip = inner.paragraphs[0]
            ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
            _font(ip.add_run(t["photo"]), serif, 8.5, italic=True, color=MUTED)
            photo.paragraphs[0]._p.getparent().remove(photo.paragraphs[0]._p)
        _widths(table, cols)

    if m.mrz:
        box = doc.add_table(rows=1, cols=1)
        _no_table_borders(box)
        _cell_margins(box, top=120, bottom=140, left=170, right=170)
        cell = box.cell(0, 0)
        _shade(cell, TINT_HEX)
        _widths(box, [text_w])
        _font(cell.paragraphs[0].add_run(t["mrz"]), sans, 8, color=MUTED)
        for line in m.mrz:
            lp = _space(cell.add_paragraph(), 2, 0)
            _font(lp.add_run(line), mono, 9)
        _space(doc.paragraphs[-1], 0, 0)
        doc.add_paragraph().paragraph_format.space_after = Pt(4)

    end = _space(doc.add_paragraph(), 12, 18)
    end.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _font(end.add_run(f"―――   {t['end']}   ―――"), serif, 9.5, italic=True, color=MUTED)

    _certification(doc, m, serif, sans, mono, text_w)

    if m.annex:
        new = doc.add_section(WD_SECTION.NEW_PAGE)
        new.header.is_linked_to_previous = True
        n = len(m.annex)
        for i, png in enumerate(m.annex, start=1):
            if i > 1:
                doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
            h = _space(doc.add_paragraph(), 0, 1)
            _font(h.add_run(t["annex"]), sans, 10, bold=True, color=ACCENT)
            c = _space(doc.add_paragraph(), 0, 8)
            _font(c.add_run(t["annex_page"].format(n=i, m=n)), sans, 8, color=MUTED)
            from PIL import Image as PILImage
            iw, ih = PILImage.open(io.BytesIO(png)).size
            width = min(text_w, (297 - 27 - 24 - 25) * iw / ih)
            ip = doc.add_paragraph()
            ip.alignment = WD_ALIGN_PARAGRAPH.CENTER
            ip.add_run().add_picture(io.BytesIO(png), width=Mm(width))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _signature_table(doc, cells, serif, sans, widths, gap=7):
    """Name / signature / date, each on its own line with a gap between the lines."""
    n = len(cells)
    table = doc.add_table(rows=2, cols=2 * n - 1)
    _no_table_borders(table)
    _cell_margins(table, top=0, bottom=40, left=0, right=0)
    col_widths = []
    for i, (label, value) in enumerate(cells):
        col = 2 * i
        top, bottom = table.cell(0, col), table.cell(1, col)
        top.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
        _font(top.paragraphs[0].add_run(value or ""), serif, 11)
        _cell_borders(top, bottom=(6, "5E6B72"))
        _font(bottom.paragraphs[0].add_run(label), sans, 8, color=MUTED)
        col_widths.append(widths[i] - (gap if i < n - 1 else 0))
        if i < n - 1:
            col_widths.append(gap)
    table.rows[0].height = Mm(12)
    _widths(table, col_widths)
    table.cells_by_label = {i: 2 * i for i in range(n)}
    return table


def _certification(doc, m, serif, sans, mono, text_w):
    t = m.t
    h = _space(doc.add_paragraph(), 10, 4)
    h.paragraph_format.keep_with_next = True
    _font(h.add_run(t["translator_heading"]), sans, 10, bold=True, color=ACCENT)
    p = _space(doc.add_paragraph(), 0, 6, 1.15)
    p.paragraph_format.keep_with_next = True
    _font(p.add_run(m.translator_statement), serif, 10.5)
    w = text_w / 3
    _signature_table(doc, [(t["translator"], m.translator_name), (t["signature"], ""), (t["date"], m.certified_on)],
                     serif, sans, [w, w, w])

    h = _space(doc.add_paragraph(), 18, 4)
    h.paragraph_format.keep_with_next = True
    _font(h.add_run(t["notary_heading"]), sans, 10, bold=True, color=ACCENT)
    p = _space(doc.add_paragraph(), 0, 6, 1.15)
    p.paragraph_format.keep_with_next = True
    _font(p.add_run(m.notary_statement), serif, 10.5)
    row = _signature_table(doc, [(t["notary"], m.notary_name), (t["signature"], ""), (t["seal_label"], "")],
                           serif, sans, [(text_w - 34) / 2, (text_w - 34) / 2, 34])
    seal = row.cell(0, 4)
    _cell_borders(seal)
    seal.paragraphs[0].clear()
    seal.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    seal.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    _font(seal.paragraphs[0].add_run(t["seal"]), sans, 10, color=RGBColor(0x9A, 0xA6, 0xAB))
    row.cell(1, 4).paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    row.rows[0].height = Mm(22)

    doc.add_paragraph().paragraph_format.space_after = Pt(6)
    if not m.certified:
        p = doc.add_paragraph()
        _font(p.add_run(t["not_certified"]), sans, 9, italic=True, color=MUTED)
        return
    from .rendering import qr_png
    box = doc.add_table(rows=1, cols=2)
    _no_table_borders(box)
    _cell_margins(box, top=140, bottom=140, left=170, right=140)
    info, qr = box.cell(0, 0), box.cell(0, 1)
    for c in (info, qr):
        _shade(c, "F2F5F4")
    rows = [(t["cert_no"], m.cert_no, serif, 10.5), (t["date"], m.certified_on, serif, 10.5),
            (t["key"], m.key_fp, mono, 7.5), (t["fingerprint"], m.content_hash, mono, 7.5),
            (t["e_signature"], m.signature, mono, 7.5)]
    first = True
    for label, value, face, size in rows:
        p = info.paragraphs[0] if first else info.add_paragraph()
        first = False
        _space(p, 0, 3)
        _font(p.add_run(label + "\n"), sans, 7.5, color=MUTED)
        _font(p.add_run(value), face, size)
    p = _space(info.add_paragraph(), 4, 0)
    _font(p.add_run(t["verify"] + " "), sans, 8, color=MUTED)
    _font(p.add_run(m.verify_url), mono, 7.5)
    qp = qr.paragraphs[0]
    qp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    qp.add_run().add_picture(qr_png(m.verify_url), width=Mm(28))
    qr.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    _widths(box, [text_w - 36, 36])
    if m.revoked_note:
        p = _space(doc.add_paragraph(), 4, 0)
        _font(p.add_run(m.revoked_note), sans, 9, color=RED)
