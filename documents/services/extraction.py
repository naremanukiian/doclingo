"""Classification and structured field extraction driven by the taxonomy."""
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from . import mrz as mrzlib
from .normalize import parse_area, parse_country, parse_date, parse_sex
from .taxonomy import GENERIC, LANGS, SCHEMAS, get_schema

SEPARATORS = " \t:;,-–—/|._()[]"


@dataclass
class FieldCandidate:
    key: str
    value: str
    page: int
    bbox: list | None
    conf: float
    method: str
    line_ids: set = field(default_factory=set)
    score: float = 0.0
    flags: list = field(default_factory=list)


@dataclass
class ExtractionResult:
    schema_slug: str
    classification_score: float
    scores: dict
    fields: dict                 # key -> FieldCandidate
    free_lines: list             # [(page_no, line_index, OcrLine, verbatim: bool)]
    mrz: object = None


# ------------------------------------------------------------------ classification
def _norm(text):
    return re.sub(r"\s+", " ", text.lower()).strip()


def _anchor_regex(anchor):
    return re.compile(rf"(?<!\w){re.escape(anchor)}(?!\w)", re.IGNORECASE)


def classify(pages, source_lang):
    full = _norm(" \n ".join(ln.text for p in pages for ln in p.lines))
    found = mrzlib.detect([m for p in pages for m in p.mrz_lines]
                          or [ln.text for p in pages for ln in p.lines if "<<" in ln.text])
    mrz_format = found.format if found and found.score >= 0.5 else None
    scores = {}
    for slug, schema in SCHEMAS.items():
        if slug == GENERIC.slug:
            continue
        score = 0.0
        for lang, words in schema.keywords.items():
            for w in words:
                if _anchor_regex(w).search(full):
                    score += 1.0 if lang in (source_lang, "en") else 0.6
        if schema.fields:
            hits = 0
            for f in schema.fields:
                anchors = {a for lang in LANGS for a in f.anchors_for(lang)}
                if any(_anchor_regex(a).search(full) for a in anchors):
                    hits += 1
            score += 2.0 * hits / len(schema.fields)
        if schema.has_mrz and mrz_format == schema.mrz_format:
            score += 3.0
        scores[slug] = round(score, 2)
    best = max(scores, key=scores.get) if scores else GENERIC.slug
    if scores.get(best, 0) < 1.5:
        return GENERIC.slug, scores.get(best, 0), scores
    return best, scores[best], scores


# ------------------------------------------------------------------ extraction
def _anchor_table(schema, source_lang):
    langs = [source_lang] + (["en"] if source_lang != "en" else [])
    table = []
    for f in schema.fields:
        seen = set()
        for lang in langs:
            for a in f.anchors_for(lang):
                if a not in seen:
                    seen.add(a)
                    table.append((f, a, _anchor_regex(a)))
    table.sort(key=lambda t: -len(t[1]))  # longest anchor first
    return table


def _all_lang_anchors(f):
    return sorted({a for lang in LANGS for a in f.anchors_for(lang)}, key=len, reverse=True)


def _find_matches(text, table):
    taken = []
    matches = []
    for f, anchor, rx in table:
        for m in rx.finditer(text):
            s, e = m.span()
            if any(s < te and e > ts for ts, te in taken):
                continue
            taken.append((s, e))
            matches.append((s, e, f, False))
    matches.sort(key=lambda t: t[0])
    if not matches:
        matches = _fuzzy_matches(text, table)
    # A later anchor of a field already labelled on this line is part of the value
    # ("Issued by: Civil Registry Office"), not a second label.
    out, seen = [], set()
    for s, e, f, fz in matches:
        if f.key in seen:
            continue
        seen.add(f.key)
        out.append((s, e, f, fz))
    return out


FUZZY_THRESHOLD = 86
_OCR_CONFUSIONS = [("rn", "m"), ("vv", "w"), ("cl", "d"), ("0", "o"), ("1", "l"), ("|", "l"), ("5", "s"), ("8", "b")]


