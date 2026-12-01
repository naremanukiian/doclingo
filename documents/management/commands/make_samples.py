from django.core.management.base import BaseCommand

from documents.services.samples import write_all


class Command(BaseCommand):
    help = "Write synthetic specimen documents (passport, birth certificate, property deed) for testing"

    def add_arguments(self, parser):
        parser.add_argument("--out", default="samples")

    def handle(self, *args, out="samples", **opts):
        for path in write_all(out):
            self.stdout.write(f"wrote {path}")
