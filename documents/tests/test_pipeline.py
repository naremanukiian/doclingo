"""End-to-end: real Tesseract OCR on synthetic specimens, two-stage legal review, signed certificates, outputs."""
import io
import json
import shutil
import tempfile
import zipfile

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from documents.models import JobStatus, TranslationJob, TranslationMemory
from documents.services import pipeline, samples, workflow
from documents.views import _create_job

MEDIA = tempfile.mkdtemp(prefix="doclingo-test-")
SYNC = {
    "TRANSLATOR": "offline", "LIBRETRANSLATE_URL": "", "LIBRETRANSLATE_API_KEY": "", "DEEPL_API_KEY": "",
    "MYMEMORY_EMAIL": "", "OCR_LANGS": "eng", "OCR_DPI": 200, "EXECUTION_MODE": "sync", "MAX_ATTEMPTS": 2,
    "MAX_PAGES": 20, "LOW_CONFIDENCE": 70.0, "SITE_URL": "https://doclingo.test", "ISSUER": "DocLingo Test",
    "ENCRYPTION_KEY": "", "FOUR_EYES": True, "SLA_HOURS": {"standard": 48, "express": 12}, "RETENTION_DAYS": 90,
    "WEBHOOK_RETRIES": 2, "WEBHOOK_BACKOFF": 0.0,
}

_SPECIMENS = {}


def specimen(name):
    if name not in _SPECIMENS:
        _SPECIMENS[name] = {
            "passport": lambda: samples.to_png_bytes(samples.passport()[0]),
            "photo": lambda: _jpeg(samples.phone_photo(samples.passport()[0])),
            "id": lambda: samples.to_png_bytes(samples.id_card()),
            "birth": lambda: samples.to_pdf_bytes(samples.birth_certificate()),
            "marriage": lambda: samples.to_png_bytes(samples.marriage_certificate()),
            "deed": lambda: samples.to_png_bytes(samples.property_deed()),
        }[name]()
    return _SPECIMENS[name]


def _jpeg(img):
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88)
    return buf.getvalue()