def _ocr_fold(text):
    """Collapse the glyph confusions Tesseract typically makes, so 'Surnarne' compares equal to 'Surname'."""
    t = text.lower()
    for a, b in _OCR_CONFUSIONS:
        t = t.replace(a, b)
    return t


def _fuzzy_matches(text, table):
    """OCR-tolerant fallback: compare the first words of the line with each anchor ("Surnarne" ~ "surname")."""
    words = re.split(r"(\s+)", text)
    best = None
    for f, anchor, _ in table:
        if len(anchor) < 6:
            continue
        n = len(anchor.split())
        prefix = "".join(words[: 2 * n - 1]).rstrip(SEPARATORS)
        score = fuzz.ratio(_ocr_fold(prefix), _ocr_fold(anchor))
        if score >= FUZZY_THRESHOLD and (best is None or score > best[0]):
            best = (score, len(prefix), f)
    if not best:
        return []
    return [(0, best[1], best[2], True)]


def _at_line_start(text, start):
    return not text[:start].strip(SEPARATORS)


def _clean_value(raw, f):
    v = raw.strip(SEPARATORS)
    original = v
    changed = True
    while changed and v:  # drop bilingual label echoes: "Surname / Ազգանուն / Nom: X"
        changed = False
        for a in _all_lang_anchors(f):
            if v.lower().startswith(a):
                v = v[len(a):].strip(SEPARATORS)
                changed = True
                break
    # "Issued by: Civil Registry Office" - the echo *is* the value, keep it
    return v.strip() or original


def _word_offsets(line):
    pos, out = 0, []
    for w in line.words:
        out.append((pos, w))
        pos += len(w["text"]) + 1
    return out


def _label_columns(line, matches, j):
    """Horizontal extent of the j-th label on a line (up to the next label)."""
    offs = _word_offsets(line)
    s = matches[j][0]
    x_start = next((w["bbox"][0] for pos, w in offs if pos + len(w["text"]) > s), line.bbox[0])
    if j + 1 < len(matches):
        ns = matches[j + 1][0]
        x_end = next((w["bbox"][0] for pos, w in offs if pos + len(w["text"]) > ns), float("inf"))
    else:
        x_end = float("inf")
    return x_start, x_end


def _value_below(page, i, line_matches, j, allow_reocr=True):
    """Label-above-value layout: take the words under the label's column on the next lines;
    if OCR dropped them (single letters like "F"), re-read that small region."""
    line = page.lines[i]
    lh = max(1, line.bbox[3] - line.bbox[1])
    tol = lh * 1.5
    x_start, x_end = _label_columns(line, line_matches[i], j)
    for k in range(i + 1, min(i + 6, len(page.lines))):
        nxt = page.lines[k]
        if nxt.bbox[1] - line.bbox[3] > 3 * lh:
            break
        if line_matches[k]:
            continue
        words = [w for w in nxt.words if x_start - tol <= w["bbox"][0] < x_end - tol]
        if not words:
            continue
        text = " ".join(w["text"] for w in words).strip(SEPARATORS)
        if not text:
            continue
        bbox = [min(w["bbox"][0] for w in words), min(w["bbox"][1] for w in words),
                max(w["bbox"][2] for w in words), max(w["bbox"][3] for w in words)]
        confs = [w["conf"] for w in words if w["conf"] >= 0]
        return text, bbox, sum(confs) / len(confs) if confs else 0.0, k
    return _reocr_region(page, line, x_start, x_end, lh) if allow_reocr else None


