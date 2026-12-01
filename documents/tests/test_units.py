"""Fast unit tests — no Tesseract, no database."""
from datetime import date
from unittest import mock

from django.test import SimpleTestCase, TestCase, override_settings
from PIL import Image

from documents.services import extraction, mrz
from documents.services.normalize import (format_area, format_date, parse_area, parse_country, parse_date,
                                          parse_sex, transliterate)
from documents.services.ocr import OcrLine, OcrPage
from documents.services.pipeline import translate_value
from documents.services.taxonomy import SCHEMAS
from documents.services.translators import GlossaryFirst, LibreTranslateTranslator, OfflineTranslator


class DateTests(SimpleTestCase):
    def test_parses_many_layouts_and_languages(self):
        d = date(1999, 3, 14)
        for text in ["14 MAR 1999", "14 March 1999", "14.03.1999", "1999-03-14", "14/03/1999", "14 mars 1999",
                     "14. März 1999", "14 марта 1999 г.", "14 մարտի 1999 թ.", "14 MAR/MARS 99", "14 ՄԱՐ/MAR 1999"]:
            with self.subTest(text=text):
                self.assertEqual(parse_date(text), d)

    def test_rejects_garbage(self):
        self.assertIsNone(parse_date("31.02.2001"))
        self.assertIsNone(parse_date("no date here"))

    def test_target_formats(self):
        d = date(2031, 2, 1)
        self.assertEqual(format_date(d, "en"), "1 February 2031")
        self.assertEqual(format_date(d, "fr"), "1er février 2031")
        self.assertEqual(format_date(d, "de"), "1. Februar 2031")
        self.assertEqual(format_date(d, "ru"), "1 февраля 2031 г.")
        self.assertEqual(format_date(d, "hy"), "1 փետրվարի 2031 թ.")


class TransliterationTests(SimpleTestCase):
    def test_armenian_to_latin(self):
        self.assertEqual(transliterate("Նարե Մանուկյան", "en"), ("Nare Manukyan", True))
        self.assertEqual(transliterate("Երևան", "fr")[0], "Yerevan")
        self.assertEqual(transliterate("Ոսկանյան", "en")[0], "Voskanyan")

    def test_russian_icao(self):
        self.assertEqual(transliterate("Юлия Щербакова", "en")[0], "Iuliia Shcherbakova")

    def test_latin_to_armenian_is_flagged(self):
        text, exact = transliterate("ANI PETROSYAN", "hy")
        self.assertEqual(text, "Անի Պետրոսյան")
        self.assertFalse(exact)

    def test_latin_names_are_not_translated(self):
        self.assertEqual(transliterate("PETROSYAN", "fr"), ("Petrosyan", True))


class VocabularyTests(SimpleTestCase):
    def test_sex(self):
        for raw, code in [("F", "F"), ("M/Ա", "M"), ("Male", "M"), ("жен", "F"), ("Իգական", "F"), ("weiblich", "F")]:
            self.assertEqual(parse_sex(raw), code)

    def test_country(self):
        self.assertEqual(parse_country("ARMENIAN"), "ARM")
        self.assertEqual(parse_country("ARM"), "ARM")
        self.assertEqual(parse_country("Российская Федерация"), "RUS")
        self.assertIsNone(parse_country("Atlantis"))

    def test_area(self):
        self.assertEqual(parse_area("84,6 кв. м"), 84.6)
        self.assertEqual(format_area(84.6, "fr"), "84,6 m²")
        self.assertEqual(format_area(84.0, "hy"), "84 քմ")

    def test_translate_value_by_kind(self):
        self.assertEqual(translate_value("id", "AR1234567", "en", "hy")[0], "AR1234567")
        self.assertEqual(translate_value("date", "05.07.2001", "en", "de")[0], "5. Juli 2001")
        self.assertEqual(translate_value("country", "ARMENIAN", "en", "ru")[0], "Армения")
        self.assertIsNone(translate_value("text", "anything", "en", "fr")[0])  # goes to MT
        text, _, review, _ = translate_value("place", "Yerevan, Kentron, Abovyan Street 12", "en", "hy")
        self.assertEqual(text, "Երևան, Կենտրոն, Աբովյան փողոց 12")
        self.assertTrue(review)


class MrzTests(SimpleTestCase):
    def test_icao_specimen_check_digits(self):
        # ICAO Doc 9303 specimen: document number L898902C3 has check digit 6
        self.assertEqual(mrz.check_digit("L898902C3"), "6")
        self.assertEqual(mrz.check_digit("740812"), "2")

    def test_icao_specimen_parses(self):
        r = mrz.parse_td3("P<UTOERIKSSON<<ANNA<MARIA<<<<<<<<<<<<<<<<<<<",
                          "L898902C36UTO7408122F1204159ZE184226B<<<<<10")
        self.assertTrue(r.valid, r.checks)
        self.assertEqual((r.surname, r.given_names, r.sex), ("ERIKSSON", "ANNA MARIA", "F"))
        self.assertEqual(r.date_of_birth, date(1974, 8, 12))

    def test_roundtrip_and_ocr_confusions(self):
        l1, l2 = mrz.build_td3("PETROSYAN", "ANI", "AR1234567", "ARM", "ARM", date(1999, 3, 14), "F",
                               date(2031, 2, 1))
        self.assertTrue(mrz.parse_td3(l1, l2).valid)
        damaged = l2.replace("990314", "99O3l4")  # O/0 and l/1 confusions in a numeric field
        self.assertTrue(mrz.parse_td3(l1, damaged).checks["date_of_birth"])
        tampered = l2[:13] + "990315" + l2[19:]
        self.assertFalse(mrz.parse_td3(l1, tampered).checks["date_of_birth"])


