"""Data-minimisation: destroy source scans and page images of closed jobs after the retention period.

Certificates stay verifiable (signature, content hash and the source file's SHA-256 are kept).
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from documents.models import TERMINAL_STATUSES, TranslationJob


class Command(BaseCommand):
    help = "Purge source files and page images of closed jobs older than RETENTION_DAYS"

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=None)
        parser.add_argument("--dry-run", action="store_true")

    def handle(self, *args, days=None, dry_run=False, **opts):
        days = settings.DOCLINGO["RETENTION_DAYS"] if days is None else days
        cutoff = timezone.now() - timedelta(days=days)
        jobs = TranslationJob.objects.filter(status__in=TERMINAL_STATUSES, updated_at__lt=cutoff, purged_at=None)
        n = 0
        for job in jobs:
            n += 1
            if dry_run:
                continue
            for page in job.pages.all():
                page.image.delete(save=False)
                page.lines = []
                page.save(update_fields=["image", "lines"])
            if job.original:
                job.original.delete(save=False)
            job.purged_at = timezone.now()
            job.save(update_fields=["original", "purged_at", "updated_at"])
            job.log("purged", note=f"Retention {days} days: source file and page images destroyed")
        self.stdout.write(f"{'would purge' if dry_run else 'purged'} {n} job(s)")
