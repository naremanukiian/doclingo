"""The finished certified translation as a format-neutral model.

The PDF and Word renderers both draw from this model, so the two files always say the same thing in the same
order. Everything on the page is in the target language; only the original spelling of personal names (in
brackets), codes and the machine-readable zone stay as they are on the original.
"""
import re
from dataclasses import dataclass, field

from django.conf import settings
from django.utils import timezone

from . import doctext
from .normalize import format_date, script_of
from .taxonomy import get_schema

NON_LATIN_TARGETS = {"hy", "ru"}
PHOTO_WORDS = {"photo", "photograph", "фото", "фотография", "լուսանկար", "photographie", "lichtbild", "foto"}


@dataclass
class Item:
    kind: str                 # field | text | heading
    label: str = ""
    value: str = ""
    source: str = ""
    mark_source: str = ""      # source text of the value (to detect seal / signature marks)
    page: int = 1
    top: float = 0.0
    left: float = 0.0
    height: float = 1.0


@dataclass
class DocModel:
    src: str
    tgt: str
    t: dict
    title: str
    subtitle: str
    letterhead: list
    items: list
    mrz: list
    photo: bool
    certified: bool
    revoked: bool
    revoked_note: str
    cert_no: str
    translator_name: str
    notary_name: str
    translator_statement: str
    notary_statement: str
    certified_on: str
    signature: str = ""
    key_fp: str = ""
    content_hash: str = ""
    verify_url: str = ""
    header_left: str = ""
    header_right: str = ""
    annex: list = field(default_factory=list)   # PNG bytes of each original page


def _person(user):
    if not user:
        return ""
    return user.get_full_name() or user.get_username()


def _display_value(f, src, tgt):
    """Personal names keep the original spelling in brackets when the target uses another script."""
    v = (f.value_target or "").strip()
    if not v:
        return "—"
    if (f.kind == "name" and settings.DOCLINGO.get("ORIGINAL_NAME_IN_BRACKETS", True) and f.value_source
            and tgt in NON_LATIN_TARGETS and script_of(f.value_source) == "latin" and f.value_source not in v):
        return f"{v} ({f.value_source.strip()})"
    return v


def _reading_order(items):
    """Top-to-bottom, then left-to-right within a visual row (fields printed side by side on the original)."""
    placed = sorted([i for i in items if i.top is not None], key=lambda i: (i.page, i.top, i.left))
    rows, out = [], []
    for it in placed:
        row = rows[-1] if rows else None
        if row and row[0].page == it.page and abs(it.top - row[0].top) < 0.6 * max(row[0].height, it.height):
            row.append(it)
        else:
            rows.append([it])
    for row in rows:
        out += sorted(row, key=lambda i: i.left)
    return out + [i for i in items if i.top is None]


MARKS = {"place of seal", "seal", "stamp", "l.s.", "m.p.", "м.п.", "կ.տ.", "signature", "подпись", "печать",
         "ստորագրություն", "կնիք", "cachet", "sceau", "siegel", "unterschrift", "место печати"}


def _is_mark(text):
    return (text or "").strip().casefold().strip(" _:") in MARKS


def _is_heading(text):
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters) and len(text.split()) <= 8


def _looks_like_label(text):
    t = text.strip()
    return 0 < len(t.split()) <= 4 and not t.endswith((".", "։", "!", "?")) and not _is_heading(t)


def _pair_labels(items):
    """A short line printed directly above a short value ("Type" over "P") becomes one label/value row."""
    out, i = [], 0
    while i < len(items):
        it = items[i]
        nxt = items[i + 1] if i + 1 < len(items) else None
        if (it.kind == "text" and nxt is not None and nxt.kind == "text" and it.page == nxt.page
                and _looks_like_label(it.source) and not _is_heading(nxt.source) and len(nxt.value.split()) <= 4
                and 0 <= nxt.top - it.top < 2.6 * it.height and abs(nxt.left - it.left) < 2 * it.height):
            out.append(Item("field", label=it.value, value=nxt.value, source=it.source, mark_source=nxt.source,
                            page=it.page, top=it.top, left=it.left, height=it.height))
            i += 2
            continue
        out.append(it)
        i += 1
    return out


