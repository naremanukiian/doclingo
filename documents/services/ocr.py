"""OCR stage: turn a PDF / image upload into page images and positioned text lines."""
import io
import logging
import re
from dataclasses import dataclass, field

import pytesseract
from PIL import Image, ImageOps

logger = logging.getLogger(__name__)

MRZ_WHITELIST = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789<"

# Tesseract traineddata names for our language codes.
TESS_LANG = {"en": "eng", "hy": "hye", "ru": "rus", "fr": "fra", "de": "deu"}


@dataclass
class OcrLine:
    text: str
    bbox: list            # [x0, y0, x1, y1] in page pixels
    conf: float
    words: list = field(default_factory=list)

    def as_dict(self):
        return {"text": self.text, "bbox": self.bbox, "conf": round(self.conf, 1), "words": self.words}


@dataclass
class OcrPage:
    number: int
    image: Image.Image
    lines: list
    mrz_lines: list = field(default_factory=list)
    info: dict = field(default_factory=dict)

    @property
    def mean_conf(self):
        confs = [ln.conf for ln in self.lines if ln.conf >= 0]
        return sum(confs) / len(confs) if confs else 0.0


def available_languages():
    try:
        return set(pytesseract.get_languages(config=""))
    except Exception:  # pragma: no cover - tesseract missing
        return {"eng"}


def tesseract_langs(source_lang, configured="eng"):
    """Combine the configured packs with the source language pack, if installed."""
    have = available_languages()
    wanted = [p for p in configured.split("+") if p]
    src = TESS_LANG.get(source_lang)
    if src and src not in wanted:
        wanted.append(src)
    usable = [p for p in wanted if p in have]
    missing = [p for p in wanted if p not in have]
    if missing:
        logger.warning("Tesseract language packs not installed: %s (falling back to %s)", missing, usable)
    return "+".join(usable or ["eng"]), missing


def load_pages(fileobj, filename, dpi=300):
    """Return a list of RGB PIL images, one per page."""
    data = fileobj.read()
    name = filename.lower()
    if name.endswith(".pdf") or data[:4] == b"%PDF":
        from pdf2image import convert_from_bytes
        return [p.convert("RGB") for p in convert_from_bytes(data, dpi=dpi)]
    img = Image.open(io.BytesIO(data))
    pages = []
    try:
        for i in range(getattr(img, "n_frames", 1)):
            img.seek(i)
            pages.append(ImageOps.exif_transpose(img.copy()).convert("RGB"))
    except EOFError:
        pass
    return pages


def preprocess(img, info=None):
    """Grayscale, perspective/skew correction, lighting fix, upscale, and 90/180/270° rotation via OSD."""
    from . import vision
    gray = ImageOps.grayscale(img)
    gray, vinfo = vision.clean(gray)
    if info is not None:
        info.update(vinfo)
    if gray.width < 1500:
        factor = 1500 / gray.width
        gray = gray.resize((int(gray.width * factor), int(gray.height * factor)), Image.LANCZOS)
    gray = ImageOps.autocontrast(gray, cutoff=1)
    try:
        osd = pytesseract.image_to_osd(gray, output_type=pytesseract.Output.DICT)
        angle = int(osd.get("rotate", 0))
    except pytesseract.TesseractError:
        angle = 0  # OSD needs enough text; ignore on sparse pages
    if angle:
        # OSD is unreliable on forms with large fonts; only rotate if it reads better.
        rotated = gray.rotate(-angle, expand=True, fillcolor=255)
        if _quality(rotated) > _quality(gray) * 1.15:
            gray = rotated
    return gray


def _quality(img):
    small = img.resize((img.width // 2, img.height // 2)) if img.width > 2000 else img
    data = pytesseract.image_to_data(small, lang="eng", output_type=pytesseract.Output.DICT)
    confs = [float(c) for c, t in zip(data["conf"], data["text"]) if t.strip() and float(c) > 0]
    return sum(confs)


def _group_lines(data):
    lines = {}
    for i, word in enumerate(data["text"]):
        word = (word or "").strip()
        if not word:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        conf = float(data["conf"][i])
        lines.setdefault(key, []).append({"text": word, "bbox": [x, y, x + w, y + h], "conf": conf})
    out = []
    for words in lines.values():
        x0 = min(w["bbox"][0] for w in words)
        y0 = min(w["bbox"][1] for w in words)
        x1 = max(w["bbox"][2] for w in words)
        y1 = max(w["bbox"][3] for w in words)
        confs = [w["conf"] for w in words if w["conf"] >= 0]
        out.append(OcrLine(
            text=" ".join(w["text"] for w in words),
            bbox=[x0, y0, x1, y1],
            conf=sum(confs) / len(confs) if confs else 0.0,
            words=words,
        ))
    out.sort(key=lambda ln: (ln.bbox[1], ln.bbox[0]))
    return out


def ocr_mrz(gray):
    """Re-read the bottom of the page with an MRZ-only character whitelist."""
    h = gray.height
    crop = gray.crop((0, int(h * 0.65), gray.width, h))
    cfg = f"--psm 6 -c tessedit_char_whitelist={MRZ_WHITELIST}"
    text = pytesseract.image_to_string(crop, lang="eng", config=cfg)
    cands = [ln.replace(" ", "") for ln in text.splitlines()]
    keep = []
    for c in cands:
        if (len(c) >= 28 and c.count("<") >= 2) or (re.match(r"[PIAC][<A-Z][A-Z<]{3}", c) and "<<" in c):
            keep.append(c)
    return keep


def run_ocr(images, langs="eng", detect_mrz=True):
    pages = []
    for n, img in enumerate(images, start=1):
        info = {}
        gray = preprocess(img, info)
        data = pytesseract.image_to_data(gray, lang=langs, config="--psm 3",
                                         output_type=pytesseract.Output.DICT)
        lines = _group_lines(data)
        mrz = ocr_mrz(gray) if detect_mrz else []
        pages.append(OcrPage(number=n, image=gray.convert("RGB"), lines=lines, mrz_lines=mrz, info=info))
        logger.debug("OCR page %s: %s lines, mean conf %.1f, %s MRZ lines, %s", n, len(lines), pages[-1].mean_conf,
                     len(mrz), info)
    return pages
