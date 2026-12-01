"""Machine-translation engines (HTTP mocked): MyMemory, Claude, Google, failover, caching, retranslate, autosave."""
import json
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse

from documents.models import TranslationMemory
from documents.services import translators as T
from documents.tests.test_pipeline import MEDIA, SYNC, Base


def resp(status=200, body=None, text=""):
    r = mock.Mock(status_code=status, text=text or json.dumps(body or {}))
    r.json.return_value = body or {}
    r.raise_for_status.return_value = None
    return r


class EngineUnitTests(TestCase):
    def test_mymemory_uses_locales_and_detects_quota(self):
        ok = resp(body={"responseStatus": 200, "responseData": {"translatedText": "Լուսանկար", "match": 0.9}})
        with mock.patch.object(T.requests, "get", return_value=ok) as get:
            out = T.MyMemoryTranslator().translate_batch(["Photo"], "en", "hy")
        self.assertEqual(out[0].text, "Լուսանկար")
        self.assertEqual(get.call_args.kwargs["params"]["langpair"], "en-GB|hy-AM")
        quota = resp(body={"responseStatus": 429, "responseData": {"translatedText": "MYMEMORY WARNING: YOU USED ALL"}})
        with mock.patch.object(T.requests, "get", return_value=quota), self.assertRaises(T.EngineError):
            T.MyMemoryTranslator().translate_batch(["Photo"], "en", "hy")

    def test_claude_batches_and_parses_json(self):
        body = {"content": [{"type": "text", "text": '["Լուսանկար", "Ստորագրություն"]'}]}
        with mock.patch.object(T.requests, "post", return_value=resp(body=body)) as post:
            out = T.ClaudeTranslator("sk-test").translate_batch(["Photo", "Signature"], "en", "hy")
        self.assertEqual([o.text for o in out], ["Լուսանկար", "Ստորագրություն"])
        call = post.call_args.kwargs
        self.assertEqual(call["headers"]["x-api-key"], "sk-test")
        self.assertEqual(call["json"]["model"], "claude-sonnet-5-5")
        self.assertIn("sworn translator", call["json"]["messages"][0]["content"])

    def test_claude_wrong_length_is_an_error(self):
        body = {"content": [{"type": "text", "text": '["only one"]'}]}
        with mock.patch.object(T.requests, "post", return_value=resp(body=body)), self.assertRaises(T.EngineError):
            T.ClaudeTranslator("k").translate_batch(["a", "b"], "en", "fr")

    def test_chain_fails_over_and_caches(self):
        claude_fail = resp(status=529, text="overloaded")
        mm = resp(body={"responseStatus": 200, "responseData": {"translatedText": "Spécimen", "match": 0.95}})
        cfg = {**SYNC, "TRANSLATOR": "auto", "ANTHROPIC_API_KEY": "k", "CLAUDE_MODEL": "claude-haiku-5-5",
               "GOOGLE_TRANSLATE_API_KEY": "", "MYMEMORY_EMAIL": ""}
        with override_settings(DOCLINGO=cfg):
            tr = T.get_translator()
            self.assertEqual(tr.name, "claude+mymemory")
            with mock.patch.object(T.requests, "post", return_value=claude_fail), \
                    mock.patch.object(T.requests, "get", return_value=mm) as get:
                first = tr.translate_batch(["SPECIMEN", "Republic of Armenia"], "en", "fr")
            self.assertEqual(first[0].text, "SPÉCIMEN")                     # caps restored
            self.assertEqual(get.call_args.kwargs["params"]["q"], "Specimen")  # sent in sentence case
            self.assertEqual(first[1].method, "glossary")                  # glossary never hits the API
            with mock.patch.object(T.requests, "get") as get2, mock.patch.object(T.requests, "post") as post2:
                second = tr.translate_batch(["SPECIMEN"], "en", "fr")
            self.assertEqual((second[0].text, second[0].method), ("SPÉCIMEN", "mt:cache"))
            get2.assert_not_called(); post2.assert_not_called()

    def test_everything_down_falls_back_to_glossary(self):
        cfg = {**SYNC, "TRANSLATOR": "auto"}
        with override_settings(DOCLINGO=cfg), mock.patch.object(T.requests, "get", side_effect=ConnectionError("offline")):
            out = T.get_translator().translate_batch(["Something unusual"], "en", "hy")
        self.assertEqual(out[0].method, "untranslated")
        self.assertTrue(out[0].needs_review)

    def test_google(self):
        body = {"data": {"translations": [{"translatedText": "R&eacute;publique"}]}}
        with mock.patch.object(T.requests, "post", return_value=resp(body=body)):
            self.assertEqual(T.GoogleCloudTranslator("g").translate_batch(["Republic"], "en", "fr")[0].text,
                             "République")


@override_settings(MEDIA_ROOT=MEDIA, DOCLINGO={**SYNC, "TRANSLATOR": "auto"})
class EndToEndWithEngine(Base):
    def test_free_text_is_machine_translated_and_retranslate_autosave_work(self):
        def fake_get(url, params, timeout):
            return resp(body={"responseStatus": 200,
                              "responseData": {"translatedText": "[hy] " + params["q"], "match": 0.95}})
        with mock.patch.object(T.requests, "get", side_effect=fake_get):
            job = self.submit("marriage", "png", target="hy")
            photo = job.blocks.get(source_text__startswith="The marriage was registered")
            self.assertEqual(photo.line_count, 2)                    # two OCR lines sent as one sentence
            self.assertTrue(photo.target_text.startswith("[hy] The marriage was registered"))
            self.assertEqual(photo.translation_method, "mt:mymemory")
            self.assertTrue(TranslationMemory.objects.filter(scope="mt-cache",
                                                             source_text__startswith="The marriage").exists())

            self.act(self.translator, job, "claim_translation")
            r = self.client.post(reverse("job_retranslate", args=[job.pk]), {"item": f"block-{photo.id}"})
            self.assertTrue(r.json()["text"].startswith("[hy] The marriage"))
            names = job.fields.get(key="spouse_1_name")
            r = self.client.post(reverse("job_retranslate", args=[job.pk]), {"item": f"field-{names.id}"})
            self.assertEqual(r.status_code, 400)   # names are transliterated, never machine-translated

        # autosave endpoint answers JSON with the new review state
        r = self.client.post(reverse("job_edit", args=[job.pk]), {f"block-{photo.id}": "Լուսանկար"},
                             HTTP_X_REQUESTED_WITH="fetch")
        state = r.json()
        self.assertEqual(state["saved"], 1)
        self.assertEqual(state["items"][f"block-{photo.id}"]["text"], "Լուսանկար")
        self.assertIn("flagged_count", state)