def build(job):
    src, tgt = job.source_lang, job.target_lang
    t = doctext.T[tgt]
    schema = get_schema(job.document_type)
    title = schema.titles.get(tgt, t["document"]) if schema.slug != "generic" else ""

    items = []
    for f in job.fields.all():
        b = f.bbox
        items.append(Item("field", label=f.label_target, value=_display_value(f, src, tgt), page=f.page,
                          top=b[1] if b else None, left=b[0] if b else 0,
                          height=(b[3] - b[1]) if b else 1))
    photo = schema.has_mrz
    for blk in job.blocks.all():
        src_text = blk.source_text.strip()
        if photo and src_text.lower().strip(" []()") in PHOTO_WORDS:
            continue                                   # replaced by the bracketed photograph note
        if "<<" in src_text:
            continue                                   # machine-readable zone is reproduced separately
        b = blk.bbox
        h = ((b[3] - b[1]) / max(1, blk.line_count)) if b else 1
        items.append(Item("text", value=(blk.target_text or "").strip() or src_text, source=src_text,
                          mark_source=src_text, page=blk.page,
                          top=b[1] if b else None, left=b[0] if b else 0, height=h))
    items = _pair_labels(_reading_order(items))

    # letterhead: the run of capitalised lines before the first field, minus a repeat of the document title
    titles = {v.casefold() for v in schema.titles.values()}
    keywords = [k.casefold() for lang in (src, "en") for k in schema.keywords.get(lang, [])]
    letterhead, own_title = [], None
    while items and items[0].kind == "text" and (_is_heading(items[0].source) or (
            len(items[0].source.split()) <= 6 and not items[0].source.rstrip().endswith((".", "։", ":")))):
        it = items.pop(0)
        src_cf = it.source.casefold()
        if own_title is None and schema.slug != "generic" and (
                src_cf in titles or it.value.casefold() in titles or any(k in src_cf for k in keywords)):
            own_title = it.value                       # the document's own heading, as translated, is the title
            continue
        letterhead.append(it.value.upper() if it.source.isupper() else it.value)
    if own_title:
        title = own_title
    if not title:
        title = letterhead.pop(-1) if letterhead else t["document"]
    for it in items:
        if it.kind == "text" and _is_heading(it.source):
            it.kind = "heading"
        # translator's convention: non-text marks (seal, signature) are described in square brackets
        if it.kind in ("text", "field") and _is_mark(it.mark_source):
            it.value = f"[{it.value.strip('[]')}]"

    mrz = list((job.metrics or {}).get("mrz") or []) if schema.has_mrz else []

    certified = bool(job.certificate_number) and job.status in ("approved", "revoked")
    revoked = job.status == "revoked"
    when = timezone.localtime(job.certified_at).date() if job.certified_at else None
    revoked_note = ""
    if revoked and job.revoked_at:
        revoked_note = t["revoked_note"].format(date=format_date(timezone.localtime(job.revoked_at).date(), tgt),
                                                reason=job.revocation_reason)
    translator, notary = _person(job.translator), _person(job.notary)

    annex = []
    if settings.DOCLINGO.get("ANNEX_ORIGINAL", True):
        for page in job.pages.all():
            if page.image:
                with page.image.open("rb") as fh:
                    annex.append(fh.read())

    from .rendering import verify_url
    return DocModel(
        src=src, tgt=tgt, t=t, title=title, subtitle=doctext.translation_from(src, tgt),
        letterhead=letterhead, items=items, mrz=mrz, photo=photo, certified=certified, revoked=revoked,
        revoked_note=revoked_note, cert_no=job.certificate_number,
        translator_name=translator, notary_name=notary if certified else "",
        translator_statement=doctext.translator_statement(src, tgt, translator),
        notary_statement=doctext.notary_statement(tgt, notary if certified else "", translator),
        certified_on=format_date(when, tgt) if when else "",
        signature=job.signature, key_fp=job.signing_key.fingerprint if job.signing_key else "",
        content_hash=job.content_hash, verify_url=verify_url(job) if certified else "",
        header_left=doctext.translation_from(src, tgt),
        header_right=(t["revoked"] if revoked else f"{t['cert_no']} {job.certificate_number}") if certified
        else t["draft"],
        annex=annex,
    )


def split_scripts(text):
    """Split text into (is_armenian, run) pieces; neutral characters stay with the run before them."""
    runs = []
    for ch in text:
        arm = "԰" <= ch <= "֏" or "ﬓ" <= ch <= "ﬗ"
        neutral = not ch.isalpha()
        if runs and (neutral or runs[-1][0] == arm):
            runs[-1][1].append(ch)
        else:
            runs.append([arm, [ch]])
    return [(a, "".join(c)) for a, c in runs]


def slug_filename(text):
    return re.sub(r"[^\w\-]+", "-", text, flags=re.UNICODE).strip("-")[:60] or "document"
