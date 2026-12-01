import hashlib
import json
import os
import time
from datetime import timedelta
from functools import wraps

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Avg, Count, Q
from django.http import Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .forms import ALLOWED_EXT, MAX_BYTES, UploadForm
from .models import (ApiToken, JobStatus, ReviewEvent, TERMINAL_STATUSES, TranslationJob, TranslationMemory,
                     verify_chain)
from .services import memory, pipeline, rendering, workflow
from .services.taxonomy import SCHEMAS, get_schema
from .services.workflow import TransitionError


def _create_job(data, upload, user=None):
    with transaction.atomic():
        job = TranslationJob(
            original_filename=os.path.basename(upload.name)[:255],
            source_lang=data["source_lang"], target_lang=data["target_lang"],
            requested_type=data.get("requested_type") or "auto",
            client_reference=data.get("client_reference", ""),
            priority=data.get("priority") or "standard",
            submitted_by=user if user and user.is_authenticated else None,
        )
        upload.seek(0)
        h = hashlib.sha256()
        for chunk in upload.chunks():
            h.update(chunk)
        job.file_sha256 = h.hexdigest()
        upload.seek(0)
        job.original.save(job.original_filename, upload, save=False)
        job.save()
        job.log("submitted", actor=job.submitted_by, to_status=JobStatus.QUEUED,
                note=f"{job.source_lang}→{job.target_lang}, type={job.requested_type}, priority={job.priority}",
                payload={"file_sha256": job.file_sha256})
        pipeline.enqueue(job)
    job.refresh_from_db()
    return job


def _visible_jobs(user):
    qs = TranslationJob.objects.select_related("translator", "notary", "submitted_by")
    return qs if workflow.is_reviewer(user) else qs.filter(submitted_by=user)


def _get_job(request, pk):
    job = get_object_or_404(TranslationJob.objects.select_related("translator", "notary", "signing_key"), pk=pk)
    if not workflow.can_view(request.user, job):
        raise Http404  # don't reveal that the job exists
    return job


def reviewer_required(view):
    @wraps(view)
    @login_required
    def wrapper(request, *a, **kw):
        if not workflow.is_reviewer(request.user):
            raise PermissionDenied
        return view(request, *a, **kw)
    return wrapper


# ------------------------------------------------------------------ auth
def signup(request):
    if request.method == "POST":
        form = UserCreationForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect("index")
    else:
        form = UserCreationForm()
    return render(request, "documents/signup.html", {"form": form})


# ------------------------------------------------------------------ pages
@login_required
def index(request):
    """Clients: their translations. Reviewers land on the review queue (the full list is at ?view=all)."""
    reviewer = workflow.is_reviewer(request.user)
    if reviewer and request.GET.get("view") != "all":
        return redirect("review_queue")
    jobs = _visible_jobs(request.user)
    q = request.GET.get("q", "").strip()
    if q:
        jobs = jobs.filter(Q(original_filename__icontains=q) | Q(client_reference__icontains=q)
                           | Q(certificate_number__icontains=q))
    status = request.GET.get("status", "")
    groups = {"open": [JobStatus.QUEUED, JobStatus.PROCESSING, JobStatus.TRANSLATION_REVIEW,
                       JobStatus.IN_TRANSLATION, JobStatus.NOTARY_REVIEW, JobStatus.IN_NOTARY],
              "ready": [JobStatus.APPROVED], "problem": [JobStatus.FAILED, JobStatus.REJECTED, JobStatus.REVOKED]}
    if status in groups:
        jobs = jobs.filter(status__in=groups[status])
    tabs = [("", _("All")), ("open", _("In progress")), ("ready", _("Ready")), ("problem", _("Needs attention"))]
    return render(request, "documents/index.html", {
        "jobs": jobs[:100], "is_reviewer": reviewer, "q": q, "status_filter": status, "status_tabs": tabs,
        "has_any": _visible_jobs(request.user).exists()})


