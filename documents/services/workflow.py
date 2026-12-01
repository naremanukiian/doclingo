"""Roles and the legal-review state machine (translator review -> notary certification)."""
from dataclasses import dataclass

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.translation import gettext as _, gettext_lazy as _l, ngettext

from ..models import JobStatus as S
from ..models import TranslationJob
from . import crypto, memory

TRANSLATORS, NOTARIES = "translators", "notaries"


class TransitionError(Exception):
    pass


# ------------------------------------------------------------------ roles
def has_role(user, role):
    if not user or not user.is_authenticated:
        return False
    if user.is_superuser:
        return True
    group = {"translator": TRANSLATORS, "notary": NOTARIES}[role]
    return user.groups.filter(name=group).exists()


def is_reviewer(user):
    return has_role(user, "translator") or has_role(user, "notary")


def can_view(user, job):
    if not user.is_authenticated:
        return False
    return is_reviewer(user) or job.submitted_by_id == user.pk


def can_edit(user, job):
    if job.status == S.IN_TRANSLATION:
        return job.translator_id == user.pk
    if job.status == S.IN_NOTARY:
        return job.notary_id == user.pk
    return False


# ------------------------------------------------------------------ transitions
@dataclass(frozen=True)
class Action:
    sources: frozenset
    target: str
    roles: tuple
    owner: str = ""          # "translator" | "notary": actor must be the assigned person
    note_required: bool = False
    gate: bool = False       # all flags resolved + required fields present
    label: str = ""


ACTIONS = {
    "claim_translation": Action(frozenset({S.TRANSLATION_REVIEW}), S.IN_TRANSLATION, ("translator",),
                                label=_l("Claim for translation review")),
    "release_translation": Action(frozenset({S.IN_TRANSLATION}), S.TRANSLATION_REVIEW, ("translator",),
                                  owner="translator", label=_l("Release")),
    "submit_to_notary": Action(frozenset({S.IN_TRANSLATION}), S.NOTARY_REVIEW, ("translator",),
                               owner="translator", gate=True, label=_l("Submit to notary")),
    "claim_notary": Action(frozenset({S.NOTARY_REVIEW}), S.IN_NOTARY, ("notary",), label=_l("Claim for certification")),
    "release_notary": Action(frozenset({S.IN_NOTARY}), S.NOTARY_REVIEW, ("notary",), owner="notary",
                             label=_l("Release")),
    "request_changes": Action(frozenset({S.IN_NOTARY}), S.TRANSLATION_REVIEW, ("notary",), owner="notary",
                              note_required=True, label=_l("Return to translator")),
    "approve": Action(frozenset({S.IN_NOTARY}), S.APPROVED, ("notary",), owner="notary", gate=True,
                      label=_l("Certify & sign")),
    "reject": Action(frozenset({S.TRANSLATION_REVIEW, S.IN_TRANSLATION, S.NOTARY_REVIEW, S.IN_NOTARY}), S.REJECTED,
                     ("translator", "notary"), note_required=True, label=_l("Reject document")),
    "reprocess": Action(frozenset({S.TRANSLATION_REVIEW, S.IN_TRANSLATION, S.FAILED}), S.QUEUED, ("translator",),
                        label=_l("Re-run pipeline")),
    "revoke": Action(frozenset({S.APPROVED}), S.REVOKED, ("notary",), note_required=True,
                     label=_l("Revoke certificate")),
}


def available_actions(user, job):
    out = []
    for name, a in ACTIONS.items():
        try:
            _check(job, name, a, user, note="x")
            out.append((name, a))
        except TransitionError:
            continue
    return out


