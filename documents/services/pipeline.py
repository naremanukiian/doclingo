"""Asynchronous processing pipeline: vision clean-up -> OCR -> classify -> extract -> translate -> review queue.

Jobs live in the database, so the queue survives restarts and any number of ``manage.py run_worker`` processes
(on any number of machines) can share it:

* PostgreSQL / MySQL: ``SELECT ... FOR UPDATE SKIP LOCKED`` — workers never block each other;
* SQLite: a conditional ``UPDATE ... WHERE status='queued'`` — still atomic, just serialised.

Express jobs are claimed before standard ones; jobs whose worker died are re-claimed after ``STALE_AFTER``.
"""
import io
import logging
import os
import re
import socket
import threading
import time
import traceback
from contextlib import contextmanager
from datetime import timedelta

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import close_old_connections, connection, transaction
from django.db.models import Case, F, IntegerField, Q, Value, When
from django.utils import timezone

from ..models import ExtractedField, JobStatus, Page, Priority, TextBlock, TranslationJob
from . import extraction, memory, ocr
from .normalize import (SEX, format_area, format_country, format_date, parse_area, parse_country, parse_date,
                        parse_sex, script_of, transliterate)
from .taxonomy import get_schema
from .translators import apply_glossary_inline, get_translator

logger = logging.getLogger(__name__)
STALE_AFTER = timedelta(minutes=15)


def worker_id():
    return f"{socket.gethostname()}:{os.getpid()}:{threading.get_ident() % 10000}"


# ------------------------------------------------------------------ queue
def enqueue(job, mode=None):
    mode = mode or settings.DOCLINGO["EXECUTION_MODE"]
    if mode == "sync":
        run_job(job.pk)
    elif mode == "thread":
        transaction.on_commit(lambda: threading.Thread(target=_thread_entry, args=(job.pk,), daemon=True).start())
    # "worker": nothing to do, run_worker will pick it up


def _thread_entry(job_id):
    close_old_connections()
    try:
        run_job(job_id)
    finally:
        close_old_connections()


def _claimable():
    stale = timezone.now() - STALE_AFTER
    return TranslationJob.objects.filter(
        Q(status=JobStatus.QUEUED) | Q(status=JobStatus.PROCESSING, locked_at__lt=stale))


def _claim(job_id, wid):
    return _claimable().filter(pk=job_id).update(
        status=JobStatus.PROCESSING, locked_by=wid, locked_at=timezone.now(),
        attempts=F("attempts") + 1, stage="Starting", progress=2, error="") == 1


def claim_next(wid):
    ordered = _claimable().annotate(prio=Case(When(priority=Priority.EXPRESS, then=Value(0)), default=Value(1),
                                              output_field=IntegerField())).order_by("prio", "created_at")
    if connection.features.has_select_for_update_skip_locked:
        with transaction.atomic():
            job = ordered.select_for_update(skip_locked=True, of=("self",)).first()
            if job is None:
                return None
            return job.pk if _claim(job.pk, wid) else None
    for pk in ordered.values_list("pk", flat=True)[:5]:
        if _claim(pk, wid):
            return pk
    return None


def run_job(job_id, wid=None, claimed=False):
    wid = wid or worker_id()
    if not claimed and not _claim(job_id, wid):
        logger.info("Job %s already claimed elsewhere", job_id)
        return None
    job = TranslationJob.objects.get(pk=job_id)
    try:
        process(job)
    except Exception as exc:
        logger.exception("Job %s failed", job_id)
        job.refresh_from_db()
        max_attempts = settings.DOCLINGO["MAX_ATTEMPTS"]
        retry = job.attempts < max_attempts
        to = JobStatus.QUEUED if retry else JobStatus.FAILED
        job.status, job.error, job.locked_by = to, f"{exc}\n\n{traceback.format_exc()[-2000:]}", ""
        job.stage = f"Retrying ({job.attempts}/{max_attempts})" if retry else "Failed"
        job.save()
        job.log("pipeline_error", note=str(exc)[:500], from_status=JobStatus.PROCESSING, to_status=to)
        return job
    return job