@login_required
def new_translation(request):
    if request.method == "POST":
        form = UploadForm(request.POST, request.FILES)
        if form.is_valid():
            job = _create_job(form.cleaned_data, form.cleaned_data["file"], request.user)
            messages.success(request, _("Document received. We're reading it now."))
            return redirect("job_detail", pk=job.pk)
    else:
        form = UploadForm(initial={"source_lang": request.GET.get("from", "en"),
                                   "target_lang": request.GET.get("to", "hy")})
    sla = settings.DOCLINGO["SLA_HOURS"]
    now = timezone.localtime()
    ready = {k: now + timedelta(hours=h) for k, h in sla.items()}
    return render(request, "documents/new.html", {
        "form": form, "schemas": SCHEMAS.values(), "sla": sla, "ready": ready,
        "max_bytes": MAX_BYTES, "exts": ",".join(sorted(ALLOWED_EXT))})


def _overlay(page, items):
    out = []
    for it in items:
        bbox = it.get("bbox")
        if not bbox:
            continue
        x0, y0, x1, y1 = bbox
        out.append({**it,
                    "left": round(100 * x0 / page.width, 3), "top": round(100 * y0 / page.height, 3),
                    "width": round(100 * (x1 - x0) / page.width, 3),
                    "height": round(100 * (y1 - y0) / page.height, 3),
                    "fs": round(115 * (y1 - y0) / page.width, 3)})
    return out


CLIENT_STATUS = {
    JobStatus.QUEUED: (gettext_lazy("We're reading your document"), gettext_lazy("This usually takes under a minute. You can leave this page; "
                                                            "the status updates by itself.")),
    JobStatus.PROCESSING: (gettext_lazy("We're reading your document"), gettext_lazy("This usually takes under a minute. You can leave this "
                                                                "page; the status updates by itself.")),
    JobStatus.TRANSLATION_REVIEW: (gettext_lazy("Waiting for a sworn translator"), gettext_lazy("The machine translation is done. A sworn "
                                                                          "translator will check every line.")),
    JobStatus.IN_TRANSLATION: (gettext_lazy("A sworn translator is checking it"), gettext_lazy("They compare every line with your original "
                                                                         "and correct names, dates and terms.")),
    JobStatus.NOTARY_REVIEW: (gettext_lazy("Waiting for a notary"), gettext_lazy("The translator has finished. A notary will compare the "
                                                           "translation with the original and certify it.")),
    JobStatus.IN_NOTARY: (gettext_lazy("A notary is certifying it"), gettext_lazy("Once signed, you can download the certified "
                                                            "translation here.")),
    JobStatus.APPROVED: (gettext_lazy("Your certified translation is ready"), gettext_lazy("Print it or send the PDF. Anyone can confirm "
                                                                     "it's genuine by scanning the QR code on it.")),
    JobStatus.REJECTED: (gettext_lazy("This document can't be certified"), ""),
    JobStatus.REVOKED: (gettext_lazy("This certificate was revoked"), ""),
    JobStatus.FAILED: (gettext_lazy("We couldn't read this file"), gettext_lazy("Upload a sharper scan or a photo taken in good light, "
                                                          "with the whole page in the frame.")),
}


def _reading_items(job, fields, blocks):
    """Fields and free text in the order they appear on the original (for the review list)."""
    items = [{"kind": "field", "obj": f, "id": f"field-{f.id}", "page": f.page,
              "key": (f.page, f.bbox[1] if f.bbox else 1e9, f.bbox[0] if f.bbox else 0)} for f in fields]
    items += [{"kind": "block", "obj": b, "id": f"block-{b.id}", "page": b.page,
               "key": (b.page, b.bbox[1] if b.bbox else 1e9, b.bbox[0] if b.bbox else 0)} for b in blocks]
    return sorted(items, key=lambda i: i["key"])