def _check(job, name, a, actor, note):
    if job.status not in a.sources:
        raise TransitionError(_("You can't do “%(action)s” while the document is “%(status)s”.")
                              % {"action": a.label or name, "status": job.get_status_display()})
    if not any(has_role(actor, r) for r in a.roles):
        raise TransitionError(_("Only a notary can do that") if a.roles == ("notary",)
                              else _("Only a sworn translator can do that") if a.roles == ("translator",)
                              else _("Only a translator or a notary can do that"))
    if a.owner == "translator" and job.translator_id != actor.pk:
        raise TransitionError(_("Only the translator who claimed this document can do that"))
    if a.owner == "notary" and job.notary_id != actor.pk:
        raise TransitionError(_("Only the notary who claimed this document can do that"))
    if name == "claim_notary" and job.translator_id == actor.pk and settings.DOCLINGO["FOUR_EYES"]:
        raise TransitionError(_("Four-eyes rule: the translator of a document cannot also certify it"))
    if a.note_required and not (note or "").strip():
        raise TransitionError(_("Please write a reason for this decision."))


def gate_problems(job):
    problems = []
    flags = job.flagged_count
    if flags:
        problems.append(ngettext("%d highlighted item must be corrected or marked as correct",
                                 "%d highlighted items must be corrected or marked as correct", flags) % flags)
    missing = job.fields.filter(required=True, value_target="").count()
    if missing:
        problems.append(ngettext("%d required field has no translation",
                                 "%d required fields have no translation", missing) % missing)
    return problems


def perform(job, name, actor, note=""):
    if name not in ACTIONS:
        raise TransitionError(f"Unknown action '{name}'")
    a = ACTIONS[name]
    with transaction.atomic():
        job = TranslationJob.objects.select_for_update().get(pk=job.pk)   # no double-claims
        _check(job, name, a, actor, note)
        if a.gate:
            problems = gate_problems(job)
            if problems:
                raise TransitionError("; ".join(problems))
        from_status = job.status
        payload = {}
        if name == "claim_translation":
            job.translator = actor
        elif name == "claim_notary":
            job.notary = actor
        elif name in ("release_notary", "request_changes"):
            job.notary = None
        elif name == "approve":
            payload = _certify(job, actor)
            memory.learn_from_job(job, actor)
        elif name == "reprocess":
            job.attempts, job.error, job.stage, job.progress = 0, "", "Queued for re-processing", 0
        elif name == "revoke":
            job.revoked_at, job.revocation_reason = timezone.now(), note
        job.status = a.target
        job.save()
        job.log(name, actor=actor, note=note, from_status=from_status, to_status=a.target, payload=payload)
    if name == "reprocess":
        from . import pipeline
        pipeline.enqueue(job)
    return job


def _certify(job, notary):
    key = crypto.ensure_notary_key(notary)
    job.certified_at = timezone.now().replace(microsecond=0)
    job.certificate_number = f"DL-{job.certified_at:%Y%m%d}-{job.short_id.upper()}"
    job.content_hash = job.compute_content_hash()
    payload = {
        "issuer": settings.DOCLINGO["ISSUER"],
        "certificate_number": job.certificate_number,
        "job": str(job.id),
        "document_type": job.document_type,
        "source_lang": job.source_lang,
        "target_lang": job.target_lang,
        "file_sha256": job.file_sha256,
        "content_hash": job.content_hash,
        "translator": job.translator.get_username() if job.translator else None,
        "notary": notary.get_full_name() or notary.get_username(),
        "notary_key": key.fingerprint,
        "certified_at": job.certified_at.isoformat(),
    }
    job.certificate_payload = crypto.canonical(payload).decode()
    job.signature = crypto.sign(key, job.certificate_payload.encode())
    job.signing_key = key
    return {"content_hash": job.content_hash, "key": key.fingerprint, "signature": job.signature}


def verify_certificate(job):
    """Independent re-check used by the public verification page and CLI."""
    from ..models import verify_chain
    checks = {}
    checks["signature"] = bool(job.signing_key) and crypto.verify(
        job.signing_key.public_key, job.certificate_payload.encode(), job.signature)
    checks["content_unchanged"] = job.compute_content_hash() == job.content_hash
    if job.original and not job.purged_at:
        checks["source_file_unchanged"] = job.compute_file_sha256() == job.file_sha256
    checks["audit_chain_intact"] = verify_chain(job)[0]
    checks["not_revoked"] = job.status != S.REVOKED
    return all(checks.values()), checks
