"""Data model for the translation + legal-review pipeline.

Lifecycle of a ``TranslationJob`` (enforced in ``services/workflow.py``)::

    queued -> processing -> translation_review -> in_translation -> notary_review -> in_notary -> certified
                 |                 ^                    |                                   |          |
                 v                 |                    +--reprocess--> queued              |          v
              failed               +------------------- request_changes -------------------+       revoked
                                   (any review stage) --reject--> rejected

* two different people must touch every certified job (translator, then notary — "four eyes");
* every event is appended to a per-job SHA-256 hash chain, so any later edit of the audit log is detectable;
* certification signs a canonical payload with the notary's Ed25519 key; anyone can verify it at /verify/<no>/.
"""
import hashlib
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models, transaction
from django.utils import timezone
from django.utils.translation import get_language, gettext_lazy as _

from .services.storage import EncryptedFileSystemStorage

LANGUAGES = [
    ("en", _("English")),
    ("hy", _("Armenian")),
    ("ru", _("Russian")),
    ("fr", _("French")),
    ("de", _("German")),
]


class JobStatus(models.TextChoices):
    QUEUED = "queued", _("Queued")
    PROCESSING = "processing", _("Processing")
    TRANSLATION_REVIEW = "translation_review", _("Awaiting translator")
    IN_TRANSLATION = "in_translation", _("Translator reviewing")
    NOTARY_REVIEW = "notary_review", _("Awaiting notary")
    IN_NOTARY = "in_notary", _("Notary reviewing")
    APPROVED = "approved", _("Certified")
    REJECTED = "rejected", _("Rejected")
    REVOKED = "revoked", _("Certificate revoked")
    FAILED = "failed", _("Failed")


class Priority(models.TextChoices):
    STANDARD = "standard", _("Standard (48 h)")
    EXPRESS = "express", _("Express (12 h)")


EDITABLE_STATUSES = {JobStatus.IN_TRANSLATION, JobStatus.IN_NOTARY}
TERMINAL_STATUSES = {JobStatus.APPROVED, JobStatus.REJECTED, JobStatus.REVOKED, JobStatus.FAILED}

encrypted_storage = EncryptedFileSystemStorage()


def upload_path(instance, filename):
    return f"jobs/{instance.id}/original/{filename}"


def page_path(instance, filename):
    return f"jobs/{instance.job_id}/pages/{filename}"