@login_required
def job_detail(request, pk):
    job = _get_job(request, pk)
    reviewer = workflow.is_reviewer(request.user)
    fields = list(job.fields.all())
    blocks = list(job.blocks.all())
    pages = []
    for page in job.pages.all():
        items = [{"id": f"field-{f.id}", "text": f.value_target, "label": f.label_target, "bbox": f.bbox,
                  "flagged": f.flagged, "kind": "field"} for f in fields if f.page == page.number]
        items += [{"id": f"block-{b.id}", "text": b.target_text, "label": "", "bbox": b.bbox,
                   "flagged": b.flagged, "kind": "block", "multi": b.line_count > 1} for b in blocks
                  if b.page == page.number]
        pages.append({"page": page, "items": _overlay(page, items)})
    actions = workflow.available_actions(request.user, job)
    title, explain = CLIENT_STATUS.get(job.status, ("", ""))
    reason = ""
    if job.status in (JobStatus.REJECTED, JobStatus.REVOKED):
        ev = job.events.filter(action__in=["reject", "revoke"]).order_by("-seq").first()
        reason = ev.note if ev else ""
    ctx = {
        "job": job, "schema": get_schema(job.document_type), "pages": pages, "is_reviewer": reviewer,
        "target_title": get_schema(job.document_type).titles.get(job.target_lang, ""),
        "status_title": title, "status_explain": explain, "status_reason": reason,
        "verify_url": rendering.verify_url(job) if job.certificate_number else "",
        "just_certified": bool(job.certified_at and job.status == JobStatus.APPROVED
                               and (timezone.now() - job.certified_at).total_seconds() < 45),
        "has_output": not job.is_processing and job.status != JobStatus.FAILED and bool(pages),
        "events": job.events.all(),
    }
    if not reviewer:
        return render(request, "documents/detail_client.html", ctx)

    chain_ok, chain_bad = verify_chain(job)
    primary = {"claim_translation", "submit_to_notary", "claim_notary", "approve"}
    dialogs = {"reject", "request_changes", "revoke"}
    ctx.update({
        "items": _reading_items(job, fields, blocks), "fields": fields, "blocks": blocks,
        "can_edit": workflow.can_edit(request.user, job),
        "primary_actions": [(n, a) for n, a in actions if n in primary],
        "secondary_actions": [(n, a) for n, a in actions if n not in primary and n not in dialogs],
        "dialog_actions": [(n, a) for n, a in actions if n in dialogs],
        "gate": workflow.gate_problems(job) if job.is_editable else [],
        "chain_ok": chain_ok, "chain_bad": chain_bad,
        "flag_count": job.flagged_count,
        "checked_pct": round(100 * (1 - job.flagged_count / max(1, len(fields) + len(blocks)))),
        "default_tab": "final" if job.status in (JobStatus.IN_NOTARY, JobStatus.NOTARY_REVIEW, JobStatus.APPROVED,
                                                 JobStatus.REVOKED) else "check",
    })
    return render(request, "documents/detail.html", ctx)


@login_required
def page_image(request, pk, number):
    job = _get_job(request, pk)
    page = get_object_or_404(job.pages, number=number)
    if not page.image:
        raise Http404
    with page.image.open("rb") as fh:
        resp = HttpResponse(fh.read(), content_type="image/png")
    resp["Cache-Control"] = "private, max-age=300"
    return resp


def _status_dict(job):
    return {"status": job.status, "label": job.get_status_display(), "stage": job.stage, "progress": job.progress,
            "processing": job.is_processing, "updated": job.updated_at.isoformat()}


@login_required
@require_GET
def job_status(request, pk):
    return JsonResponse(_status_dict(_get_job(request, pk)))