def _line(text, x, y, h=30, conf=95.0):
    words, cx = [], x
    for w in text.split():
        width = 18 * len(w)
        words.append({"text": w, "bbox": [cx, y, cx + width, y + h], "conf": conf})
        cx += width + 15
    return OcrLine(text=text, bbox=[x, y, cx - 15, y + h], conf=conf, words=words)


class ExtractionTests(SimpleTestCase):
    def page(self, lines):
        return OcrPage(number=1, image=Image.new("RGB", (1600, 1200), "white"), lines=lines)

    def test_bilingual_labels_and_same_line_values(self):
        p = self.page([
            _line("Surname / Nom: SMITH", 500, 200),
            _line("Given names / Prénoms: JOHN PAUL", 500, 260),
            _line("Sex: M Date of birth: 01 JAN 1990", 500, 320),
        ])
        res = extraction.extract([p], "passport", "fr")
        self.assertEqual(res.fields["surname"].value, "SMITH")
        self.assertEqual(res.fields["given_names"].value, "JOHN PAUL")
        self.assertEqual(res.fields["sex"].value, "M")
        self.assertEqual(res.fields["date_of_birth"].value, "01 JAN 1990")

    def test_label_above_value_with_two_columns(self):
        p = self.page([
            _line("Date of birth", 560, 560), _line("Sex", 1100, 562),
            _line("14 MAR 1999", 562, 600), _line("F", 1102, 600),
        ])
        p.lines.sort(key=lambda ln: (ln.bbox[1], ln.bbox[0]))
        res = extraction.extract([p], "passport", "en")
        self.assertEqual(res.fields["date_of_birth"].value, "14 MAR 1999")
        self.assertEqual(res.fields["sex"].value, "F")

    def test_classification_uses_keywords_and_fields(self):
        p = self.page([_line("CERTIFICATE OF BIRTH", 300, 100), _line("Father: Aram Hakobyan", 100, 400),
                       _line("Mother: Lilit Hakobyan", 100, 460), _line("Date of birth: 05.07.2001", 100, 520)])
        slug, score, _ = extraction.classify([p], "en")
        self.assertEqual(slug, "birth_certificate")
        slug, _, _ = extraction.classify([self.page([_line("Shopping list: milk, bread", 100, 100)])], "en")
        self.assertEqual(slug, "generic")

    def test_required_missing_fields_are_reported(self):
        res = extraction.extract([self.page([_line("Owner: Narek Sargsyan", 100, 300)])], "property_deed", "en")
        self.assertEqual(res.fields["owner_name"].value, "Narek Sargsyan")
        self.assertIn("Required field not found", res.fields["cadastral_number"].flags)

    def test_every_schema_has_labels_in_all_languages(self):
        for schema in SCHEMAS.values():
            for f in schema.fields:
                self.assertEqual(set(f.labels), {"en", "hy", "ru", "fr", "de"}, f.key)


class TranslatorTests(TestCase):
    def test_glossary_first_and_untranslated_flag(self):
        t = GlossaryFirst(OfflineTranslator())
        out = t.translate_batch(["Republic of Armenia", "Civil Registry Office", "Something unusual"], "en", "hy")
        self.assertEqual(out[0].text, "Հայաստանի Հանրապետություն")
        self.assertEqual(out[1].method, "glossary")
        self.assertEqual(out[2].method, "untranslated")
        self.assertTrue(out[2].needs_review)

    @override_settings()
    def test_engine_failure_falls_back_to_glossary(self):
        engine = LibreTranslateTranslator("http://127.0.0.1:9")
        with mock.patch("documents.services.translators.requests.post", side_effect=ConnectionError("down")):
            out = GlossaryFirst(engine).translate_batch(["Head of the registry office", "Other words"], "en", "fr")
        self.assertEqual(out[0].text, "Officier de l'état civil")
        self.assertEqual(out[1].method, "untranslated")

    def test_engine_used_for_non_glossary_text(self):
        engine = LibreTranslateTranslator("http://lt")
        resp = mock.Mock(**{"json.return_value": {"translatedText": ["Bonjour"]}, "raise_for_status.return_value": None})
        with mock.patch("documents.services.translators.requests.post", return_value=resp) as post:
            out = GlossaryFirst(engine).translate_batch(["Passport", "Hello"], "en", "fr")
        self.assertEqual([o.text for o in out], ["Passeport", "Bonjour"])
        self.assertEqual(post.call_args.kwargs["json"]["q"], ["Hello"])