class Base(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        User = get_user_model()
        tr, no = Group.objects.create(name="translators"), Group.objects.create(name="notaries")
        self.client_user = User.objects.create_user("client", password="pw")
        self.other_client = User.objects.create_user("stranger", password="pw")
        self.translator = User.objects.create_user("translator", password="pw")
        self.translator.groups.add(tr)
        self.notary = User.objects.create_user("notary", password="pw", first_name="Anna", last_name="Notary")
        self.notary.groups.add(no)
        self.both = User.objects.create_user("both", password="pw")
        self.both.groups.add(tr, no)

    def submit(self, name, ext, target="hy", **extra):
        self.client.force_login(self.client_user)
        resp = self.client.post(reverse("new_translation"), {
            "file": SimpleUploadedFile(f"{name}.{ext}", specimen(name)), "source_lang": "en", "target_lang": target,
            "requested_type": extra.get("requested_type", "auto"), "priority": extra.get("priority", "standard"),
            "client_reference": "T-1"})
        self.assertEqual(resp.status_code, 302, getattr(resp, "context", None) and resp.context["form"].errors)
        return TranslationJob.objects.latest("created_at")

    def act(self, user, job, action, note="", expect=None):
        self.client.force_login(user)
        self.client.post(reverse("job_transition", args=[job.pk]), {"action": action, "note": note})
        job.refresh_from_db()
        if expect:
            self.assertEqual(job.status, expect)
        return job

    def resolve_flags(self, user, job):
        self.client.force_login(user)
        data = {f"verify-field-{f.id}": "on" for f in job.fields.filter(flagged=True)}
        data.update({f"verify-block-{b.id}": "on" for b in job.blocks.filter(flagged=True)})
        self.client.post(reverse("job_edit", args=[job.pk]), data)

    def certify(self, job):
        self.act(self.translator, job, "claim_translation", expect=JobStatus.IN_TRANSLATION)
        self.resolve_flags(self.translator, job)
        self.act(self.translator, job, "submit_to_notary", expect=JobStatus.NOTARY_REVIEW)
        self.act(self.notary, job, "claim_notary", expect=JobStatus.IN_NOTARY)
        return self.act(self.notary, job, "approve", expect=JobStatus.APPROVED)

    def fields(self, job):
        return {f.key: f for f in job.fields.all()}


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO=SYNC)
class ExtractionEndToEnd(Base):
    def test_passport(self):
        job = self.submit("passport", "png", target="hy", priority="express")
        self.assertEqual(job.status, JobStatus.TRANSLATION_REVIEW, job.error)
        self.assertEqual(job.document_type, "passport")
        f = self.fields(job)
        self.assertEqual(f["surname"].value_target, "Պետրոսյան")
        self.assertEqual(f["date_of_birth"].value_target, "14 մարտի 1999 թ.")
        self.assertEqual(f["sex"].value_target, "Իգական")
        self.assertEqual(f["date_of_expiry"].method, "anchor+mrz")
        self.assertEqual(job.priority, "express")
        self.assertEqual(round((job.due_at - job.created_at).total_seconds() / 3600), 12)
        self.assertIn("ocr", job.metrics["timings_ms"])

    def test_phone_photo_is_straightened(self):
        job = self.submit("photo", "jpg", target="fr")
        self.assertEqual(job.document_type, "passport")
        page = job.pages.get()
        self.assertTrue(page.perspective_corrected)
        f = self.fields(job)
        self.assertEqual(f["document_number"].value_target, "AR1234567")
        self.assertEqual(f["date_of_birth"].value_target, "14 mars 1999")
        self.assertTrue(job.events.filter(action="processed", payload__mrz_valid=True).exists())

    def test_id_card_td1_mrz(self):
        job = self.submit("id", "png", target="ru")
        self.assertEqual(job.document_type, "national_id")
        f = self.fields(job)
        self.assertEqual(f["document_number"].value_target, "AN0123456")   # MRZ check digit fixed the OCR 0/O
        self.assertEqual(f["date_of_expiry"].value_target, "1 июня 2030 г.")
        self.assertTrue(job.events.filter(payload__mrz_format="TD1", payload__mrz_valid=True).exists())

    def test_birth_certificate_pdf(self):
        job = self.submit("birth", "pdf", target="fr")
        self.assertEqual(job.document_type, "birth_certificate")
        f = self.fields(job)
        self.assertEqual(f["date_of_birth"].value_target, "5 juillet 2001")
        self.assertEqual(f["issuing_authority"].value_target, "Service de l'état civil")

    def test_marriage_certificate(self):
        job = self.submit("marriage", "png", target="de")
        self.assertEqual(job.document_type, "marriage_certificate")
        f = self.fields(job)
        self.assertEqual(f["spouse_2_name"].value_target, "Mariam Grigoryan")
        self.assertEqual(f["date_of_marriage"].value_target, "14. Februar 2018")
        self.assertEqual(f["spouse_1_name"].label_target, "Ehemann")

    def test_property_deed(self):
        job = self.submit("deed", "png", target="ru")
        f = self.fields(job)
        self.assertEqual(f["area"].value_target, "84,6 кв. м")
        self.assertEqual(f["right_type"].value_target, "Право собственности")


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO=SYNC)
class LegalReviewWorkflow(Base):
    def test_full_two_stage_review_and_signed_certificate(self):
        job = self.submit("birth", "pdf", target="hy")
        url_e = reverse("job_edit", args=[job.pk])

        # the client cannot act, the notary cannot skip the translator
        self.act(self.client_user, job, "claim_translation", expect=JobStatus.TRANSLATION_REVIEW)
        self.act(self.notary, job, "claim_notary", expect=JobStatus.TRANSLATION_REVIEW)

        self.act(self.translator, job, "claim_translation", expect=JobStatus.IN_TRANSLATION)
        self.client.force_login(self.notary)
        self.assertEqual(self.client.post(url_e, {}).status_code, 403)   # not claimed by the notary

        # gate: cannot submit while flagged
        self.assertGreater(job.flagged_count, 0)
        self.act(self.translator, job, "submit_to_notary", expect=JobStatus.IN_TRANSLATION)
        child = job.fields.get(key="child_name")
        self.client.force_login(self.translator)
        self.client.post(url_e, {f"field-{child.id}": "Դավիթ Հակոբյան"})
        self.resolve_flags(self.translator, job)
        self.act(self.translator, job, "submit_to_notary", expect=JobStatus.NOTARY_REVIEW)

        self.act(self.notary, job, "claim_notary", expect=JobStatus.IN_NOTARY)
        self.act(self.notary, job, "request_changes", expect=JobStatus.IN_NOTARY)   # note required
        self.act(self.notary, job, "request_changes", note="Use the official ՔԿԱԳ name",
                 expect=JobStatus.TRANSLATION_REVIEW)
        self.act(self.translator, job, "claim_translation", expect=JobStatus.IN_TRANSLATION)
        self.act(self.translator, job, "submit_to_notary", expect=JobStatus.NOTARY_REVIEW)
        self.act(self.notary, job, "claim_notary", expect=JobStatus.IN_NOTARY)
        job = self.act(self.notary, job, "approve", expect=JobStatus.APPROVED)

        self.assertTrue(job.certificate_number.startswith("DL-"))
        ok, checks = workflow.verify_certificate(job)
        self.assertTrue(ok, checks)
        payload = json.loads(job.certificate_payload)
        self.assertEqual((payload["translator"], payload["notary"]), ("translator", "Anna Notary"))
        actions = list(job.events.values_list("action", flat=True))
        self.assertEqual(actions[:3], ["submitted", "processed", "claim_translation"])
        self.assertEqual(actions[-1], "approve")
        # certified free-text translations go to memory; personal names never do
        self.assertFalse(TranslationMemory.objects.filter(target_text="Դավիթ Հակոբյան").exists())
        self.assertTrue(TranslationMemory.objects.filter(source_text="Republic of Armenia").exists())

        # certified jobs are locked
        self.client.force_login(self.notary)
        self.assertEqual(self.client.post(url_e, {f"field-{child.id}": "x"}).status_code, 403)

    def test_four_eyes_rule(self):
        job = self.submit("deed", "png")
        self.act(self.both, job, "claim_translation", expect=JobStatus.IN_TRANSLATION)
        self.resolve_flags(self.both, job)
        self.act(self.both, job, "submit_to_notary", expect=JobStatus.NOTARY_REVIEW)
        self.act(self.both, job, "claim_notary", expect=JobStatus.NOTARY_REVIEW)   # refused: same person
        self.act(self.notary, job, "claim_notary", expect=JobStatus.IN_NOTARY)

    def test_revocation(self):
        job = self.certify(self.submit("deed", "png"))
        self.act(self.notary, job, "revoke", note="Issued on a forged deed", expect=JobStatus.REVOKED)
        ok, checks = workflow.verify_certificate(job)
        self.assertFalse(ok)
        self.assertFalse(checks["not_revoked"])
        self.assertTrue(checks["signature"])

    def test_reprocess_keeps_edits(self):
        job = self.submit("deed", "png", target="hy")
        self.act(self.translator, job, "claim_translation")
        owner = job.fields.get(key="owner_name")
        self.client.post(reverse("job_edit", args=[job.pk]), {f"field-{owner.id}": "Նարեկ Ա. Սարգսյան"})
        self.act(self.translator, job, "reprocess", expect=JobStatus.TRANSLATION_REVIEW)  # sync mode re-runs
        owner = job.fields.get(key="owner_name")
        self.assertEqual((owner.value_target, owner.edited), ("Նարեկ Ա. Սարգսյան", True))


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO=SYNC)
class TranslationMemoryLoop(Base):
    def test_reviewer_corrections_are_reused(self):
        first = self.submit("marriage", "png", target="fr")
        self.act(self.translator, first, "claim_translation")
        para = first.blocks.get(source_text__startswith="The marriage was registered")
        self.assertTrue(para.flagged)   # offline: only the glossary phrase inside it is translated
        fixed = ("Le mariage a été enregistré dans le registre de l'état civil de la République d'Arménie "
                 "sous le numéro d'acte indiqué ci-dessus.")
        self.client.post(reverse("job_edit", args=[first.pk]), {f"block-{para.id}": fixed})

        second = self.submit("marriage", "png", target="fr")
        block = second.blocks.get(source_text__startswith="The marriage was registered")
        self.assertEqual((block.target_text, block.translation_method, block.flagged), (fixed, "tm", False))
        self.assertEqual(second.metrics["blocks_from_memory"], 1)


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO=SYNC)
class OutputsAndApi(Base):
    def test_downloads_and_qr(self):
        job = self.certify(self.submit("passport", "png", target="fr"))
        self.client.force_login(self.client_user)
        pdf = self.client.get(reverse("job_download", args=[job.pk, "pdf"]))
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        docx = self.client.get(reverse("job_download", args=[job.pk, "docx"]))
        z = zipfile.ZipFile(io.BytesIO(docx.content))
        xml = z.read("word/document.xml").decode()
        self.assertIn("14 mars 1999", xml)
        self.assertIn("https://doclingo.test/verify/" + job.certificate_number, xml)
        self.assertTrue(any(n.startswith("word/media/") for n in z.namelist()))   # QR image
        self.assertNotIn("PROJET", xml)
        data = json.loads(self.client.get(reverse("job_download", args=[job.pk, "json"])).content)
        self.assertEqual(data["verify_url"], f"https://doclingo.test/verify/{job.certificate_number}/")
        page = self.client.get(reverse("page_image", args=[job.pk, 1]))
        self.assertEqual(page.content[:4], b"\x89PNG")

    def test_api_with_token(self):
        from documents.models import ApiToken
        token = ApiToken.issue(self.client_user)
        auth = {"HTTP_AUTHORIZATION": f"Token {token}"}
        self.assertEqual(self.client.get(reverse("api_jobs")).status_code, 401)
        resp = self.client.post(reverse("api_jobs"), {"file": SimpleUploadedFile("p.png", specimen("passport")),
                                                      "source_lang": "en", "target_lang": "de"}, **auth)
        self.assertEqual(resp.status_code, 202)
        body = resp.json()
        self.assertEqual(body["status"], "translation_review")
        got = self.client.get(reverse("api_job", args=[body["id"]]), **auth).json()
        self.assertIn("Weiblich", [f["value_target"] for f in got["fields"]])
        # clients cannot drive the review workflow through the API
        r = self.client.post(reverse("api_job_action", args=[body["id"]]), json.dumps({"action": "claim_translation"}),
                             content_type="application/json", **auth)
        self.assertEqual(r.status_code, 409)
        tt = ApiToken.issue(self.translator)
        r = self.client.post(reverse("api_job_action", args=[body["id"]]), json.dumps({"action": "claim_translation"}),
                             content_type="application/json", HTTP_AUTHORIZATION=f"Token {tt}")
        self.assertEqual(r.json()["status"], "in_translation")
        self.assertEqual(len(self.client.get(reverse("api_taxonomy")).json()["document_types"]), 6)

    def test_health_and_metrics(self):
        self.assertEqual(self.client.get(reverse("healthz")).json()["status"], "ok")
        self.client.force_login(self.notary)
        self.assertIn("doclingo_jobs{", self.client.get(reverse("metrics")).content.decode())
        self.client.force_login(self.client_user)
        self.assertEqual(self.client.get(reverse("metrics")).status_code, 403)

    def test_sse_stream(self):
        job = self.submit("deed", "png")
        resp = self.client.get(reverse("job_stream", args=[job.pk]))
        chunks = iter(resp.streaming_content)
        text = b"".join(next(chunks) for _ in range(3)).decode()
        self.assertIn("event: status", text)
        self.assertIn("translation_review", text)


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO={**SYNC, "EXECUTION_MODE": "worker"})
class WorkerTests(Base):
    def make_job(self, data=None, priority="standard"):
        data = data or specimen("deed")
        return _create_job({"source_lang": "en", "target_lang": "hy", "priority": priority},
                           SimpleUploadedFile("deed.png", data), self.client_user)

    def test_express_first_and_no_double_claims(self):
        std = self.make_job()
        exp = self.make_job(priority="express")
        self.assertEqual(pipeline.claim_next("w1"), exp.pk)
        self.assertFalse(pipeline._claim(exp.pk, "w2"))
        TranslationJob.objects.filter(pk=exp.pk).update(status=JobStatus.QUEUED)
        call_command("run_worker", "--once", stdout=io.StringIO())
        for j in (std, exp):
            j.refresh_from_db()
            self.assertEqual(j.status, JobStatus.TRANSLATION_REVIEW)

    def test_retries_then_fails(self):
        job = self.make_job(b"not an image")
        call_command("run_worker", "--once", stdout=io.StringIO())
        job.refresh_from_db()
        self.assertEqual((job.status, job.attempts), (JobStatus.FAILED, 2))
        self.assertEqual(job.events.filter(action="pipeline_error").count(), 2)
