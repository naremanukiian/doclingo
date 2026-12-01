"""The interface each role sees: pages, navigation, previews and the Armenian / Russian translations."""
from django.test import override_settings
from django.urls import reverse

from documents.models import JobStatus, ReviewEvent
from documents.tests.test_pipeline import MEDIA, SYNC, Base


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO=SYNC)
class InterfaceTests(Base):
    def test_client_and_reviewers_get_different_pages(self):
        job = self.submit("deed", "png")
        page = self.client.get(reverse("job_detail", args=[job.pk]))
        self.assertTemplateUsed(page, "documents/detail_client.html")
        self.assertContains(page, "Waiting for a sworn translator")
        self.assertNotContains(page, "Check translation")            # no reviewer tools for clients
        self.client.force_login(self.translator)
        page = self.client.get(reverse("job_detail", args=[job.pk]))
        self.assertTemplateUsed(page, "documents/detail.html")
        self.assertContains(page, 'value="claim_translation"')
        self.assertContains(page, 'role="tab"')

    def test_home_pages(self):
        self.client.force_login(self.client_user)
        self.assertContains(self.client.get(reverse("index")), "Translate an official document in three steps")
        self.assertContains(self.client.get(reverse("new_translation")), 'accept="image/*,.pdf,.tif,.tiff"')
        self.client.force_login(self.translator)
        self.assertRedirects(self.client.get(reverse("index")), reverse("review_queue"))
        self.assertEqual(self.client.get(reverse("index") + "?view=all").status_code, 200)

    def test_list_filters(self):
        job = self.submit("deed", "png")
        self.assertContains(self.client.get(reverse("index") + "?status=open"), "deed.png")
        self.assertNotContains(self.client.get(reverse("index") + "?status=ready"), "deed.png")
        self.assertNotContains(self.client.get(reverse("index") + "?q=nothing-like-this"), "deed.png")
        self.certify(job)
        self.client.force_login(self.client_user)
        page = self.client.get(reverse("index") + "?status=ready")
        self.assertContains(page, reverse("job_download", args=[job.pk, "pdf"]))   # one-click download

    def test_inline_preview_is_framable_and_not_logged_as_download(self):
        job = self.submit("deed", "png")
        before = ReviewEvent.objects.filter(job=job, action="downloaded").count()
        resp = self.client.get(reverse("job_download", args=[job.pk, "pdf"]) + "?inline=1")
        self.assertEqual(resp["Content-Type"], "application/pdf")
        self.assertTrue(resp["Content-Disposition"].startswith("inline"))
        self.assertEqual(resp["X-Frame-Options"], "SAMEORIGIN")
        self.assertEqual(ReviewEvent.objects.filter(job=job, action="downloaded").count(), before)

    def test_decisions_need_a_reason_and_explain_themselves(self):
        job = self.submit("deed", "png")
        self.act(self.translator, job, "reject", note="", expect=JobStatus.TRANSLATION_REVIEW)
        self.act(self.translator, job, "reject", note="Pages missing", expect=JobStatus.REJECTED)
        self.client.force_login(self.client_user)
        page = self.client.get(reverse("job_detail", args=[job.pk]))
        self.assertContains(page, "Pages missing")
        self.assertContains(page, "Upload a new file")

    def test_interface_in_armenian_and_russian(self):
        self.client.force_login(self.client_user)
        self.client.cookies["django_language"] = "hy"
        page = self.client.get(reverse("new_translation"))
        self.assertContains(page, '<html lang="hy"')
        self.assertContains(page, "Վերբեռնել և թարգմանել")
        self.assertContains(page, "Անձնագիր")                  # document types in the interface language
        self.client.cookies["django_language"] = "ru"
        self.assertContains(self.client.get(reverse("verify")), "Проверка заверенного перевода")

    def test_language_switcher(self):
        resp = self.client.post(reverse("set_language"), {"language": "ru", "next": reverse("verify")})
        self.assertRedirects(resp, reverse("verify"))
        self.assertContains(self.client.get(reverse("verify")), "Проверить")