def _reocr_region(page, line, x_start, x_end, lh):
    import pytesseract
    x0 = max(0, int(x_start - lh))
    x1 = int(min(page.image.width, x_end - lh if x_end != float("inf") else x_start + 18 * lh))
    y0, y1 = int(line.bbox[3] + 2), int(min(page.image.height, line.bbox[3] + 2.6 * lh))
    if x1 - x0 < lh or y1 - y0 < lh / 2:
        return None
    crop = page.image.crop((x0, y0, x1, y1))
    data = pytesseract.image_to_data(crop, lang="eng", config="--psm 7", output_type=pytesseract.Output.DICT)
    words = [(t.strip(), float(c), (l, tp, w, h)) for t, c, l, tp, w, h in
             zip(data["text"], data["conf"], data["left"], data["top"], data["width"], data["height"]) if t.strip()]
    if not words:
        return None
    text = " ".join(w[0] for w in words).strip(SEPARATORS)
    l = min(w[2][0] for w in words)
    t = min(w[2][1] for w in words)
    r = max(w[2][0] + w[2][2] for w in words)
    b = max(w[2][1] + w[2][3] for w in words)
    conf = sum(w[1] for w in words) / len(words)
    return (text, [x0 + l, y0 + t, x0 + r, y0 + b], conf, None) if text else None


def _words_bbox(line, start_char):
    pos, picked = 0, []
    for w in line.words:
        if pos >= start_char:
            picked.append(w["bbox"])
        pos += len(w["text"]) + 1
    if not picked:
        return line.bbox
    return [min(b[0] for b in picked), min(b[1] for b in picked), max(b[2] for b in picked), max(b[3] for b in picked)]


def _in_zone(bbox, zone, size):
    if not zone or not bbox:
        return False
    w, h = size
    cx, cy = (bbox[0] + bbox[2]) / 2 / w, (bbox[1] + bbox[3]) / 2 / h
    return zone[0] <= cx <= zone[2] and zone[1] <= cy <= zone[3]


def validate(kind, value, pattern=None):
    """Return a list of human-readable problems with an extracted value."""
    problems = []
    if not value:
        return ["No value found"]
    if kind == "date" and not parse_date(value):
        problems.append("Unrecognised date format")
    elif kind == "sex" and not parse_sex(value):
        problems.append("Unrecognised sex marker")
    elif kind == "country" and not parse_country(value):
        problems.append("Unknown country")
    elif kind == "area" and parse_area(value) is None:
        problems.append("No numeric area found")
    elif kind == "name" and re.search(r"\d", value):
        problems.append("Name contains digits")
    if pattern and not re.match(pattern, value.replace(" ", "").upper()):
        problems.append("Does not match expected format")
    return problems


