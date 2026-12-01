"""Kind-aware value handling: dates, names, sex codes, countries and areas.

Legal translation rules encoded here:
* personal names are transliterated, never translated;
* dates are parsed and re-written in the target language's legal format;
* document / registry numbers are copied verbatim;
* country names and sex markers come from controlled vocabularies.
"""
import re
import unicodedata
from datetime import date

# ------------------------------------------------------------------ dates
MONTHS = {
    "en": ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"],
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre",
           "novembre", "décembre"],
    "de": ["januar", "februar", "märz", "april", "mai", "juni", "juli", "august", "september", "oktober",
           "november", "dezember"],
    "ru_nom": ["январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь",
               "ноябрь", "декабрь"],
    "ru": ["января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
           "ноября", "декабря"],
    "hy_nom": ["հունվար", "փետրվար", "մարտ", "ապրիլ", "մայիս", "հունիս", "հուլիս", "օգոստոս", "սեպտեմբեր",
               "հոկտեմբեր", "նոյեմբեր", "դեկտեմբեր"],
    "hy": ["հունվարի", "փետրվարի", "մարտի", "ապրիլի", "մայիսի", "հունիսի", "հուլիսի", "օգոստոսի", "սեպտեմբերի",
           "հոկտեմբերի", "նոյեմբերի", "դեկտեմբերի"],
}
_MONTH_LOOKUP = {}
for _names in MONTHS.values():
    for _i, _n in enumerate(_names, start=1):
        _MONTH_LOOKUP.setdefault(_n, _i)
        if len(_n) >= 3:
            # Common 3/4-letter abbreviations used on passports: MAR, MARS, MÄR, ՄԱՐ, МАР
            _MONTH_LOOKUP.setdefault(_n[:3], _i)
_MONTH_LOOKUP.update({"sept": 9, "mrz": 3, "dez": 12, "okt": 10, "déc": 12, "fév": 2, "févr": 2, "juil": 7,
                      "avr": 4, "janv": 1, "mai": 5})


def _month_token(tok):
    t = tok.lower().strip(".,")
    if t in _MONTH_LOOKUP:
        return _MONTH_LOOKUP[t]
    # bilingual passport months like "MAR/MARS" or "ՄԱՐ/MAR"
    for part in re.split(r"[/|]", t):
        if part in _MONTH_LOOKUP:
            return _MONTH_LOOKUP[part]
    return None


def _year(y):
    y = int(y)
    if y < 100:
        y += 2000 if y <= date.today().year % 100 + 10 else 1900
    return y


def parse_date(text):
    """Parse a date in any of the supported languages / layouts. Returns ``date`` or ``None``."""
    if not text:
        return None
    s = text.strip()
    m = re.search(r"\b(\d{4})[-./](\d{1,2})[-./](\d{1,2})\b", s)  # ISO-like
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return _safe_date(y, mo, d)
    m = re.search(r"\b(\d{1,2})[./-](\d{1,2})[./-](\d{2,4})\b", s)  # European dd.mm.yyyy
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), _year(m.group(3))
        return _safe_date(y, mo, d)
    tokens = re.findall(r"[^\W\d_]+(?:[/|][^\W\d_]+)*|\d+", s, flags=re.UNICODE)
    day = month = year = None
    for tok in tokens:
        if tok.isdigit():
            if len(tok) == 4 and year is None:
                year = int(tok)
            elif day is None and int(tok) <= 31:
                day = int(tok)
            elif year is None:
                year = _year(tok)
        elif month is None:
            month = _month_token(tok)
    if day and month and year:
        return _safe_date(year, month, day)
    return None


def _safe_date(y, mo, d):
    try:
        return date(y, mo, d)
    except ValueError:
        return None


def format_date(d, lang):
    if lang == "en":
        return f"{d.day} {MONTHS['en'][d.month - 1].capitalize()} {d.year}"
    if lang == "fr":
        day = "1er" if d.day == 1 else str(d.day)
        return f"{day} {MONTHS['fr'][d.month - 1]} {d.year}"
    if lang == "de":
        return f"{d.day}. {MONTHS['de'][d.month - 1].capitalize()} {d.year}"
    if lang == "ru":
        return f"{d.day} {MONTHS['ru'][d.month - 1]} {d.year} г."
    if lang == "hy":
        return f"{d.day} {MONTHS['hy'][d.month - 1]} {d.year} թ."
    return d.isoformat()


