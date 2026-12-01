"""Write locale/translations_<lang>.py into the .po catalogs and report gaps.

    python manage.py makemessages -l hy -l ru --no-obsolete && python locale/fill_po.py && python manage.py compilemessages
"""
import re
import runpy
import sys
from pathlib import Path

import polib

HERE = Path(__file__).parent
PH = re.compile(r"%\([a-z]+\)[sd]|%[sd]|%%")
bad = 0
for lang in ("hy", "ru"):
    table = runpy.run_path(str(HERE / f"translations_{lang}.py"))["T"]
    po = polib.pofile(str(HERE / lang / "LC_MESSAGES" / "django.po"))
    po.metadata["Language"] = lang
    po.metadata["Content-Type"] = "text/plain; charset=UTF-8"
    n_forms = int(re.search(r"nplurals=(\d)", po.metadata.get("Plural-Forms", "nplurals=2")).group(1))
    missing = []
    for e in po:
        tr = table.get(e.msgid)
        if tr is None:
            missing.append(e.msgid)
            continue
        e.flags = [f for f in e.flags if f != "fuzzy"]
        if e.msgid_plural:
            forms = list(tr) if isinstance(tr, tuple) else [tr]
            forms += [forms[-1]] * (n_forms - len(forms))
            e.msgstr_plural = {i: f for i, f in enumerate(forms[:n_forms])}
            check = forms
        else:
            e.msgstr = tr
            check = [tr]
        for f in check:
            if sorted(PH.findall(f)) != sorted(PH.findall(e.msgid)):
                print(f"[{lang}] placeholder mismatch: {e.msgid!r} -> {f!r}")
                bad += 1
    po.save()
    print(f"{lang}: {len(po) - len(missing)}/{len(po)} translated")
    for m in missing:
        print(f"   missing: {m}")
    bad += len(missing)
sys.exit(1 if bad else 0)
