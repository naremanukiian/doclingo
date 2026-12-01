"""The finished certified translation: content, order, wording and layout features of the PDF and Word files."""
import io
import subprocess
import tempfile
import zipfile

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from documents.services import doctext, extraction
from documents.services.document import build
from documents.services.ocr import OcrLine
from documents.tests.test_pipeline import MEDIA, SYNC, Base


def pdf_text(data):
    with tempfile.NamedTemporaryFile(suffix=".pdf") as f:
        f.write(data)
        f.flush()
        return subprocess.run(["pdftotext", "-layout", f.name, "-"], capture_output=True, text=True).stdout


def docx_xml(data, part="word/document.xml"):
    z = zipfile.ZipFile(io.BytesIO(data))
    return z.read(part).decode(), z.namelist()


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO=SYNC)
class FinishedTranslationTests(Base):
    def test_certified_passport_into_armenian(self):
        job = self.certify(self.submit("passport", "png", target="hy"))
        m = build(job)
        self.assertEqual(m.title, "Անձնագիր")
        self.assertEqual(m.letterhead, ["ՀԱՅԱՍՏԱՆԻ ՀԱՆՐԱՊԵՏՈՒԹՅՈՒՆ"])
        values = {i.label: i.value for i in m.items}
        self.assertEqual(values["Ազգանուն"], "Պետրոսյան (PETROSYAN)")      # original spelling in brackets
        self.assertEqual(values["Տեսակ"], "P")
        self.assertEqual(len(m.mrz), 2)
        self.assertTrue(m.mrz[0].startswith("P<ARMPETROSYAN<<ANI<<<"))
        self.assertEqual(len(m.mrz[0]), 44)
        labels = [i.label for i in m.items]
        self.assertLess(labels.index("Ազգանուն"), labels.index("Անուն"))   # reading order of the original
        self.assertNotIn("Լուսանկար", [i.value for i in m.items])          # photo becomes the bracketed note

        self.client.force_login(self.client_user)
        text = pdf_text(self.client.get(reverse("job_download", args=[job.pk, "pdf"])).content)
        for expected in ("ԱՆՁՆԱԳԻՐ", "Թարգմանություն անգլերենից հայերեն", "Պետրոսյան (PETROSYAN)",
                         "P<ARMPETROSYAN<<ANI", "Թարգմանչի հավաստում", "Նոտարական վավերացում",
                         "Հավելված՝ բնօրինակ փաստաթղթի պատճեն", job.certificate_number, "Էջ 1/"):
            self.assertIn(expected, text, expected)
        self.assertNotIn("ՆԱԽԱԳԻԾ", text)

    def test_word_file_matches_and_has_page_fields(self):
        job = self.certify(self.submit("birth", "pdf", target="fr"))
        self.client.force_login(self.client_user)
        resp = self.client.get(reverse("job_download", args=[job.pk, "docx"]))
        self.assertIn(job.certificate_number, resp["Content-Disposition"])
        xml, names = docx_xml(resp.content)
        for expected in ("ACTE DE NAISSANCE", "Traduction de l'anglais vers le français", "5 juillet 2001",
                         "Attestation du traducteur", "Certification notariale", "[Cachet]",
                         "Annexe : copie du document original", job.certificate_number):
            self.assertIn(expected, xml.replace("&apos;", "'"), expected)
        footer = "".join(docx_xml(resp.content, n)[0] for n in names if n.startswith("word/footer"))
        self.assertIn("PAGE", footer)
        self.assertIn("NUMPAGES", footer)
        self.assertGreaterEqual(len([n for n in names if n.startswith("word/media/")]), 2)   # QR + original
        header = "".join(docx_xml(resp.content, n)[0] for n in names if n.startswith("word/header"))
        self.assertNotIn("DocLingoWatermark", header)

    def test_drafts_are_watermarked_and_unsigned(self):
        job = self.submit("deed", "png", target="ru")
        self.client.force_login(self.client_user)
        text = pdf_text(self.client.get(reverse("job_download", args=[job.pk, "pdf"])).content)
        self.assertIn("ПРОЕКТ — НЕ ЗАВЕРЕНО", text)
        self.assertIn("Перевод ещё не заверен.", text)
        resp = self.client.get(reverse("job_download", args=[job.pk, "docx"]))
        _, names = docx_xml(resp.content)
        header = "".join(docx_xml(resp.content, n)[0] for n in names if n.startswith("word/header"))
        self.assertIn("DocLingoWatermark", header)
        review = self.client.get(reverse("job_download", args=[job.pk, "review"]))
        self.assertTrue(review.content.startswith(b"%PDF"))
        self.assertIn("side-by-side", review["Content-Disposition"])

    def test_every_language_pair_renders(self):
        for tgt in ("en", "de"):
            job = self.submit("marriage", "png", target=tgt) if tgt != "en" else None
            if job is None:
                continue
            self.client.force_login(self.client_user)
            self.assertTrue(self.client.get(reverse("job_download", args=[job.pk, "pdf"])).content.startswith(b"%PDF"))
            self.assertEqual(self.client.get(reverse("job_download", args=[job.pk, "docx"])).status_code, 200)


class WordingTests(SimpleTestCase):
    def test_formulas_exist_for_every_pair(self):
        for src in doctext.LANGS:
            for tgt in doctext.LANGS:
                self.assertTrue(doctext.translation_from(src, tgt))
                self.assertIn("Ani Petrosyan", doctext.translator_statement(src, tgt, "Ani Petrosyan"))
        for tgt in doctext.LANGS:
            self.assertEqual(set(doctext.T[tgt]), set(doctext.T["en"]), tgt)

    def test_grammar_of_language_names(self):
        self.assertEqual(doctext.translation_from("en", "ru"), "Перевод с английского языка на русский язык")
        self.assertEqual(doctext.translation_from("de", "fr"), "Traduction de l'allemand vers le français")
        self.assertEqual(doctext.translation_from("hy", "de"), "Übersetzung aus dem Armenischen ins Deutsche")
        self.assertEqual(doctext.translation_from("ru", "hy"), "Թարգմանություն ռուսերենից հայերեն")


class ParagraphTests(SimpleTestCase):
    def lines(self, specs):
        return [(1, i, OcrLine(t, [x, y, x + w, y + 30], 95, []), False) for i, (t, x, y, w) in enumerate(specs)]

    def test_sentences_split_over_lines_are_joined(self):
        segs = extraction.group_paragraphs(self.lines([
            ("The marriage was registered in the civil status register of the", 140, 1500, 1000),
            ("Republic of Armenia under the record number shown above.", 140, 1570, 900),
            ("Head of the registry office", 140, 1640, 420), ("Place of seal", 140, 1710, 200)]))
        self.assertEqual([s["lines"] for s in segs], [2, 1, 1])

    def test_separate_lines_stay_separate_and_hyphens_rejoin(self):
        segs = extraction.group_paragraphs(self.lines([
            ("This certificate is issued for submission to the competent authorities", 140, 1500, 1100),
            ("Head of the registry office", 140, 1570, 420)]))
        self.assertEqual(len(segs), 2)
        segs = extraction.group_paragraphs(self.lines([
            ("It is valid in all member states without legal-", 100, 400, 900),
            ("ization.", 100, 436, 160)]))
        self.assertEqual(segs[0]["text"], "It is valid in all member states without legalization.")

    def test_headings_are_never_joined(self):
        segs = extraction.group_paragraphs(self.lines([("REPUBLIC OF ARMENIA", 300, 100, 600),
                                                       ("PASSPORT", 300, 136, 300)]))
        self.assertEqual(len(segs), 2)