# ------------------------------------------------------------------ transliteration
HY_TO_LATIN = {
    "ա": "a", "բ": "b", "գ": "g", "դ": "d", "ե": "e", "զ": "z", "է": "e", "ը": "y", "թ": "t", "ժ": "zh",
    "ի": "i", "լ": "l", "խ": "kh", "ծ": "ts", "կ": "k", "հ": "h", "ձ": "dz", "ղ": "gh", "ճ": "ch", "մ": "m",
    "յ": "y", "ն": "n", "շ": "sh", "ո": "o", "չ": "ch", "պ": "p", "ջ": "j", "ռ": "r", "ս": "s", "վ": "v",
    "տ": "t", "ր": "r", "ց": "ts", "փ": "p", "ք": "k", "օ": "o", "ֆ": "f", "և": "ev",
}
RU_TO_LATIN = {  # ICAO Doc 9303 transliteration
    "а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh", "з": "z", "и": "i",
    "й": "i", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o", "п": "p", "р": "r", "с": "s", "т": "t",
    "у": "u", "ф": "f", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ъ": "ie", "ы": "y", "ь": "",
    "э": "e", "ю": "iu", "я": "ia",
}
# Latin -> target script (phonetic approximation; always flagged for review)
LATIN_TO_HY = [
    ("shch", "շչ"), ("tsh", "ճ"), ("sh", "շ"), ("ch", "չ"), ("zh", "ժ"), ("kh", "խ"), ("ts", "ց"), ("gh", "ղ"),
    ("dz", "ձ"), ("th", "թ"), ("ph", "ֆ"), ("ou", "ու"), ("oo", "ու"), ("ee", "ի"), ("ev", "և"), ("ye", "ե"),
    ("vo", "ո"), ("a", "ա"), ("b", "բ"), ("c", "կ"), ("d", "դ"), ("e", "ե"), ("f", "ֆ"), ("g", "գ"), ("h", "հ"),
    ("i", "ի"), ("j", "ջ"), ("k", "կ"), ("l", "լ"), ("m", "մ"), ("n", "ն"), ("o", "ո"), ("p", "պ"), ("q", "ք"),
    ("r", "ր"), ("s", "ս"), ("t", "տ"), ("u", "ու"), ("v", "վ"), ("w", "վ"), ("x", "քս"), ("y", "յ"), ("z", "զ"),
]
LATIN_TO_RU = [
    ("shch", "щ"), ("sh", "ш"), ("ch", "ч"), ("zh", "ж"), ("kh", "х"), ("ts", "ц"), ("ya", "я"), ("ia", "я"),
    ("yu", "ю"), ("iu", "ю"), ("yo", "ё"), ("a", "а"), ("b", "б"), ("c", "к"), ("d", "д"), ("e", "е"), ("f", "ф"),
    ("g", "г"), ("h", "х"), ("i", "и"), ("j", "дж"), ("k", "к"), ("l", "л"), ("m", "м"), ("n", "н"), ("o", "о"),
    ("p", "п"), ("q", "к"), ("r", "р"), ("s", "с"), ("t", "т"), ("u", "у"), ("v", "в"), ("w", "в"), ("x", "кс"),
    ("y", "й"), ("z", "з"),
]
LATIN_SCRIPT_LANGS = {"en", "fr", "de"}


def script_of(text):
    for ch in text:
        if "԰" <= ch <= "֏":
            return "armenian"
        if "Ѐ" <= ch <= "ӿ":
            return "cyrillic"
    return "latin"


def _to_latin_word(word, table, script):
    out = []
    low = word.lower()
    for i, ch in enumerate(low):
        if script == "armenian":
            if ch == "ո" and i + 1 < len(low) and low[i + 1] == "ւ":
                out.append("u")
                continue
            if ch == "ւ":
                if i > 0 and low[i - 1] == "ո":
                    continue
                out.append("v")
                continue
            if ch == "ե" and i == 0:
                out.append("ye")
                continue
            if ch == "ո" and i == 0:
                out.append("vo")
                continue
        out.append(table.get(ch, ch))
    res = "".join(out)
    return res.capitalize() if word[:1].isupper() or word.isupper() else res


def _from_latin_word(word, rules, initial_fixes=None):
    low = unicodedata.normalize("NFC", word.lower())
    out, i = [], 0
    while i < len(low):
        for src, dst in rules:
            if low.startswith(src, i):
                if initial_fixes and i == 0 and src in initial_fixes:
                    dst = initial_fixes[src]
                out.append(dst)
                i += len(src)
                break
        else:
            out.append(low[i])
            i += 1
    res = "".join(out)
    return res[:1].upper() + res[1:] if res else res


def transliterate(text, target_lang):
    """Transliterate a personal name into the target language's script.

    Returns (value, exact) where ``exact`` is False when the conversion is a
    lossy phonetic guess that a human must confirm.
    """
    src_script = script_of(text)
    words = re.split(r"(\s+|-)", text.strip())
    if target_lang in LATIN_SCRIPT_LANGS:
        if src_script == "latin":
            return " ".join(w.capitalize() if w.isupper() else w for w in text.split()), True
        table = HY_TO_LATIN if src_script == "armenian" else RU_TO_LATIN
        return "".join(_to_latin_word(w, table, src_script) if w.strip() and w != "-" else w for w in words), True
    if target_lang == "hy":
        if src_script == "armenian":
            return text, True
        latin = text if src_script == "latin" else transliterate(text, "en")[0]
        fixes = {"e": "է", "o": "օ"}
        parts = re.split(r"(\s+|-)", latin)
        return "".join(_from_latin_word(w, LATIN_TO_HY, fixes) if w.strip() and w != "-" else w for w in parts), False
    if target_lang == "ru":
        if src_script == "cyrillic":
            return text, True
        latin = text if src_script == "latin" else transliterate(text, "en")[0]
        parts = re.split(r"(\s+|-)", latin)
        return "".join(_from_latin_word(w, LATIN_TO_RU, {"e": "э"}) if w.strip() and w != "-" else w
                       for w in parts), False
    return text, False