def extract(pages, schema_slug, source_lang):
    schema = get_schema(schema_slug)
    table = _anchor_table(schema, source_lang)
    candidates = {}
    used = set()  # (page, line_idx)

    for page in pages:
        size = page.image.size
        n = len(page.lines)
        line_matches = [_find_matches(ln.text, table) for ln in page.lines]
        for i, line in enumerate(page.lines):
            matches = line_matches[i]
            for j, (s, e, f, fuzzy) in enumerate(matches):
                end = matches[j + 1][0] if j + 1 < len(matches) else len(line.text)
                value = _clean_value(line.text[e:end], f)
                ids = {(page.number, i)}
                bbox, conf = _words_bbox(line, e), line.conf
                if not value:
                    # labels sit at the start of a line or after another short label ("Type  Country code")
                    label_like = j > 0 or len(line.text[:s].split()) <= 2
                    found = _value_below(page, i, line_matches, j, allow_reocr=label_like)
                    if found:
                        value, bbox, conf, k = found
                        if k is not None:
                            ids.add((page.number, k))
                problems = validate(f.kind, value, f.pattern)
                score = conf * (1.25 if _in_zone(bbox, f.zone, size) else 1.0) * (0.5 if problems else 1.0)
                score *= 1.3 if _at_line_start(line.text, s) else 1.0
                if fuzzy:
                    score *= 0.9
                cand = FieldCandidate(f.key, value, page.number, bbox, conf, "anchor~fuzzy" if fuzzy else "anchor",
                                      ids, score, problems)
                prev = candidates.get(f.key)
                if prev is None or cand.score > prev.score:
                    candidates[f.key] = cand

    for cand in candidates.values():
        used |= cand.line_ids

    # ---- passport MRZ: fill gaps + cross-check the visual zone
    mrz_result = None
    if schema.has_mrz:
        raw = [m for p in pages for m in p.mrz_lines] or [ln.text for p in pages for ln in p.lines if "<<" in ln.text]
        mrz_result = mrzlib.detect(raw)
        if mrz_result:
            _apply_mrz(candidates, mrz_result, schema)
        for p in pages:
            for i, ln in enumerate(p.lines):
                if "<<" in ln.text or re.fullmatch(r"[A-Z0-9<]{28,}", ln.text.replace(" ", "")):
                    used.add((p.number, i))

    free = []
    for p in pages:
        for i, ln in enumerate(p.lines):
            if (p.number, i) in used:
                continue
            verbatim = "<<" in ln.text or bool(re.fullmatch(r"[\W\d_]+", ln.text))
            free.append((p.number, i, ln, verbatim))

    for f in schema.fields:
        if f.required and f.key not in candidates:
            candidates[f.key] = FieldCandidate(f.key, "", 1, None, 0.0, "missing", set(), 0.0, ["Required field not found"])

    return ExtractionResult(schema.slug, 0.0, {}, candidates, free, mrz_result)


def _apply_mrz(candidates, m, schema):
    conf = 96.0 if m.valid else 55.0
    mrz_values = {
        "surname": m.surname,
        "given_names": m.given_names,
        "document_number": m.document_number,
        "nationality": m.nationality,
        "issuing_state": m.issuing_state,
        "date_of_birth": m.date_of_birth.isoformat() if m.date_of_birth else "",
        "date_of_expiry": m.date_of_expiry.isoformat() if m.date_of_expiry else "",
        "sex": m.sex,
    }
    keys = {f.key for f in schema.fields}
    for key, mval in mrz_values.items():
        if key not in keys or not mval:
            continue
        cand = candidates.get(key)
        if cand is None or not cand.value:
            flags = [] if m.valid else ["MRZ check digit failed"]
            candidates[key] = FieldCandidate(key, mval, 1, None, conf, "mrz", set(), conf, flags)
            continue
        if not _agrees(key, cand.value, mval):
            if m.valid and key not in ("date_of_birth", "date_of_expiry", "sex") and fuzz.ratio(
                    _ocr_fold(re.sub(r"\W", "", cand.value)), _ocr_fold(re.sub(r"\W", "", mval))) >= 90:
                # same glyphs modulo OCR confusions -> trust the check-digit-validated MRZ
                cand.value, cand.method, cand.conf = mval, "anchor→mrz", conf
                cand.flags = []
            elif m.valid and m.checks.get(key, True):
                cand.flags.append(f"Differs from MRZ ({mval})")
        else:
            cand.conf = max(cand.conf, conf if m.valid else cand.conf)
            cand.method = "anchor+mrz" if m.valid else cand.method
            # MRZ agreement resolves OCR-format doubts on this field
            if m.valid:
                cand.flags = [fl for fl in cand.flags if fl == "Does not match expected format"]


def _agrees(key, viz, mval):
    if key.startswith("date"):
        d = parse_date(viz)
        return bool(d) and d.isoformat() == mval
    if key == "sex":
        return parse_sex(viz) == mval
    if key in ("nationality", "issuing_state"):
        return parse_country(viz) == mval or viz.strip().upper() == mval
    a = re.sub(r"[^A-Z0-9]", "", viz.upper())
    b = re.sub(r"[^A-Z0-9]", "", mval.upper())
    return a == b


# ------------------------------------------------------------------ paragraphs
_TERMINAL = (".", "!", "?", ":", "։", "…")


