"""Translation memory: every human correction and every certified translation becomes reusable.

Lookup order inside the pipeline is: rule-based kinds (names, dates, ids…) -> exact TM -> legal glossary ->
fuzzy TM (flagged) -> machine translation. So the system gets more accurate with every certified job.
"""
import re

from django.db.models import F
from rapidfuzz import fuzz, process

TM_KINDS = {"text", "place", "country"}
FUZZY_CUTOFF = 90


def normalize(text):
    t = re.sub(r"\s+", " ", (text or "").strip().lower())
    return t.strip(" .,:;")[:500]


def remember(source_lang, target_lang, scope, source, target, user=None):
    from ..models import TranslationMemory
    key = normalize(source)
    if not key or not target.strip():
        return None
    obj, _ = TranslationMemory.objects.update_or_create(
        source_lang=source_lang, target_lang=target_lang, scope=scope, source_key=key,
        defaults={"source_text": source.strip(), "target_text": target.strip(), "created_by": user})
    return obj


def lookup(source_lang, target_lang, scope, text, fuzzy=True):
    """Return (target_text, method, needs_review) or None."""
    from ..models import TranslationMemory
    key = normalize(text)
    if not key:
        return None
    qs = TranslationMemory.objects.filter(source_lang=source_lang, target_lang=target_lang, scope=scope)
    hit = qs.filter(source_key=key).first()
    if hit:
        TranslationMemory.objects.filter(pk=hit.pk).update(uses=F("uses") + 1)
        return hit.target_text, "tm", False
    if not fuzzy or len(key) < 8:
        return None
    lo, hi = int(len(key) * 0.8), int(len(key) * 1.25) + 1
    cands = {tm.source_key: tm for tm in qs.only("source_key", "target_text", "pk")[:5000]
             if lo <= len(tm.source_key) <= hi}
    if not cands:
        return None
    best = process.extractOne(key, list(cands), scorer=fuzz.ratio, score_cutoff=FUZZY_CUTOFF)
    if not best:
        return None
    tm = cands[best[0]]
    TranslationMemory.objects.filter(pk=tm.pk).update(uses=F("uses") + 1)
    return tm.target_text, "tm-fuzzy", True


def learn_from_job(job, user=None):
    """Called on certification: persist every reviewed free-text translation."""
    n = 0
    for f in job.fields.all():
        if f.kind in TM_KINDS and f.value_source and f.value_target and (
                f.edited or normalize(f.value_source) != normalize(f.value_target)):
            remember(job.source_lang, job.target_lang, f.kind, f.value_source, f.value_target, user)
            n += 1
    for b in job.blocks.all():
        if b.translation_method != "verbatim" and b.target_text and (
                b.edited or normalize(b.source_text) != normalize(b.target_text)):
            remember(job.source_lang, job.target_lang, "text", b.source_text, b.target_text, user)
            n += 1
    return n