class Timer:
    """Records how long each stage takes (shown on the job page and exported as metrics)."""

    def __init__(self, job):
        self.job, self.timings = job, {}

    @contextmanager
    def stage(self, key, label, progress):
        self.job.stage, self.job.progress = label, progress
        TranslationJob.objects.filter(pk=self.job.pk).update(stage=label, progress=progress, locked_at=timezone.now())
        t = time.perf_counter()
        yield
        self.timings[key] = round((time.perf_counter() - t) * 1000)


# ------------------------------------------------------------------ processing
def process(job):
    cfg = settings.DOCLINGO
    timer = Timer(job)
    started = time.perf_counter()
    with timer.stage("render", "Rendering pages", 5):
        if not job.original:
            raise ValueError("Source file has been purged")
        with job.original.open("rb") as fh:
            images = ocr.load_pages(fh, job.original_filename, dpi=cfg["OCR_DPI"])
        if not images:
            raise ValueError("No pages could be read from the upload")
        if len(images) > cfg["MAX_PAGES"]:
            raise ValueError(f"Document has {len(images)} pages; the limit is {cfg['MAX_PAGES']}")

    plural = "s" if len(images) > 1 else ""
    with timer.stage("ocr", f"Straightening and reading {len(images)} page{plural}", 15):
        langs, missing = ocr.tesseract_langs(job.source_lang, cfg["OCR_LANGS"])
        pages = ocr.run_ocr(images, langs=langs, detect_mrz=job.requested_type in ("auto", "passport", "national_id"))

    with timer.stage("classify", "Classifying document", 60):
        if job.requested_type == "auto":
            slug, score, scores = extraction.classify(pages, job.source_lang)
        else:
            slug, score, scores = job.requested_type, 1.0, {}
        schema = get_schema(slug)

    with timer.stage("extract", f"Extracting {schema.titles['en']} fields", 70):
        result = extraction.extract(pages, slug, job.source_lang)

    translator = get_translator()
    with timer.stage("translate", "Translating", 85), transaction.atomic():
        kept = {f.key: f for f in job.fields.filter(edited=True)}
        kept_blocks = {(b.page, b.source_text): b for b in job.blocks.filter(edited=True)}
        for old in job.pages.all():
            old.image.delete(save=False)
        job.pages.all().delete()
        job.fields.all().delete()
        job.blocks.all().delete()

        for p in pages:
            buf = io.BytesIO()
            p.image.save(buf, format="PNG", optimize=True)
            page = Page(job=job, number=p.number, width=p.image.width, height=p.image.height,
                        mean_confidence=round(p.mean_conf, 1), lines=[ln.as_dict() for ln in p.lines],
                        skew_corrected=p.info.get("skew", 0), perspective_corrected=p.info.get("perspective", False))
            page.image.save(f"p{p.number}.png", ContentFile(buf.getvalue()), save=False)
            page.save()

        context = _context(job, result)
        stats = _save_fields(job, schema, result, translator, kept, context)
        stats.update(_save_blocks(job, result, translator, kept_blocks, context))

        confs = [p.mean_conf for p in pages if p.lines]
        job.ocr_confidence = round(sum(confs) / len(confs), 1) if confs else 0
        job.document_type = slug
        job.classification_score = score
        job.translator_backend = translator.name
        job.status = JobStatus.TRANSLATION_REVIEW
        job.stage, job.progress = "Ready for translator review", 100
        job.locked_by = ""
        job.error = ""
        timer.timings["total"] = round((time.perf_counter() - started) * 1000)
        job.metrics = {"timings_ms": timer.timings, "pages": len(pages), **stats,
                       "vision": [p.info for p in pages], "mrz": _clean_mrz(result, pages)}
        job.save()
        note = f"Classified as {slug} (scores: {scores})" if scores else f"Type set by submitter: {slug}"
        if missing:
            note += f". Missing OCR language packs: {', '.join(missing)}"
        job.log("processed", note=note, from_status=JobStatus.PROCESSING, to_status=JobStatus.TRANSLATION_REVIEW,
                payload={"scores": scores, "ocr_langs": langs, "metrics": job.metrics,
                         "mrz_valid": bool(result.mrz and result.mrz.valid),
                         "mrz_format": getattr(result.mrz, "format", None)})
    return job


