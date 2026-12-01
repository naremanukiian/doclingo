"""Security properties: encryption at rest, access control, signatures, tamper-evident audit, webhooks, retention."""
import json
import shutil
from datetime import timedelta
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from documents.models import JobStatus, ReviewEvent, TranslationJob, WebhookDelivery, WebhookEndpoint, verify_chain
from documents.services import crypto, notify, workflow
from documents.tests.test_pipeline import MEDIA, SYNC, Base, specimen


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO=SYNC)
class SecurityTests(Base):
    def test_files_are_encrypted_at_rest(self):
        job = self.submit("passport", "png")
        raw = open(job.original.storage.path(job.original.name), "rb").read()
        self.assertTrue(raw.startswith(crypto.MAGIC))
        self.assertNotIn(b"\x89PNG", raw[:200])
        with job.original.open("rb") as fh:
            self.assertTrue(fh.read().startswith(b"\x89PNG"))
        page = job.pages.get()
        self.assertTrue(open(page.image.storage.path(page.image.name), "rb").read().startswith(crypto.MAGIC))

    def test_clients_only_see_their_own_documents(self):
        job = self.submit("deed", "png")
        self.client.force_login(self.other_client)
        for name, args in [("job_detail", [job.pk]), ("page_image", [job.pk, 1]), ("job_download", [job.pk, "pdf"])]:
            self.assertEqual(self.client.get(reverse(name, args=args)).status_code, 404, name)
        self.assertNotContains(self.client.get(reverse("index")), "deed.png")
        self.client.logout()
        self.assertEqual(self.client.get(reverse("job_detail", args=[job.pk])).status_code, 302)  # to login
        self.client.force_login(self.translator)
        self.assertEqual(self.client.get(reverse("job_detail", args=[job.pk])).status_code, 200)

    def test_signature_detects_tampering_with_certified_content(self):
        job = self.certify(self.submit("deed", "png", target="fr"))
        self.assertTrue(workflow.verify_certificate(job)[0])
        f = job.fields.get(key="owner_name")
        f.value_target = "Someone Else"
        f.save()  # e.g. a DB-level edit after certification
        ok, checks = workflow.verify_certificate(job)
        self.assertFalse(ok)
        self.assertFalse(checks["content_unchanged"])
        self.assertTrue(checks["signature"])
        # forged payload does not verify under the notary's key
        forged = job.certificate_payload.replace(job.content_hash, "0" * 64)
        self.assertFalse(crypto.verify(job.signing_key.public_key, forged.encode(), job.signature))

    def test_audit_chain_detects_edits_and_deletions(self):
        job = self.submit("deed", "png")
        self.act(self.translator, job, "claim_translation")
        self.assertEqual(verify_chain(job), (True, None))
        ReviewEvent.objects.filter(job=job, seq=2).update(note="rewritten history")
        self.assertEqual(verify_chain(job), (False, 2))
        ReviewEvent.objects.filter(job=job, seq=2).delete()
        self.assertFalse(verify_chain(job)[0])

    def test_public_verification_page(self):
        job = self.certify(self.submit("deed", "png", target="fr"))
        resp = self.client.get(reverse("verify_number", args=[job.certificate_number]))
        self.assertContains(resp, "Valid certified translation")
        self.assertNotContains(resp, "Sargsyan")   # no personal data on the public page
        resp = self.client.post(reverse("verify_number", args=[job.certificate_number]),
                                {"file": SimpleUploadedFile("x.png", specimen("deed"))})
        self.assertContains(resp, "exactly the source document")
        resp = self.client.post(reverse("verify_number", args=[job.certificate_number]),
                                {"file": SimpleUploadedFile("x.png", b"other")})
        self.assertContains(resp, "not the document")
        api = self.client.get(reverse("api_verify", args=[job.certificate_number])).json()
        self.assertTrue(api["valid"])
        self.assertTrue(crypto.verify(api["public_key"], api["signed_payload"].encode(), api["signature"]))
        self.assertContains(self.client.get(reverse("verify") + "?number=DL-NOPE"), "never issued")

    def test_webhooks_are_signed_and_retried(self):
        WebhookEndpoint.objects.create(url="https://hooks.example/doclingo", secret="s3cret", events=["approve"])
        ok = mock.Mock(status_code=200)
        fail = mock.Mock(status_code=500)
        job = self.submit("deed", "png")
        with mock.patch("documents.services.notify.requests.post", side_effect=[fail, ok]) as post, \
                self.captureOnCommitCallbacks(execute=True):
            job = self.certify(job)
        self.assertEqual(post.call_count, 2)
        body, headers = post.call_args.kwargs["data"], post.call_args.kwargs["headers"]
        self.assertTrue(notify.verify_signature("s3cret", body, headers["X-DocLingo-Signature"]))
        self.assertFalse(notify.verify_signature("wrong", body, headers["X-DocLingo-Signature"]))
        self.assertEqual(json.loads(body)["job"]["certificate_number"], job.certificate_number)
        d = WebhookDelivery.objects.get()
        self.assertEqual((d.status_code, d.attempts), (200, 2))

    def test_retention_purge_keeps_certificate_verifiable(self):
        job = self.certify(self.submit("deed", "png"))
        TranslationJob.objects.filter(pk=job.pk).update(updated_at=timezone.now() - timedelta(days=200))
        call_command("purge_expired", stdout=open("/dev/null", "w"))
        job.refresh_from_db()
        self.assertIsNotNone(job.purged_at)
        self.assertFalse(job.original)
        self.assertFalse(job.pages.get().image)
        ok, checks = workflow.verify_certificate(job)
        self.assertTrue(ok, checks)
        self.assertNotIn("source_file_unchanged", checks)

    def test_api_tokens_are_hashed(self):
        from documents.models import ApiToken
        raw = ApiToken.issue(self.client_user)
        stored = ApiToken.objects.get()
        self.assertNotEqual(stored.key_hash, raw)
        self.assertEqual(ApiToken.authenticate(raw), self.client_user)
        self.assertIsNone(ApiToken.authenticate(raw + "x"))
