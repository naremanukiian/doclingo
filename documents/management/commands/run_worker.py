"""Run the asynchronous OCR/translation worker.

    python manage.py run_worker            # poll forever
    python manage.py run_worker --once     # drain the queue then exit (cron / CI)
"""
import signal
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from documents.services import pipeline


class Command(BaseCommand):
    help = "Process queued translation jobs"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true", help="Exit when the queue is empty")
        parser.add_argument("--interval", type=float, default=2.0, help="Polling interval in seconds")

    def handle(self, *args, once=False, interval=2.0, **opts):
        self.running = True
        signal.signal(signal.SIGTERM, lambda *_: setattr(self, "running", False))
        wid = pipeline.worker_id()
        self.stdout.write(f"Worker {wid} started")
        while self.running:
            close_old_connections()
            job_id = pipeline.claim_next(wid)
            if job_id is None:
                if once:
                    break
                time.sleep(interval)
                continue
            job = pipeline.run_job(job_id, wid=wid, claimed=True)
            self.stdout.write(f"{job_id}: {job.status if job else 'skipped'}")
        self.stdout.write("Worker stopped")
