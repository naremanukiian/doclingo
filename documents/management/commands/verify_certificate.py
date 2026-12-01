import json

from django.core.management.base import BaseCommand, CommandError

from documents.models import TranslationJob
from documents.services.workflow import verify_certificate


class Command(BaseCommand):
    help = "Re-verify a certificate's signature, content, source file and audit chain"

    def add_arguments(self, parser):
        parser.add_argument("certificate_number")

    def handle(self, certificate_number, **opts):
        job = TranslationJob.objects.filter(certificate_number=certificate_number.upper()).first()
        if not job:
            raise CommandError("Unknown certificate")
        ok, checks = verify_certificate(job)
        self.stdout.write(json.dumps({"valid": ok, "checks": checks}, indent=2))
        if not ok:
            raise SystemExit(1)