def _is_heading(text):
    letters = [c for c in text if c.isalpha()]
    return bool(letters) and all(c.isupper() for c in letters) and len(text.split()) <= 8


_JOINERS = {"of", "the", "and", "to", "in", "for", "a", "an", "by", "on", "at", "with", "from", "or",
            "de", "du", "des", "la", "le", "et", "à", "en", "der", "die", "das", "und", "von", "im", "zu", "mit",
            "и", "в", "на", "с", "к", "по", "о", "от", "для", "և", "ու", "եւ"}


def _continues(prev_text, next_text):
    """Language cues that a sentence runs on to the next line."""
    last = prev_text.rstrip().split()[-1].lower() if prev_text.split() else ""
    return (prev_text.rstrip().endswith((",", ";", "-", "—", "(")) or last in _JOINERS
            or next_text[:1].islower())


def group_paragraphs(free_lines):
    """Join OCR lines that belong to one paragraph, so engines translate whole sentences.

    Two consecutive lines are joined when they are on the same page, stacked closely, share a left edge and font
    size, neither is a heading in capitals, and the first line runs about as far right as the second (a short first
    line means the paragraph ended there). A hyphen at the end of a line is a word break and is removed.
    Returns dicts with page, order, text, bbox, conf, verbatim and lines.
    """
    out = []
    # right edge of the text column each line belongs to, to tell a full line from a short last line
    col_right = {}
    for page_no, idx, ln, verbatim in free_lines:
        h = max(1, ln.bbox[3] - ln.bbox[1])
        for (pg, left), right in list(col_right.items()):
            if pg == page_no and abs(left - ln.bbox[0]) < 1.5 * h:
                col_right[(pg, left)] = max(right, ln.bbox[2])
                break
        else:
            col_right[(page_no, ln.bbox[0])] = ln.bbox[2]

    def full_width(page_no, left, right, h):
        for (pg, l), r in col_right.items():
            if pg == page_no and abs(l - left) < 1.5 * h:
                return right >= r - 0.18 * (r - l)
        return False

    for page_no, idx, ln, verbatim in free_lines:
        text = ln.text.strip()
        h = max(1, ln.bbox[3] - ln.bbox[1])
        prev = out[-1] if out else None
        gap = (ln.bbox[1] - prev["bbox"][3]) if prev else None
        joinable = (
            prev is not None and not verbatim and not prev["verbatim"] and prev["page"] == page_no
            and not _is_heading(text) and not _is_heading(prev["last"])
            and abs(ln.bbox[0] - prev["left"]) < 1.5 * h
            and 0.75 < h / prev["h"] < 1.33
            and full_width(page_no, prev["left"], prev["right"], h)
            and not prev["last"].rstrip().endswith(_TERMINAL)
            and gap is not None and 0 <= gap < 1.7 * h
            and (gap < 0.9 * h or _continues(prev["last"], text))
        )
        if joinable:
            if prev["text"].endswith("-") and text[:1].islower():
                prev["text"] = prev["text"][:-1] + text
            else:
                prev["text"] += " " + text
            b = prev["bbox"]
            prev["bbox"] = [min(b[0], ln.bbox[0]), b[1], max(b[2], ln.bbox[2]), max(b[3], ln.bbox[3])]
            prev["conf"] = (prev["conf"] * prev["lines"] + ln.conf) / (prev["lines"] + 1)
            prev["lines"] += 1
            prev["right"], prev["last"] = ln.bbox[2], text
        else:
            out.append({"page": page_no, "order": idx, "text": text, "bbox": list(ln.bbox), "conf": ln.conf,
                        "verbatim": verbatim, "lines": 1, "left": ln.bbox[0], "right": ln.bbox[2], "h": h,
                        "last": text})
    for seg in out:
        for k in ("left", "right", "h", "last"):
            seg.pop(k)
    return out