# ------------------------------------------------------------------ controlled vocabularies
SEX = {
    "M": {"en": "Male", "hy": "Արական", "ru": "Мужской", "fr": "Masculin", "de": "Männlich"},
    "F": {"en": "Female", "hy": "Իգական", "ru": "Женский", "fr": "Féminin", "de": "Weiblich"},
    "X": {"en": "Unspecified", "hy": "Չնշված", "ru": "Не указан", "fr": "Non spécifié", "de": "Unbestimmt"},
}
_SEX_INPUT = {
    "m": "M", "male": "M", "м": "M", "муж": "M", "мужской": "M", "ար": "M", "արական": "M", "masculin": "M",
    "männlich": "M", "maennlich": "M", "h": "M",
    "f": "F", "female": "F", "ж": "F", "жен": "F", "женский": "F", "իգ": "F", "իգական": "F", "féminin": "F",
    "feminin": "F", "weiblich": "F", "w": "F",
    "x": "X",
}


def parse_sex(text):
    for tok in re.split(r"[\s/|,.]+", (text or "").lower()):
        if tok in _SEX_INPUT:
            return _SEX_INPUT[tok]
    return None


COUNTRIES = {
    "ARM": {"en": "Armenia", "hy": "Հայաստան", "ru": "Армения", "fr": "Arménie", "de": "Armenien",
            "adj": ["armenian", "армения", "армянин", "հայաստանի հանրապետություն", "հհ", "arménienne", "arménien",
                    "armenisch", "republic of armenia"]},
    "RUS": {"en": "Russian Federation", "hy": "Ռուսաստանի Դաշնություն", "ru": "Российская Федерация",
            "fr": "Fédération de Russie", "de": "Russische Föderation",
            "adj": ["russian", "russia", "россия", "российская", "русский", "russe", "russisch"]},
    "FRA": {"en": "France", "hy": "Ֆրանսիա", "ru": "Франция", "fr": "France", "de": "Frankreich",
            "adj": ["french", "française", "français", "французская", "französisch"]},
    "DEU": {"en": "Germany", "hy": "Գերմանիա", "ru": "Германия", "fr": "Allemagne", "de": "Deutschland",
            "adj": ["german", "deutsch", "deutsche", "allemande", "allemand", "германия"]},
    "USA": {"en": "United States of America", "hy": "Ամերիկայի Միացյալ Նահանգներ", "ru": "Соединённые Штаты Америки",
            "fr": "États-Unis d'Amérique", "de": "Vereinigte Staaten von Amerika",
            "adj": ["american", "united states", "сша", "américaine", "américain", "amerikanisch"]},
    "GBR": {"en": "United Kingdom", "hy": "Միացյալ Թագավորություն", "ru": "Великобритания", "fr": "Royaume-Uni",
            "de": "Vereinigtes Königreich", "adj": ["british", "british citizen", "united kingdom"]},
    "GEO": {"en": "Georgia", "hy": "Վրաստան", "ru": "Грузия", "fr": "Géorgie", "de": "Georgien",
            "adj": ["georgian", "грузия"]},
    "UKR": {"en": "Ukraine", "hy": "Ուկրաինա", "ru": "Украина", "fr": "Ukraine", "de": "Ukraine",
            "adj": ["ukrainian", "украина"]},
    "IRN": {"en": "Iran", "hy": "Իրան", "ru": "Иран", "fr": "Iran", "de": "Iran", "adj": ["iranian"]},
    "IND": {"en": "India", "hy": "Հնդկաստան", "ru": "Индия", "fr": "Inde", "de": "Indien", "adj": ["indian"]},
}


def parse_country(text):
    t = (text or "").strip().lower()
    if not t:
        return None
    for code, names in COUNTRIES.items():
        if t.upper() == code or t == code.lower():
            return code
        candidates = [names[k].lower() for k in ("en", "hy", "ru", "fr", "de")] + names["adj"]
        for c in candidates:
            if t == c or re.search(rf"(?<!\w){re.escape(c)}(?!\w)", t):
                return code
    return None


def format_country(code, lang):
    return COUNTRIES.get(code, {}).get(lang)


AREA_UNITS = {"en": "m²", "fr": "m²", "de": "m²", "ru": "кв. м", "hy": "քմ"}
DECIMAL_COMMA = {"fr", "de", "ru", "hy"}


def parse_area(text):
    m = re.search(r"(\d+(?:[.,]\d+)?)", text or "")
    if not m:
        return None
    return float(m.group(1).replace(",", "."))


def format_area(value, lang):
    s = f"{value:.2f}".rstrip("0").rstrip(".")
    if lang in DECIMAL_COMMA:
        s = s.replace(".", ",")
    return f"{s} {AREA_UNITS.get(lang, 'm²')}"