@login_required
@require_GET
def job_stream(request, pk):
    """Server-Sent Events: pushes progress and every new audit event in real time."""
    job = _get_job(request, pk)
    last_seq = int(request.GET.get("after", 0))

    def stream():
        nonlocal last_seq
        sent_status, deadline = None, time.monotonic() + 300
        yield "retry: 2000\n\n"
        while time.monotonic() < deadline:
            current = TranslationJob.objects.get(pk=job.pk)
            st = _status_dict(current)
            if st != sent_status:
                sent_status = st
                yield f"event: status\ndata: {json.dumps(st)}\n\n"
            for ev in ReviewEvent.objects.filter(job=job, seq__gt=last_seq).order_by("seq"):
                last_seq = ev.seq
                yield ("event: audit\ndata: " + json.dumps({"seq": ev.seq, "action": ev.action, "actor": ev.actor_label,
                                                            "to": ev.to_status, "at": ev.created_at.isoformat()})
                       + "\n\n")
            yield ": keep-alive\n\n"
            time.sleep(1)

    resp = StreamingHttpResponse(stream(), content_type="text/event-stream")
    resp["Cache-Control"] = "no-cache"
    resp["X-Accel-Buffering"] = "no"
    return resp


@login_required
@require_POST
def job_edit(request, pk):
    job = _get_job(request, pk)
    if not workflow.can_edit(request.user, job):
        raise PermissionDenied("Claim the job before editing it")
    changes = []
    with transaction.atomic():
        for f in job.fields.all():
            new = request.POST.get(f"field-{f.id}")
            verified = request.POST.get(f"verify-field-{f.id}") == "on"
            if new is not None and new.strip() != f.value_target:
                changes.append({"field": f.key, "before": f.value_target, "after": new.strip()})
                f.value_target, f.edited, f.flagged, f.flag_reason = new.strip(), True, False, ""
                f.save()
                if f.kind in memory.TM_KINDS:
                    memory.remember(job.source_lang, job.target_lang, f.kind, f.value_source, f.value_target,
                                    request.user)
            elif verified and f.flagged:
                changes.append({"field": f.key, "verified": True})
                f.flagged, f.flag_reason = False, ""
                f.save()
        for b in job.blocks.all():
            new = request.POST.get(f"block-{b.id}")
            verified = request.POST.get(f"verify-block-{b.id}") == "on"
            if new is not None and new.strip() != b.target_text:
                changes.append({"block": b.id, "before": b.target_text, "after": new.strip()})
                b.target_text, b.edited, b.flagged = new.strip(), True, False
                b.save()
                memory.remember(job.source_lang, job.target_lang, "text", b.source_text, b.target_text, request.user)
            elif verified and b.flagged:
                changes.append({"block": b.id, "verified": True})
                b.flagged = False
                b.save()
        if changes:
            job.log("edited", actor=request.user, note=f"{len(changes)} change(s)", payload={"changes": changes})
            job.save(update_fields=["updated_at"])
    if request.headers.get("X-Requested-With") == "fetch":
        return JsonResponse(_review_state(job, saved=len(changes)))
    messages.success(request, f"Saved {len(changes)} change(s)." if changes else "No changes.")
    return redirect("job_detail", pk=pk)


def _review_state(job, **extra):
    items = {f"field-{f.id}": {"text": f.value_target, "flagged": f.flagged, "edited": f.edited}
             for f in job.fields.all()}
    items.update({f"block-{b.id}": {"text": b.target_text, "flagged": b.flagged, "edited": b.edited}
                  for b in job.blocks.all()})
    return {"flagged_count": job.flagged_count, "gate": workflow.gate_problems(job), "items": items, **extra}


@login_required
@require_POST
def job_retranslate(request, pk):
    """Ask the machine-translation engines again for one line (not saved until the reviewer accepts it)."""
    from .services.translators import _case_for_engine, _restore_case, get_translator
    job = _get_job(request, pk)
    if not workflow.can_edit(request.user, job):
        raise PermissionDenied("Claim the job before editing it")
    ref = request.POST.get("item", "")
    kind, _, ident = ref.partition("-")
    if kind == "field":
        obj = get_object_or_404(job.fields, pk=ident)
        if obj.kind not in ("text", "place", "country"):
            return JsonResponse({"error": "Names, dates and numbers follow fixed rules and are not machine-translated."},
                                status=400)
        source = obj.value_source
    elif kind == "block":
        obj = get_object_or_404(job.blocks, pk=ident)
        source = obj.source_text
    else:
        return JsonResponse({"error": "unknown item"}, status=400)
    translator = get_translator()
    try:
        res = _restore_case(source, translator.engine.translate_batch(
            [_case_for_engine(source)], job.source_lang, job.target_lang)[0])
    except Exception as exc:
        return JsonResponse({"error": f"No translation engine answered: {exc}"[:300]}, status=502)
    return JsonResponse({"text": res.text, "method": res.method, "engine": translator.name})