def _clean_mrz(result, pages):
    """The machine-readable zone as printed, from the character-restricted MRZ read (not the noisy page OCR)."""
    m = result.mrz
    if not m:
        return []
    if m.valid and m.lines:
        return list(m.lines)
    # OCR noise in the filler area comes out as lower-case letters; drop it, then pad with fillers
    raw = [re.sub(r"[^A-Z0-9<]", "", re.sub(r"[a-z]", "", x)) for p in pages for x in p.mrz_lines]
    width = 30 if getattr(m, "format", "TD3") == "TD1" else 44
    lines = [(x + "<" * width)[:width] for x in raw if len(x) >= width // 2 and "<<" in x + "<<" and len(x) <= width + 4]
    return lines[-(3 if width == 30 else 2):]


def _from_memory(job, scope, text):
    """Translation-memory lookup (exact first, then fuzzy)."""
    return memory.lookup(job.source_lang, job.target_lang, scope, text)


def _save_fields(job, schema, result, translator, kept, context=None):
    low = settings.DOCLINGO["LOW_CONFIDENCE"]
    src, tgt = job.source_lang, job.target_lang
    rows = []
    mt_queue = []
    for order, spec in enumerate(schema.fields):
        cand = result.fields.get(spec.key)
        if cand is None:
            continue
        tm = _from_memory(job, spec.kind, cand.value) if spec.kind in memory.TM_KINDS and cand.value else None
        if tm:
            value_t, method, review = tm
            reason = "Fuzzy translation-memory match — confirm" if review else ""
        else:
            value_t, method, review, reason = translate_value(spec.kind, cand.value, src, tgt)
        flags = list(cand.flags)
        if "fuzzy" in cand.method:
            flags.append("Label read approximately — confirm the field")
        if reason:
            flags.append(reason)
        if cand.value and cand.conf < low and cand.method != "mrz":
            flags.append(f"Low OCR confidence ({cand.conf:.0f})")
        row = ExtractedField(
            job=job, key=spec.key, kind=spec.kind, order=order,
            label_source=spec.labels.get(src, spec.labels["en"]), label_target=spec.labels.get(tgt, spec.labels["en"]),
            value_source=cand.value, value_target=value_t or "", machine_value_target=value_t or "",
            method=cand.method, translation_method=method, confidence=round(cand.conf, 1), page=cand.page,
            bbox=cand.bbox, required=spec.required,
        )
        if value_t is None:
            mt_queue.append(row)
        row._flags = flags
        row._review = review
        rows.append(row)

    if mt_queue:
        translated = translator.translate_batch([r.value_source for r in mt_queue], src, tgt, context=context)
        for r, res in zip(mt_queue, translated):
            r.value_target = r.machine_value_target = res.text
            r.translation_method = res.method
            if res.needs_review:
                r._flags.append("Machine translation not available — translate manually"
                                if res.method == "untranslated" else "Check machine translation")

    for r in rows:
        prev = kept.get(r.key)
        if prev:  # keep the reviewer's correction across re-processing
            r.value_target, r.edited = prev.value_target, True
            r._flags = [f for f in r._flags if not f.startswith(("Check", "Machine", "Transliteration"))]
        r.flagged = bool(r._flags) or (r._review and not r.edited)
        r.flag_reason = "; ".join(dict.fromkeys(r._flags))[:300] or ("Needs review" if r.flagged else "")
        r.save()
    return {"fields": len(rows), "fields_flagged": sum(r.flagged for r in rows),
            "fields_from_memory": sum(r.translation_method.startswith("tm") for r in rows)}


def _context(job, result):
    """What the engine is told about the whole document (Claude uses it; simpler engines ignore it)."""
    from .taxonomy import get_schema
    schema = get_schema(result.schema_slug)
    lines = [seg["text"] for seg in extraction.group_paragraphs(result.free_lines)]
    lines += [f"{c.key}: {c.value}" for c in result.fields.values() if c.value]
    return {"document_type": schema.titles["en"].lower(), "other_text": lines}


def _save_blocks(job, result, translator, kept, context=None):
    low = settings.DOCLINGO["LOW_CONFIDENCE"]
    src, tgt = job.source_lang, job.target_lang
    from .translators import TranslationResult
    segments = extraction.group_paragraphs(result.free_lines)
    by_index, to_translate = {}, []
    for i, seg in enumerate(segments):
        if seg["verbatim"] or not any(c.isalpha() for c in seg["text"]):
            seg["verbatim"] = True
            continue
        tm = _from_memory(job, "text", seg["text"])
        if tm:
            by_index[i] = TranslationResult(tm[0], tm[1], needs_review=tm[2])
        else:
            to_translate.append((i, seg))
    translated = translator.translate_batch([seg["text"] for _, seg in to_translate], src, tgt,
                                            context=context) if to_translate else []
    by_index.update({i: res for (i, _), res in zip(to_translate, translated)})
    n_flagged = 0
    for i, seg in enumerate(segments):
        res = by_index.get(i)
        text = seg["text"] if seg["verbatim"] else res.text
        method = "verbatim" if seg["verbatim"] else res.method
        flagged = (not seg["verbatim"] and res.needs_review) or seg["conf"] < low
        prev = kept.get((seg["page"], seg["text"]))
        n_flagged += bool(flagged and not prev)
        TextBlock.objects.create(
            job=job, page=seg["page"], order=seg["order"], source_text=seg["text"],
            target_text=prev.target_text if prev else text, machine_target_text=text,
            translation_method=method, confidence=round(seg["conf"], 1), bbox=seg["bbox"],
            line_count=seg["lines"], flagged=False if prev else flagged, edited=bool(prev),
        )
    return {"blocks": len(segments), "blocks_flagged": n_flagged,
            "blocks_from_memory": sum(r.method.startswith("tm") for r in by_index.values())}


def translate_value(kind, value, src, tgt):
    """Translate a field value according to its semantic kind.

    Returns (text | None, method, needs_review, reason). ``None`` means
    "send to the MT engine".
    """
    if not value:
        return "", "none", True, ""
    if kind == "date":
        d = parse_date(value)
        return (format_date(d, tgt), "date", False, "") if d else (value, "verbatim", True, "Date not parsed")
    if kind == "id":
        return value, "verbatim", False, ""
    if kind == "sex":
        code = parse_sex(value)
        return (SEX[code][tgt], "vocabulary", False, "") if code else (value, "verbatim", True, "")
    if kind == "country":
        code = parse_country(value)
        name = format_country(code, tgt) if code else None
        return (name, "vocabulary", False, "") if name else (None, "", True, "")
    if kind == "area":
        a = parse_area(value)
        return (format_area(a, tgt), "unit", False, "") if a is not None else (value, "verbatim", True, "")
    if kind == "name":
        text, exact = transliterate(value, tgt)
        return text, "transliteration", not exact, "" if exact else "Transliteration is phonetic — confirm spelling"
    if kind == "place":
        return _translate_place(value, src, tgt)
    if not any(c.isalpha() for c in value):
        return value, "verbatim", False, ""
    return None, "", False, ""


def _translate_place(value, src, tgt):
    from . import glossary
    parts = [p.strip() for p in value.split(",")]
    out, unresolved = [], False
    for part in parts:
        hit = glossary.lookup(part, src, tgt)
        if hit:
            out.append(hit)
            continue
        replaced, n = apply_glossary_inline(part, src, tgt)
        if n:
            if tgt not in ("en", "fr", "de"):
                # proper nouns left in the source script are transliterated ("Abovyan" -> "Աբովյան")
                replaced = re.sub(r"[A-Za-z][A-Za-z'\-]*", lambda m: transliterate(m.group(0), tgt)[0], replaced)
            out.append(replaced)
            unresolved = True
            continue
        if script_of(part) != script_of(SEX["M"][tgt]):
            out.append(transliterate(part, tgt)[0])  # proper noun in another script
        else:
            out.append(part)
        unresolved = True
    return ", ".join(out), "glossary" if not unresolved else "glossary+transliteration", unresolved, \
        "Place name partly transliterated — verify" if unresolved else ""
