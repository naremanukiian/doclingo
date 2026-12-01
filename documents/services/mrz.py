"""ICAO 9303 TD3 (passport) machine readable zone parser with check-digit validation."""
import re
from dataclasses import dataclass, field
from datetime import date

_WEIGHTS = (7, 3, 1)
_DIGIT_FIX = str.maketrans({"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "S": "5", "B": "8", "G": "6"})
_ALPHA_FIX = str.maketrans({"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"})


def _char_value(c):
    if c.isdigit():
        return int(c)
    if c == "<":
        return 0
    return ord(c) - 55  # A=10


def check_digit(s):
    return str(sum(_char_value(c) * _WEIGHTS[i % 3] for i, c in enumerate(s)) % 10)


@dataclass
class MrzResult:
    issuing_state: str
    surname: str
    given_names: str
    document_number: str
    nationality: str
    date_of_birth: date | None
    sex: str
    date_of_expiry: date | None
    checks: dict = field(default_factory=dict)
    format: str = "TD3"
    lines: list = field(default_factory=list)   # the zone as printed, with OCR confusions repaired

    @property
    def valid(self):
        return all(self.checks.values())

    @property
    def score(self):
        return sum(self.checks.values()) / len(self.checks) if self.checks else 0.0


_SWAPS = {"O": "0", "0": "O", "Q": "0", "D": "0", "I": "1", "1": "I", "L": "1", "S": "5", "5": "S", "B": "8",
          "8": "B", "Z": "2", "2": "Z", "G": "6", "6": "G"}


def repair(value, cd):
    """Use the check digit to undo OCR glyph confusions in alphanumeric fields (e.g. 'ANO123456' -> 'AN0123456').

    Tries every single and double swap of confusable characters and returns the unique variant whose check digit
    matches, or the input unchanged.
    """
    if not cd.isdigit() or check_digit(value) == cd:
        return value
    spots = [i for i, ch in enumerate(value) if ch in _SWAPS]
    hits = set()
    for i in spots:
        v = value[:i] + _SWAPS[value[i]] + value[i + 1:]
        if check_digit(v) == cd:
            hits.add(v)
    if not hits:
        for a in range(len(spots)):
            for b in range(a + 1, len(spots)):
                i, j = spots[a], spots[b]
                v = list(value)
                v[i], v[j] = _SWAPS[v[i]], _SWAPS[v[j]]
                v = "".join(v)
                if check_digit(v) == cd:
                    hits.add(v)
    return hits.pop() if len(hits) == 1 else value


def _yymmdd(s, future=False):
    try:
        yy, mm, dd = int(s[:2]), int(s[2:4]), int(s[4:6])
    except ValueError:
        return None
    today = date.today()
    century = 2000 if (future or yy <= today.year % 100) else 1900
    if future and yy < 50:
        century = 2000
    try:
        return date(century + yy, mm, dd)
    except ValueError:
        return None


def _normalise(line):
    line = re.sub(r"[^A-Z0-9<]", "", line.upper().replace(" ", ""))
    return (line + "<" * 44)[:44]


def find_td3_lines(candidates):
    """Pick the two consecutive candidate lines that look like a TD3 MRZ."""
    cands = [re.sub(r"\s", "", c.upper()) for c in candidates if c]
    for i, line in enumerate(cands):
        if line.startswith("P") and "<<" in line and i + 1 < len(cands):
            return cands[i], cands[i + 1]
    long = [c for c in cands if len(c) >= 40]
    if len(long) >= 2:
        return long[-2], long[-1]
    return None


def parse_td3(line1, line2):
    l1, l2 = _normalise(line1), _normalise(line2)
    issuing = l1[2:5].replace("<", "").translate(_ALPHA_FIX)
    names = l1[5:44]
    surname, _, given = names.partition("<<")
    surname = surname.replace("<", " ").strip().translate(_ALPHA_FIX)
    given = re.sub(r"<+", " ", given).strip().translate(_ALPHA_FIX)

    docnum, docnum_cd = l2[0:9], l2[9].translate(_DIGIT_FIX)
    docnum = repair(docnum, docnum_cd)
    l2 = docnum + l2[9:]
    nationality = l2[10:13].replace("<", "").translate(_ALPHA_FIX)
    dob, dob_cd = l2[13:19].translate(_DIGIT_FIX), l2[19].translate(_DIGIT_FIX)
    sex = l2[20].replace("<", "X")
    exp, exp_cd = l2[21:27].translate(_DIGIT_FIX), l2[27].translate(_DIGIT_FIX)
    optional, opt_cd = l2[28:42], l2[42].translate(_DIGIT_FIX)
    final_cd = l2[43].translate(_DIGIT_FIX)

    composite = docnum + docnum_cd + dob + dob_cd + exp + exp_cd + optional + opt_cd
    td3_lines = [l1, l2[:13] + dob + dob_cd + l2[20] + exp + exp_cd + l2[28:]]
    checks = {
        "document_number": check_digit(docnum) == docnum_cd,
        "date_of_birth": check_digit(dob) == dob_cd,
        "date_of_expiry": check_digit(exp) == exp_cd,
        "composite": check_digit(composite) == final_cd,
    }
    return MrzResult(
        issuing_state=issuing,
        surname=surname,
        given_names=given,
        document_number=docnum.replace("<", ""),
        nationality=nationality,
        date_of_birth=_yymmdd(dob),
        sex=sex if sex in "MFX" else "X",
        date_of_expiry=_yymmdd(exp, future=True),
        checks=checks,
        lines=td3_lines,
    )


def build_td3(surname, given_names, docnum, issuing, nationality, dob: date, sex, expiry: date, optional=""):
    """Generate a valid TD3 MRZ (used for synthetic test documents)."""
    name = (surname.upper().replace(" ", "<") + "<<" + given_names.upper().replace(" ", "<"))
    l1 = ("P<" + issuing + name + "<" * 44)[:44]
    dn = (docnum + "<" * 9)[:9]
    opt = (optional + "<" * 14)[:14]
    b, e = dob.strftime("%y%m%d"), expiry.strftime("%y%m%d")
    body = dn + check_digit(dn) + nationality + b + check_digit(b) + sex + e + check_digit(e) + opt + check_digit(opt)
    comp = dn + check_digit(dn) + b + check_digit(b) + e + check_digit(e) + opt + check_digit(opt)
    return l1, body + check_digit(comp)


# ------------------------------------------------------------------ TD1 (ID cards, 3 x 30)
def parse_td1(line1, line2, line3):
    l1, l2, l3 = (re.sub(r"[^A-Z0-9<]", "", x.upper()) for x in (line1, line2, line3))
    l1, l2, l3 = ((x + "<" * 30)[:30] for x in (l1, l2, l3))
    issuing = l1[2:5].replace("<", "").translate(_ALPHA_FIX)
    docnum, docnum_cd, opt1 = l1[5:14], l1[14].translate(_DIGIT_FIX), l1[15:30]
    docnum = repair(docnum, docnum_cd)
    l1 = l1[:5] + docnum + l1[14:]
    dob, dob_cd = l2[0:6].translate(_DIGIT_FIX), l2[6].translate(_DIGIT_FIX)
    sex = l2[7].replace("<", "X")
    exp, exp_cd = l2[8:14].translate(_DIGIT_FIX), l2[14].translate(_DIGIT_FIX)
    nationality = l2[15:18].replace("<", "").translate(_ALPHA_FIX)
    opt2, final_cd = l2[18:29], l2[29].translate(_DIGIT_FIX)
    surname, _, given = l3.partition("<<")
    composite = l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29]
    checks = {
        "document_number": check_digit(docnum) == docnum_cd,
        "date_of_birth": check_digit(dob) == dob_cd,
        "date_of_expiry": check_digit(exp) == exp_cd,
        "composite": check_digit(composite) == final_cd,
    }
    r = MrzResult(issuing_state=issuing, surname=surname.replace("<", " ").strip().translate(_ALPHA_FIX),
                  given_names=re.sub(r"<+", " ", given).strip().translate(_ALPHA_FIX),
                  document_number=docnum.replace("<", ""), nationality=nationality,
                  date_of_birth=_yymmdd(dob), sex=sex if sex in "MFX" else "X",
                  date_of_expiry=_yymmdd(exp, future=True), checks=checks)
    r.format = "TD1"
    r.lines = [l1, dob + dob_cd + l2[7] + exp + exp_cd + l2[15:], l3]
    return r


def build_td1(surname, given_names, docnum, issuing, nationality, dob: date, sex, expiry: date, optional=""):
    dn = (docnum + "<" * 9)[:9]
    l1 = ("I<" + issuing + dn + check_digit(dn) + optional + "<" * 30)[:30]
    b, e = dob.strftime("%y%m%d"), expiry.strftime("%y%m%d")
    l2 = (b + check_digit(b) + sex + e + check_digit(e) + nationality + "<" * 11)[:29]
    comp = l1[5:30] + l2[0:7] + l2[8:15] + l2[18:29]
    l2 += check_digit(comp)
    l3 = (surname.upper().replace(" ", "<") + "<<" + given_names.upper().replace(" ", "<") + "<" * 30)[:30]
    return l1, l2, l3


def detect(candidates):
    """Find and parse a TD3 (passport) or TD1 (ID card) MRZ among OCR candidate lines."""
    cands = [re.sub(r"\s", "", c.upper()) for c in candidates if c]
    for i, line in enumerate(cands):
        if re.match(r"[IAC][A-Z<][A-Z<]{3}", line) and i + 2 < len(cands) and len(line) <= 34:
            r = parse_td1(cands[i], cands[i + 1], cands[i + 2])
            if r.score >= 0.5:
                return r
    pair = find_td3_lines(cands)
    if pair:
        r = parse_td3(*pair)
        r.format = "TD3"
        return r
    return None
