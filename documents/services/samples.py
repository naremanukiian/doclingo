"""Synthetic specimen documents for demos and tests (fictional people, valid MRZ)."""
import io
import random
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .mrz import build_td3

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_MONO = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def _font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _noise(img, seed=7):
    """Light scan-like degradation so OCR is exercised realistically."""
    rnd = random.Random(seed)
    img = img.rotate(rnd.uniform(-0.6, 0.6), expand=False, fillcolor="white", resample=Image.BICUBIC)
    return img.filter(ImageFilter.GaussianBlur(0.4))


def passport():
    W, H = 1700, 1150
    img = Image.new("RGB", (W, H), (246, 244, 236))
    d = ImageDraw.Draw(img)
    label, value, title = _font(FONT, 22), _font(FONT_BOLD, 34), _font(FONT_BOLD, 44)
    d.text((60, 40), "REPUBLIC OF ARMENIA", font=title, fill=(40, 40, 90))
    d.text((60, 100), "PASSPORT", font=_font(FONT_BOLD, 36), fill=(40, 40, 90))
    d.rectangle((70, 230, 480, 760), outline=(120, 120, 120), width=3, fill=(225, 225, 225))
    d.text((200, 480), "PHOTO", font=label, fill=(120, 120, 120))

    def fld(x, y, lab, val):
        d.text((x, y), lab, font=label, fill=(90, 90, 90))
        d.text((x, y + 30), val, font=value, fill=(10, 10, 10))

    fld(560, 160, "Type", "P")
    fld(760, 160, "Country code", "ARM")
    fld(1160, 160, "Passport No.", "AR1234567")
    fld(560, 260, "Surname", "PETROSYAN")
    fld(560, 360, "Given names", "ANI")
    fld(560, 460, "Nationality", "ARMENIAN")
    fld(560, 560, "Date of birth", "14 MAR 1999")
    fld(1100, 560, "Sex", "F")
    fld(560, 660, "Place of birth", "YEREVAN")
    fld(560, 760, "Date of issue", "02 FEB 2021")
    fld(1100, 760, "Authority", "001")
    fld(560, 860, "Date of expiry", "01 FEB 2031")
    l1, l2 = build_td3("PETROSYAN", "ANI", "AR1234567", "ARM", "ARM", date(1999, 3, 14), "F", date(2031, 2, 1))
    mono = _font(FONT_MONO, 40)
    d.text((60, 990), l1, font=mono, fill=(0, 0, 0))
    d.text((60, 1060), l2, font=mono, fill=(0, 0, 0))
    return _noise(img), (l1, l2)


def _lined_document(title_lines, rows, footer, size=(1654, 2339), seed=3):
    W, H = size
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle((40, 40, W - 40, H - 40), outline=(60, 80, 130), width=6)
    y = 140
    for i, t in enumerate(title_lines):
        f = _font(FONT_BOLD, 54 if i == 0 else 34)
        w = d.textlength(t, font=f)
        d.text(((W - w) / 2, y), t, font=f, fill=(30, 40, 90))
        y += 90 if i == 0 else 60
    y += 80
    lab, val = _font(FONT, 32), _font(FONT_BOLD, 34)
    for k, v in rows:
        d.text((140, y), f"{k}:", font=lab, fill=(70, 70, 70))
        d.text((140 + d.textlength(f"{k}: ", font=lab) + 10, y - 1), v, font=val, fill=(0, 0, 0))
        y += 105
    y += 60
    body = _font(FONT, 30)
    for line in footer:
        d.text((140, y), line, font=body, fill=(20, 20, 20))
        y += 70
    return _noise(img, seed)


def birth_certificate():
    return _lined_document(
        ["CERTIFICATE OF BIRTH", "Republic of Armenia"],
        [("Full name of child", "Davit Hakobyan"),
         ("Date of birth", "05.07.2001"),
         ("Place of birth", "Gyumri, Armenia"),
         ("Sex", "Male"),
         ("Father", "Aram Hakobyan"),
         ("Mother", "Lilit Hakobyan"),
         ("Record No.", "1234/2001"),
         ("Date of registration", "12 July 2001"),
         ("Issued by", "Civil Registry Office")],
        ["This certificate is issued for submission to the competent authorities",
         "Head of the registry office", "Place of seal"],
    )


def property_deed():
    return _lined_document(
        ["CERTIFICATE OF TITLE", "Real Property Cadastre"],
        [("Certificate No.", "2719842"),
         ("Owner", "Narek Sargsyan"),
         ("Property address", "Yerevan, Kentron, Abovyan Street 12, Apartment 5"),
         ("Cadastral number", "01-012-0345-0067"),
         ("Type of property", "Residential apartment"),
         ("Total area", "84.6 sq m"),
         ("Type of right", "Ownership"),
         ("Date of registration", "2019-11-03"),
         ("Registered by", "Cadastre Committee")],
        ["Registrar", "Signature"],
        seed=11,
    )