@login_required
@require_POST
def job_transition(request, pk):
    job = _get_job(request, pk)
    action = request.POST.get("action", "")
    try:
        job = workflow.perform(job, action, request.user, request.POST.get("note", ""))
    except TransitionError as exc:
        messages.error(request, str(exc))
        return redirect("job_detail", pk=pk)
    messages.success(request, str(TRANSITION_DONE.get(action, job.get_status_display())))
    if action in ("submit_to_notary", "release_translation", "release_notary"):
        return redirect("review_queue")      # nothing left to do on this document: go to the next one
    return redirect("job_detail", pk=pk)


TRANSITION_DONE = {
    "claim_translation": gettext_lazy("It's yours. Check the highlighted items, then send it to a notary."),
    "release_translation": gettext_lazy("Released. Another translator can pick it up."),
    "submit_to_notary": gettext_lazy("Sent to a notary. Thank you!"),
    "claim_notary": gettext_lazy("It's yours. Compare the final document with the original, then certify it."),
    "release_notary": gettext_lazy("Released. Another notary can pick it up."),
    "request_changes": gettext_lazy("Returned to the translator with your note."),
    "approve": gettext_lazy("Certified and signed. The client can download it now."),
    "reject": gettext_lazy("Rejected. The client can see your reason."),
    "reprocess": gettext_lazy("Reading the document again."),
    "revoke": gettext_lazy("Certificate revoked. The verification page now shows it as revoked."),
}


@reviewer_required
def review_queue(request):
    jobs = TranslationJob.objects.select_related("translator", "notary")
    now = timezone.now()
    open_jobs = jobs.exclude(status__in=TERMINAL_STATUSES)
    stats = {
        "open": open_jobs.count(),
        "overdue": open_jobs.filter(due_at__lt=now).count(),
        "certified_7d": jobs.filter(status=JobStatus.APPROVED, certified_at__gte=now - timedelta(days=7)).count(),
        "avg_ocr": jobs.exclude(ocr_confidence=None).aggregate(v=Avg("ocr_confidence"))["v"],
        "tm_entries": TranslationMemory.objects.count(),
    }
    order = ("due_at",)
    return render(request, "documents/queue.html", {
        "stats": stats,
        "is_translator": workflow.has_role(request.user, "translator"),
        "is_notary": workflow.has_role(request.user, "notary"),
        "awaiting_translation": jobs.filter(status=JobStatus.TRANSLATION_REVIEW).order_by(*order),
        "my_translation": jobs.filter(status=JobStatus.IN_TRANSLATION, translator=request.user),
        "in_translation": jobs.filter(status=JobStatus.IN_TRANSLATION).order_by(*order),
        "in_notary": jobs.filter(status=JobStatus.IN_NOTARY).order_by(*order),
        "awaiting_notary": jobs.filter(status=JobStatus.NOTARY_REVIEW).order_by(*order),
        "my_notary": jobs.filter(status=JobStatus.IN_NOTARY, notary=request.user),
        "overdue": open_jobs.filter(due_at__lt=now).order_by(*order),
        "processing": jobs.filter(status__in=[JobStatus.QUEUED, JobStatus.PROCESSING, JobStatus.FAILED]),
        "certified": jobs.filter(status__in=[JobStatus.APPROVED, JobStatus.REVOKED]).order_by("-certified_at")[:15],
    })


