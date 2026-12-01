"""Create demo roles/users and (optionally) submit the specimen documents.

Users (password = username): admin (superuser), client, translator, notary.
"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management.base import BaseCommand

from documents.services import crypto, samples
from documents.services.workflow import NOTARIES, TRANSLATORS
from documents.views import _create_job


class Command(BaseCommand):
    help = "Create demo users (admin/client/translator/notary) and enqueue specimen documents"

    def add_arguments(self, parser):
        parser.add_argument("--target", default="hy")
        parser.add_argument("--no-jobs", action="store_true")

    def handle(self, *args, target="hy", no_jobs=False, **opts):
        User = get_user_model()
        translators, _ = Group.objects.get_or_create(name=TRANSLATORS)
        notaries, _ = Group.objects.get_or_create(name=NOTARIES)
        spec = {
            "admin": dict(is_staff=True, is_superuser=True, first_name="Site", last_name="Admin"),
            "client": dict(first_name="Ani", last_name="Client"),
            "translator": dict(first_name="Sworn", last_name="Translator"),
            "notary": dict(first_name="Demo", last_name="Notary"),
        }
        users = {}
        for name, attrs in spec.items():
            user, created = User.objects.get_or_create(username=name, defaults=attrs)
            if created:
                user.set_password(name)
                user.save()
                self.stdout.write(f"created {name} / {name}")
            users[name] = user
        users["translator"].groups.add(translators)
        users["notary"].groups.add(notaries)
        key = crypto.ensure_notary_key(users["notary"])
        self.stdout.write(f"notary signing key {key.fingerprint}")
        if no_jobs:
            return
        demo = [("passport_specimen.png", samples.to_png_bytes(samples.passport()[0])),
                ("passport_phone_photo.jpg", _jpeg(samples.phone_photo(samples.passport()[0]))),
                ("id_card_specimen.png", samples.to_png_bytes(samples.id_card())),
                ("birth_certificate_specimen.pdf", samples.to_pdf_bytes(samples.birth_certificate())),
                ("marriage_certificate_specimen.png", samples.to_png_bytes(samples.marriage_certificate())),
                ("property_deed_specimen.png", samples.to_png_bytes(samples.property_deed()))]
        for i, (name, data) in enumerate(demo):
            job = _create_job({"source_lang": "en", "target_lang": target, "requested_type": "auto",
                               "priority": "express" if i == 0 else "standard", "client_reference": "DEMO"},
                              SimpleUploadedFile(name, data), users["client"])
            self.stdout.write(f"queued {name} -> {job.pk} ({job.status})")


def _jpeg(img):
    import io
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88)
    return buf.getvalue()