def to_png_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def to_pdf_bytes(img):
    buf = io.BytesIO()
    img.save(buf, format="PDF", resolution=200)
    return buf.getvalue()


def write_all(directory):
    out = Path(directory)
    out.mkdir(parents=True, exist_ok=True)
    pp, _ = passport()
    files = {
        "passport_specimen.png": to_png_bytes(pp),
        "birth_certificate_specimen.pdf": to_pdf_bytes(birth_certificate()),
        "property_deed_specimen.png": to_png_bytes(property_deed()),
    }
    for name, data in files.items():
        (out / name).write_bytes(data)
    return [out / n for n in files]


def phone_photo(img, seed=5):
    """Simulate a handheld phone shot: dark desk, perspective tilt, rotation, uneven light."""
    import numpy as np
    import cv2
    rnd = random.Random(seed)
    src = np.array(img.convert("RGB"))
    h, w = src.shape[:2]
    W, H = int(w * 1.45), int(h * 1.55)
    bg = np.full((H, W, 3), (58, 46, 38), np.uint8)
    noise = np.random.default_rng(seed).integers(0, 18, (H, W, 1), dtype=np.uint8)
    bg = cv2.add(bg, np.repeat(noise, 3, axis=2))
    ox, oy = (W - w) / 2, (H - h) / 2
    j = lambda: rnd.uniform(-0.05, 0.05)
    dst = np.float32([[ox + w * j(), oy + h * j()], [ox + w * (1 + j()), oy + h * j()],
                      [ox + w * (1 + j()), oy + h * (1 + j())], [ox + w * j(), oy + h * (1 + j())]])
    m = cv2.getPerspectiveTransform(np.float32([[0, 0], [w, 0], [w, h], [0, h]]), dst)
    warped = cv2.warpPerspective(src, m, (W, H), borderMode=cv2.BORDER_CONSTANT, borderValue=(0, 0, 0))
    mask = cv2.warpPerspective(np.full((h, w), 255, np.uint8), m, (W, H))
    out = np.where(mask[..., None] > 0, warped, bg)
    rot = cv2.getRotationMatrix2D((W / 2, H / 2), rnd.uniform(-5, 5), 1.0)
    out = cv2.warpAffine(out, rot, (W, H), borderValue=(58, 46, 38))
    shade = np.linspace(0.78, 1.05, W, dtype=np.float32)[None, :, None]   # light falloff
    out = np.clip(out.astype(np.float32) * shade, 0, 255).astype(np.uint8)
    return Image.fromarray(out).filter(ImageFilter.GaussianBlur(0.6))


def id_card():
    """ID-1 card, front data and back MRZ rendered side by side on one sheet."""
    from .mrz import build_td1
    W, H = 1800, 1150
    img = Image.new("RGB", (W, H), (236, 242, 246))
    d = ImageDraw.Draw(img)
    label, value = _font(FONT, 22), _font(FONT_BOLD, 32)
    d.text((60, 40), "REPUBLIC OF ARMENIA", font=_font(FONT_BOLD, 40), fill=(30, 60, 110))
    d.text((60, 95), "IDENTITY CARD", font=_font(FONT_BOLD, 32), fill=(30, 60, 110))
    d.rectangle((60, 190, 400, 600), outline=(120, 120, 120), width=3, fill=(220, 225, 230))

    def fld(x, y, lab, val):
        d.text((x, y), lab, font=label, fill=(90, 90, 90))
        d.text((x, y + 30), val, font=value, fill=(10, 10, 10))

    fld(460, 180, "Surname", "KARAPETYAN")
    fld(460, 270, "Given names", "ARMEN")
    fld(460, 360, "Date of birth", "01.06.1990")
    fld(900, 360, "Sex", "M")
    fld(460, 450, "Nationality", "ARMENIAN")
    fld(460, 540, "Date of expiry", "01.06.2030")
    fld(1200, 180, "Card No.", "AN0123456")
    mono = _font(FONT_MONO, 44)
    for i, line in enumerate(build_td1("KARAPETYAN", "ARMEN", "AN0123456", "ARM", "ARM",
                                       date(1990, 6, 1), "M", date(2030, 6, 1))):
        d.text((60, 820 + i * 80), line, font=mono, fill=(0, 0, 0))
    return _noise(img, 21)


def marriage_certificate():
    return _lined_document(
        ["CERTIFICATE OF MARRIAGE", "Republic of Armenia"],
        [("Husband", "Tigran Avetisyan"),
         ("Wife", "Mariam Grigoryan"),
         ("Date of marriage", "14.02.2018"),
         ("Place of marriage", "Yerevan, Armenia"),
         ("Surname after marriage", "Avetisyan"),
         ("Record No.", "512/2018"),
         ("Issued by", "Civil Registry Office")],
        ["The marriage was registered in the civil status register of the",
         "Republic of Armenia under the record number shown above.",
         "Head of the registry office", "Place of seal"],
        seed=17,
    )