@login_required
@xframe_options_sameorigin
def download(request, pk, fmt):
    job = _get_job(request, pk)
    if job.is_processing or not job.pages.exists():
        return HttpResponse("Not ready yet", status=409)
    from .services import docx_out, pdf
    from .services.document import slug_filename
    stem = slug_filename(os.path.splitext(job.original_filename)[0])
    suffix = job.certificate_number or "draft"
    if fmt == "pdf":
        resp = HttpResponse(pdf.render(job), content_type="application/pdf")
    elif fmt == "docx":
        resp = HttpResponse(docx_out.render(job),
                            content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    elif fmt == "review":
        resp = HttpResponse(rendering.render_review_pdf(job), content_type="application/pdf")
        fmt, suffix = "pdf", "side-by-side"
    elif fmt == "json":
        resp = JsonResponse(rendering.job_to_dict(job, request), json_dumps_params={"ensure_ascii": False, "indent": 2})
    else:
        raise Http404
    inline = request.GET.get("inline") == "1"
    disposition = "inline" if inline else "attachment"
    resp["Content-Disposition"] = f'{disposition}; filename="{stem}-{job.target_lang}-{suffix}.{fmt}"'
    if not inline:
        job.log("downloaded", actor=request.user, payload={"format": fmt})
    return resp


# ------------------------------------------------------------------ public verification
def _verification(job):
    ok, checks = workflow.verify_certificate(job)
    return {
        "valid": ok, "checks": checks, "certificate_number": job.certificate_number, "status": job.status,
        "document_type": get_schema(job.document_type).titles["en"], "document_title_local": job.document_title,
        "source_lang": job.source_lang,
        "target_lang": job.target_lang, "certified_at": job.certified_at.isoformat() if job.certified_at else None,
        "notary": json.loads(job.certificate_payload).get("notary") if job.certificate_payload else None,
        "notary_key": job.signing_key.fingerprint if job.signing_key else None,
        "public_key": job.signing_key.public_key if job.signing_key else None,
        "content_hash": job.content_hash, "file_sha256": job.file_sha256,
        "signed_payload": job.certificate_payload, "signature": job.signature,
        "revoked_at": job.revoked_at.isoformat() if job.revoked_at else None,
        "revocation_reason": job.revocation_reason,
    }


CHECK_LABELS = {"signature": gettext_lazy("Notary signature is genuine"),
                "content_unchanged": gettext_lazy("Certified text unchanged"),
                "source_file_unchanged": gettext_lazy("Original file unchanged"),
                "audit_chain_intact": gettext_lazy("History intact"), "not_revoked": gettext_lazy("Not revoked")}


def verify(request, number=None):
    number = (number or request.GET.get("number", "")).strip().upper()
    ctx = {"number": number}
    if number:
        job = TranslationJob.objects.filter(certificate_number=number).select_related("signing_key").first()
        if job is None:
            ctx["not_found"] = True
        else:
            ctx["v"] = _verification(job)
            ctx["v"]["check_rows"] = [(CHECK_LABELS.get(k, k), ok) for k, ok in ctx["v"]["checks"].items()]
            ctx["v"]["document_type"] = ctx["v"].pop("document_title_local", ctx["v"]["document_type"])
            if request.method == "POST" and request.FILES.get("file"):
                h = hashlib.sha256()
                for chunk in request.FILES["file"].chunks():
                    h.update(chunk)
                ctx["file_match"] = h.hexdigest() == job.file_sha256
    return render(request, "documents/verify.html", ctx)


def api_verify(request, number):
    job = get_object_or_404(TranslationJob.objects.select_related("signing_key"), certificate_number=number.upper())
    return JsonResponse(_verification(job), json_dumps_params={"ensure_ascii": False})


# ------------------------------------------------------------------ metrics
@reviewer_required
def metrics(request):
    """Prometheus exposition format."""
    lines = ["# HELP doclingo_jobs Jobs by status", "# TYPE doclingo_jobs gauge"]
    counts = dict(TranslationJob.objects.values_list("status").annotate(n=Count("pk")))
    for st in JobStatus.values:
        lines.append(f'doclingo_jobs{{status="{st}"}} {counts.get(st, 0)}')
    now = timezone.now()
    overdue = TranslationJob.objects.exclude(status__in=TERMINAL_STATUSES).filter(due_at__lt=now).count()
    lines += ["# TYPE doclingo_jobs_overdue gauge", f"doclingo_jobs_overdue {overdue}",
              "# TYPE doclingo_translation_memory_entries gauge",
              f"doclingo_translation_memory_entries {TranslationMemory.objects.count()}"]
    totals = [j.metrics.get("timings_ms", {}).get("total") for j in
              TranslationJob.objects.exclude(metrics={}).only("metrics")[:500]]
    totals = [t for t in totals if t]
    if totals:
        lines += ["# TYPE doclingo_pipeline_ms_avg gauge", f"doclingo_pipeline_ms_avg {sum(totals) / len(totals):.0f}"]
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain; version=0.0.4")


# ------------------------------------------------------------------ JSON API
def _api_user(request):
    if request.user.is_authenticated:
        return request.user
    auth = request.headers.get("Authorization", "")
    if auth.startswith("Token "):
        return ApiToken.authenticate(auth[6:].strip())
    return None


def api_auth(view):
    @wraps(view)
    def wrapper(request, *a, **kw):
        user = _api_user(request)
        if user is None:
            return JsonResponse({"error": "authentication required (Authorization: Token <key>)"}, status=401)
        request.user = user
        return view(request, *a, **kw)
    return wrapper


@csrf_exempt
@api_auth
def api_jobs(request):
    if request.method == "GET":
        return JsonResponse({"jobs": [
            {"id": str(j.id), "status": j.status, "document_type": j.document_type, "file": j.original_filename,
             "priority": j.priority, "certificate_number": j.certificate_number, "created_at": j.created_at.isoformat()}
            for j in _visible_jobs(request.user)[:200]]})
    if request.method != "POST":
        return JsonResponse({"error": "method not allowed"}, status=405)
    form = UploadForm(request.POST, request.FILES)
    if not form.is_valid():
        return JsonResponse({"errors": json.loads(form.errors.as_json())}, status=400)
    job = _create_job(form.cleaned_data, form.cleaned_data["file"], request.user)
    return JsonResponse(rendering.job_to_dict(job, request), status=202)


@csrf_exempt
@api_auth
def api_job(request, pk):
    job = get_object_or_404(TranslationJob, pk=pk)
    if not workflow.can_view(request.user, job):
        return JsonResponse({"error": "not found"}, status=404)
    return JsonResponse(rendering.job_to_dict(job, request), json_dumps_params={"ensure_ascii": False})


@csrf_exempt
@api_auth
def api_job_action(request, pk):
    if request.method != "POST":
        return JsonResponse({"error": "method not allowed"}, status=405)
    job = get_object_or_404(TranslationJob, pk=pk)
    if not workflow.can_view(request.user, job):
        return JsonResponse({"error": "not found"}, status=404)
    try:
        body = json.loads(request.body or b"{}")
    except json.JSONDecodeError:
        return JsonResponse({"error": "invalid JSON"}, status=400)
    try:
        job = workflow.perform(job, body.get("action", ""), request.user, body.get("note", ""))
    except TransitionError as exc:
        return JsonResponse({"error": str(exc)}, status=409)
    return JsonResponse(rendering.job_to_dict(job, request))


def api_taxonomy(request):
    return JsonResponse({"document_types": [s.as_dict() for s in SCHEMAS.values()]},
                        json_dumps_params={"ensure_ascii": False})


def healthz(request):
    from django.db import connection
    try:
        connection.ensure_connection()
        db = "ok"
    except Exception as exc:  # pragma: no cover
        db = str(exc)
    queued = TranslationJob.objects.filter(status=JobStatus.QUEUED).count() if db == "ok" else None
    return JsonResponse({"status": "ok" if db == "ok" else "degraded", "db": db, "queued": queued,
                         "translator": settings.DOCLINGO["TRANSLATOR"]}, status=200 if db == "ok" else 503)
