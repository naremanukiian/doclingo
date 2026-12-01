from django.test import SimpleTestCase
from PIL import Image, ImageOps

from documents.services import mrz, samples, vision


class VisionTests(SimpleTestCase):
    def test_finds_document_in_photo(self):
        photo = ImageOps.grayscale(samples.phone_photo(samples.passport()[0]))
        out, info = vision.clean(photo)
        self.assertTrue(info["perspective"])
        self.assertLess(out.width, photo.width)   # background cropped away

    def test_estimates_skew(self):
        import numpy as np
        page = ImageOps.grayscale(samples.birth_certificate())
        tilted = page.rotate(4, expand=True, fillcolor=255)
        angle = vision.estimate_skew(np.array(tilted))
        self.assertAlmostEqual(abs(angle), 4, delta=0.6)

    def test_clean_scan_is_left_alone(self):
        img = Image.new("L", (800, 600), 255)
        out, info = vision.clean(img)
        self.assertFalse(info["perspective"])
        self.assertEqual(info["skew"], 0.0)


class MrzRepairTests(SimpleTestCase):
    def test_check_digit_repairs_ocr_confusions(self):
        self.assertEqual(mrz.repair("ANO123456", "4"), "AN0123456")
        self.assertEqual(mrz.repair("L8989O2C3", "6"), "L898902C3")
        self.assertEqual(mrz.repair("XXXXXXXXX", "1"), "XXXXXXXXX")   # nothing confusable -> unchanged

    def test_td1_specimen(self):
        r = mrz.parse_td1("I<UTOD231458907<<<<<<<<<<<<<<<", "7408122F1204159UTO<<<<<<<<<<<6",
                          "ERIKSSON<<ANNA<MARIA<<<<<<<<<<")
        self.assertTrue(r.valid)
        self.assertEqual((r.document_number, r.given_names), ("D23145890", "ANNA MARIA"))