class NotaryKey(models.Model):
    """Ed25519 signing key of a notary. The private half is stored encrypted (use an HSM/KMS in production)."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="signing_key")
    public_key = models.CharField(max_length=64)            # base64 raw 32-byte key
    encrypted_private_key = models.TextField()
    fingerprint = models.CharField(max_length=32, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    active = models.BooleanField(default=True)

    def __str__(self):
        return f"{self.user} · {self.fingerprint}"


class TranslationJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    original = models.FileField(upload_to=upload_path, storage=encrypted_storage, blank=True)
    original_filename = models.CharField(max_length=255)
    file_sha256 = models.CharField(max_length=64, blank=True)
    source_lang = models.CharField(max_length=5, choices=LANGUAGES, default="en")
    target_lang = models.CharField(max_length=5, choices=LANGUAGES, default="hy")

    requested_type = models.CharField(max_length=40, default="auto")
    document_type = models.CharField(max_length=40, blank=True)
    classification_score = models.FloatField(default=0)

    status = models.CharField(max_length=24, choices=JobStatus.choices, default=JobStatus.QUEUED, db_index=True)
    stage = models.CharField(max_length=80, blank=True)
    progress = models.PositiveSmallIntegerField(default=0)   # 0..100 for the live progress bar
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True)
    locked_by = models.CharField(max_length=80, blank=True)
    locked_at = models.DateTimeField(null=True, blank=True)
    metrics = models.JSONField(default=dict, blank=True)    # per-stage timings, counts

    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.STANDARD)
    due_at = models.DateTimeField(null=True, blank=True)

    ocr_confidence = models.FloatField(null=True, blank=True)
    translator_backend = models.CharField(max_length=40, blank=True)

    submitted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                     on_delete=models.SET_NULL, related_name="submitted_jobs")
    client_reference = models.CharField(max_length=120, blank=True)
    translator = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                                   on_delete=models.SET_NULL, related_name="translator_jobs")
    notary = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True,
                               on_delete=models.SET_NULL, related_name="notary_jobs")

    certificate_number = models.CharField(max_length=40, blank=True, db_index=True)
    content_hash = models.CharField(max_length=64, blank=True)
    certified_at = models.DateTimeField(null=True, blank=True)
    certificate_payload = models.TextField(blank=True)      # canonical JSON that was signed
    signature = models.CharField(max_length=128, blank=True)
    signing_key = models.ForeignKey(NotaryKey, null=True, blank=True, on_delete=models.PROTECT)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revocation_reason = models.TextField(blank=True)
    purged_at = models.DateTimeField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "priority", "created_at"])]

    def __str__(self):
        return f"{self.original_filename} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if self.due_at is None:
            hours = settings.DOCLINGO["SLA_HOURS"].get(self.priority, 48)
            self.due_at = (self.created_at or timezone.now()) + timedelta(hours=hours)
        super().save(*args, **kwargs)

    # ---- helpers -------------------------------------------------------
    @property
    def short_id(self):
        return str(self.id)[:8]

    @property
    def document_title(self):
        if not self.document_type:
            return ""
        from .services.taxonomy import get_schema
        titles = get_schema(self.document_type).titles
        return titles.get((get_language() or "en")[:2]) or titles["en"]

    @property
    def stage_index(self):
        """Position on the 5-step workflow rail (upload, read, translator, notary, certified)."""
        return {S: i for S, i in [
            (JobStatus.QUEUED, 1), (JobStatus.PROCESSING, 1), (JobStatus.FAILED, 1),
            (JobStatus.TRANSLATION_REVIEW, 2), (JobStatus.IN_TRANSLATION, 2),
            (JobStatus.NOTARY_REVIEW, 3), (JobStatus.IN_NOTARY, 3),
            (JobStatus.APPROVED, 5), (JobStatus.REVOKED, 5), (JobStatus.REJECTED, 3)]}.get(self.status, 0)

    @property
    def is_editable(self):
        return self.status in EDITABLE_STATUSES

    @property
    def is_processing(self):
        return self.status in {JobStatus.QUEUED, JobStatus.PROCESSING}

    @property
    def is_overdue(self):
        return bool(self.due_at) and self.status not in TERMINAL_STATUSES and timezone.now() > self.due_at

    @property
    def flagged_count(self):
        return self.fields.filter(flagged=True).count() + self.blocks.filter(flagged=True).count()

    def log(self, action, actor=None, note="", from_status=None, to_status=None, payload=None):
        return ReviewEvent.append(self, action=action, actor=actor, note=note, from_status=from_status or "",
                                  to_status=to_status or "", payload=payload or {})

    def compute_file_sha256(self):
        if not self.original:
            return ""
        h = hashlib.sha256()
        with self.original.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()

    def content_document(self):
        """Exactly what the notary certifies (source file fingerprint + all source/target text)."""
        return {
            "job": str(self.id),
            "file_sha256": self.file_sha256,
            "type": self.document_type,
            "langs": [self.source_lang, self.target_lang],
            "fields": [[f.key, f.value_source, f.value_target] for f in self.fields.order_by("order")],
            "blocks": [[b.page, b.order, b.source_text, b.target_text] for b in self.blocks.order_by("page", "order")],
        }

    def compute_content_hash(self):
        from .services.crypto import canonical
        return hashlib.sha256(canonical(self.content_document())).hexdigest()


class Page(models.Model):
    job = models.ForeignKey(TranslationJob, on_delete=models.CASCADE, related_name="pages")
    number = models.PositiveSmallIntegerField()
    image = models.ImageField(upload_to=page_path, storage=encrypted_storage, blank=True)
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    mean_confidence = models.FloatField(default=0)
    skew_corrected = models.FloatField(default=0)           # degrees
    perspective_corrected = models.BooleanField(default=False)
    lines = models.JSONField(default=list)

    class Meta:
        ordering = ["number"]
        unique_together = [("job", "number")]


class ExtractedField(models.Model):
    job = models.ForeignKey(TranslationJob, on_delete=models.CASCADE, related_name="fields")
    key = models.CharField(max_length=60)
    kind = models.CharField(max_length=20)
    order = models.PositiveSmallIntegerField(default=0)
    label_source = models.CharField(max_length=160)
    label_target = models.CharField(max_length=160)
    value_source = models.TextField(blank=True)
    value_target = models.TextField(blank=True)
    machine_value_target = models.TextField(blank=True)
    method = models.CharField(max_length=30, blank=True)
    translation_method = models.CharField(max_length=30, blank=True)
    confidence = models.FloatField(default=0)
    page = models.PositiveSmallIntegerField(default=1)
    bbox = models.JSONField(null=True, blank=True)
    required = models.BooleanField(default=False)
    flagged = models.BooleanField(default=False)
    flag_reason = models.CharField(max_length=300, blank=True)
    edited = models.BooleanField(default=False)

    class Meta:
        ordering = ["order"]


class TextBlock(models.Model):
    job = models.ForeignKey(TranslationJob, on_delete=models.CASCADE, related_name="blocks")
    page = models.PositiveSmallIntegerField(default=1)
    order = models.PositiveIntegerField(default=0)
    source_text = models.TextField()
    target_text = models.TextField(blank=True)
    machine_target_text = models.TextField(blank=True)
    translation_method = models.CharField(max_length=30, blank=True)
    confidence = models.FloatField(default=0)
    bbox = models.JSONField(null=True, blank=True)
    line_count = models.PositiveSmallIntegerField(default=1)   # OCR lines joined into this paragraph
    flagged = models.BooleanField(default=False)
    edited = models.BooleanField(default=False)

    class Meta:
        ordering = ["page", "order"]


class ReviewEvent(models.Model):
    """Append-only, hash-chained audit log entry."""
    job = models.ForeignKey(TranslationJob, on_delete=models.CASCADE, related_name="events")
    seq = models.PositiveIntegerField()
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    actor_label = models.CharField(max_length=150, default="system")
    action = models.CharField(max_length=40)
    from_status = models.CharField(max_length=24, blank=True)
    to_status = models.CharField(max_length=24, blank=True)
    note = models.TextField(blank=True)
    payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(default=timezone.now)
    prev_hash = models.CharField(max_length=64, blank=True)
    hash = models.CharField(max_length=64)

    class Meta:
        ordering = ["seq"]
        unique_together = [("job", "seq")]

    @property
    def actor_name(self):
        return self.actor_label

    def material(self):
        return {
            "job": str(self.job_id), "seq": self.seq, "actor": self.actor_label, "action": self.action,
            "from": self.from_status, "to": self.to_status, "note": self.note, "payload": self.payload,
            "at": self.created_at.isoformat(), "prev": self.prev_hash,
        }

    def compute_hash(self):
        from .services.crypto import canonical
        return hashlib.sha256(canonical(self.material())).hexdigest()

    @classmethod
    def append(cls, job, **kw):
        actor = kw.get("actor")
        with transaction.atomic():
            # serialise appends per job
            TranslationJob.objects.select_for_update().filter(pk=job.pk).exists()
            last = cls.objects.filter(job=job).order_by("-seq").first()
            ev = cls(job=job, seq=(last.seq + 1) if last else 1, prev_hash=last.hash if last else "",
                     actor_label=actor.get_username() if actor else "system", **kw)
            ev.created_at = ev.created_at.replace(microsecond=(ev.created_at.microsecond // 1000) * 1000)
            ev.hash = ev.compute_hash()
            ev.save()
        from .services import notify
        notify.event_logged(ev)
        return ev


def verify_chain(job):
    """Return (ok, first_bad_seq). Detects edited, deleted or re-ordered audit events."""
    prev = ""
    for ev in job.events.order_by("seq"):
        if ev.prev_hash != prev or ev.compute_hash() != ev.hash:
            return False, ev.seq
        prev = ev.hash
    return True, None


class TranslationMemory(models.Model):
    """Reviewer-approved translations, reused by the pipeline for future documents."""
    source_lang = models.CharField(max_length=5)
    target_lang = models.CharField(max_length=5)
    scope = models.CharField(max_length=20)                 # text | place | country | field key
    source_key = models.CharField(max_length=500, db_index=True)
    source_text = models.TextField()
    target_text = models.TextField()
    uses = models.PositiveIntegerField(default=0)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [("source_lang", "target_lang", "scope", "source_key")]

    def __str__(self):
        return f"[{self.source_lang}->{self.target_lang}] {self.source_text} => {self.target_text}"


class WebhookEndpoint(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.CASCADE)
    url = models.URLField()
    secret = models.CharField(max_length=128)
    events = models.JSONField(default=list, blank=True, help_text="Empty = all events")
    active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.url


class WebhookDelivery(models.Model):
    endpoint = models.ForeignKey(WebhookEndpoint, on_delete=models.CASCADE, related_name="deliveries")
    event = models.CharField(max_length=40)
    payload = models.JSONField()
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    error = models.TextField(blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]


class ApiToken(models.Model):
    """Per-user API token. Only a SHA-256 of the token is stored; the raw value is shown once at creation."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="api_tokens")
    name = models.CharField(max_length=80, default="default")
    key_hash = models.CharField(max_length=64, unique=True)
    prefix = models.CharField(max_length=8)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    @classmethod
    def issue(cls, user, name="default"):
        import secrets
        raw = "dl_" + secrets.token_urlsafe(32)
        cls.objects.create(user=user, name=name, key_hash=hashlib.sha256(raw.encode()).hexdigest(), prefix=raw[:8])
        return raw

    @classmethod
    def authenticate(cls, raw):
        tok = cls.objects.select_related("user").filter(
            key_hash=hashlib.sha256(raw.encode()).hexdigest(), user__is_active=True).first()
        if tok:
            cls.objects.filter(pk=tok.pk).update(last_used_at=timezone.now())
            return tok.user
        return None
