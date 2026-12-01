"""Pluggable machine-translation backends.

Every backend returns ``TranslationResult`` objects so the pipeline can
record *how* each string was produced (glossary, MT engine, untranslated)
and flag anything a notary must look at.
"""
import json
import logging
import re
from dataclasses import dataclass

import requests
from django.conf import settings

from . import glossary

logger = logging.getLogger(__name__)


@dataclass
class TranslationResult:
    text: str
    method: str          # glossary | mt:<engine> | untranslated | verbatim
    needs_review: bool = False


class Translator:
    name = "base"
    supported = {"en", "hy", "ru", "fr", "de"}

    def translate_batch(self, texts, source, target, context=None):  # pragma: no cover - interface
        raise NotImplementedError

    def supports(self, source, target):
        return source in self.supported and target in self.supported


class OfflineTranslator(Translator):
    """Glossary-only translator. Works without network; unknown text is left for the reviewer."""
    name = "offline"

    def translate_batch(self, texts, source, target, context=None):
        out = []
        for t in texts:
            hit = glossary.lookup(t, source, target)
            if hit:
                out.append(TranslationResult(hit, "glossary"))
                continue
            replaced, n = apply_glossary_inline(t, source, target)
            if n:
                out.append(TranslationResult(replaced, "glossary-partial", needs_review=True))
            else:
                out.append(TranslationResult(t, "untranslated", needs_review=True))
        return out


class LibreTranslateTranslator(Translator):
    """Self-hostable open-source MT (https://libretranslate.com). Armenian is not in the default Argos models."""
    name = "libretranslate"
    supported = {"en", "ru", "fr", "de"}

    def __init__(self, url, api_key=""):
        self.url = url.rstrip("/")
        self.api_key = api_key

    def translate_batch(self, texts, source, target, context=None):
        payload = {"q": texts, "source": source, "target": target, "format": "text"}
        if self.api_key:
            payload["api_key"] = self.api_key
        r = requests.post(f"{self.url}/translate", json=payload, timeout=60)
        r.raise_for_status()
        data = r.json()["translatedText"]
        data = data if isinstance(data, list) else [data]
        return [TranslationResult(t, f"mt:{self.name}") for t in data]


LOCALES = {"en": "en-GB", "hy": "hy-AM", "ru": "ru-RU", "fr": "fr-FR", "de": "de-DE"}
LANG_NAMES = {"en": "English", "hy": "Armenian", "ru": "Russian", "fr": "French", "de": "German"}


class EngineError(Exception):
    """The engine could not translate (quota, network, auth); the chain moves on to the next engine."""


class MyMemoryTranslator(Translator):
    """Free public API (https://mymemory.translated.net). Works without a key and supports Armenian.

    Anonymous use allows about 5,000 characters a day; setting MYMEMORY_EMAIL raises it to about 50,000.
    """
    name = "mymemory"
    URL = "https://api.mymemory.translated.net/get"

    def __init__(self, email="", workers=4):
        self.email = email
        self.workers = workers

    def _one(self, text, source, target):
        params = {"q": text[:500], "langpair": f"{LOCALES[source]}|{LOCALES[target]}"}
        if self.email:
            params["de"] = self.email
        r = requests.get(self.URL, params=params, timeout=25)
        r.raise_for_status()
        data = r.json()
        status = int(data.get("responseStatus") or 200)
        out = (data.get("responseData") or {}).get("translatedText") or ""
        if status != 200 or not out or "MYMEMORY WARNING" in out.upper() or "QUERY LENGTH LIMIT" in out.upper():
            raise EngineError(f"MyMemory: {data.get('responseDetails') or out or status}")
        match = float((data.get("responseData") or {}).get("match") or 0)
        return TranslationResult(out, f"mt:{self.name}", needs_review=match < 0.7)

    def translate_batch(self, texts, source, target, context=None):
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=self.workers) as pool:
            return list(pool.map(lambda t: self._one(t, source, target), texts))


class ClaudeTranslator(Translator):
    """Claude via the Anthropic Messages API — legal-register translation with document context.

    Set ANTHROPIC_API_KEY (and optionally DOCLINGO_CLAUDE_MODEL, default claude-sonnet-5-5).
    """
    name = "claude"
    URL = "https://api.anthropic.com/v1/messages"
    BATCH = 60

    def __init__(self, api_key, model="claude-sonnet-5-5"):
        self.api_key, self.model = api_key, model

    def _prompt(self, texts, source, target, context=None):
        context = context or {}
        doc = context.get("document_type") or "official civil document"
        terms = glossary.terms_in(texts + list(context.get("other_text", [])), source, target)
        parts = [
            f"You are a sworn translator preparing a certified translation of a {doc} from {LANG_NAMES[source]} "
            f"into {LANG_NAMES[target]}. The translation will be signed by you and certified by a notary, "
            "then submitted to government authorities.",
            "",
            "Rules:",
            "- Formal legal register. Use the official names of institutions, offices and administrative units "
            f"as they are used in {LANG_NAMES[target]}-language official documents.",
            "- Personal names and street names are transliterated with the official convention of the target "
            "language, never translated.",
            "- Copy document numbers, codes, dates written in digits and machine-readable text exactly.",
            "- Translate meaning only: add nothing, omit nothing, explain nothing. Keep UPPER CASE where the "
            "source uses it.",
            "- A string may be a heading, a field label, a stamp or a paragraph; translate it as that kind of "
            "text would read on the printed document.",
            "- If a string is OCR noise with no meaning, return it unchanged.",
        ]
        if terms:
            parts += ["", "Required terminology (use exactly these renderings):"]
            parts += [f"- {a} → {b}" for a, b in terms[:60]]
        other = [t for t in context.get("other_text", []) if t and t not in texts][:120]
        if other:
            parts += ["", "Other text on the same document, for context only (do not translate it):",
                      json.dumps(other, ensure_ascii=False)]
        parts += ["", "Translate each string of this JSON array. Answer with only a JSON array of the translated "
                      "strings, same length and order:", json.dumps(texts, ensure_ascii=False)]
        return "\n".join(parts)

    def _call(self, texts, source, target, context=None):
        r = requests.post(self.URL, timeout=120, headers={
            "x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={"model": self.model, "max_tokens": 8000,
                  "messages": [{"role": "user", "content": self._prompt(texts, source, target, context)}]})
        if r.status_code >= 400:
            raise EngineError(f"Claude API {r.status_code}: {r.text[:200]}")
        text = "".join(b.get("text", "") for b in r.json().get("content", []) if b.get("type") == "text")
        m = re.search(r"\[.*\]", text, re.S)
        try:
            out = json.loads(m.group(0) if m else text)
        except (json.JSONDecodeError, AttributeError) as exc:
            raise EngineError(f"Claude returned unparseable output: {exc}")
        if not isinstance(out, list) or len(out) != len(texts):
            raise EngineError("Claude returned a different number of strings")
        return [TranslationResult(str(t), f"mt:{self.name}") for t in out]

    def translate_batch(self, texts, source, target, context=None):
        out = []
        for i in range(0, len(texts), self.BATCH):
            out += self._call(texts[i:i + self.BATCH], source, target, context)
        return out


class GoogleCloudTranslator(Translator):
    """Google Cloud Translation API v2 with an API key (GOOGLE_TRANSLATE_API_KEY). Supports Armenian."""
    name = "google"
    URL = "https://translation.googleapis.com/language/translate/v2"

    def __init__(self, api_key):
        self.api_key = api_key

    def translate_batch(self, texts, source, target, context=None):
        r = requests.post(self.URL, params={"key": self.api_key}, timeout=60,
                          json={"q": texts, "source": source, "target": target, "format": "text"})
        if r.status_code >= 400:
            raise EngineError(f"Google Translate {r.status_code}: {r.text[:200]}")
        import html
        return [TranslationResult(html.unescape(t["translatedText"]), f"mt:{self.name}")
                for t in r.json()["data"]["translations"]]


class ChainTranslator(Translator):
    """Tries each engine in order; if one fails (quota, network, unsupported language) the next one is used."""

    def __init__(self, engines):
        self.engines = engines
        self.name = "+".join(e.name for e in engines) or "offline"
        self.last_errors = []

    def supports(self, source, target):
        return any(e.supports(source, target) for e in self.engines)

    def translate_batch(self, texts, source, target, context=None):
        self.last_errors = []
        for engine in self.engines:
            if not engine.supports(source, target):
                continue
            try:
                return engine.translate_batch(texts, source, target, context=context)
            except Exception as exc:  # network, quota, auth, parsing
                logger.warning("Translation engine %s failed: %s", engine.name, exc)
                self.last_errors.append(f"{engine.name}: {exc}")
        raise EngineError("; ".join(self.last_errors) or "no engine supports this language pair")


class DeepLTranslator(Translator):
    name = "deepl"
    supported = {"en", "ru", "fr", "de"}

    def __init__(self, api_key):
        self.api_key = api_key
        host = "api-free.deepl.com" if api_key.endswith(":fx") else "api.deepl.com"
        self.url = f"https://{host}/v2/translate"

    def translate_batch(self, texts, source, target, context=None):
        tgt = {"en": "EN-GB"}.get(target, target.upper())
        r = requests.post(self.url, headers={"Authorization": f"DeepL-Auth-Key {self.api_key}"},
                          data={"text": texts, "source_lang": source.upper(), "target_lang": tgt}, timeout=60)
        r.raise_for_status()
        return [TranslationResult(t["text"], f"mt:{self.name}") for t in r.json()["translations"]]


def apply_glossary_inline(text, source, target):
    """Replace glossary phrases inside a longer string. Returns (text, n_replacements)."""
    n = 0
    out = text
    for phrase, row in glossary.phrases_for(source):
        if target not in row:
            continue
        rx = re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.IGNORECASE)
        out, k = rx.subn(row[target], out)
        n += k
    return out, n


class GlossaryFirst(Translator):
    """Terminology-controlled wrapper around the engines.

    Order per string: legal glossary -> cached machine translation -> engine(s). Engine output is cached in the
    database so the same line is never paid for twice; if every engine fails, the job still completes with those
    lines flagged for the translator.
    """

    def __init__(self, engine):
        self.engine = engine
        self.offline = OfflineTranslator()
        self.name = engine.name

    def translate_batch(self, texts, source, target, context=None):
        from . import memory
        if not texts:
            return []
        if source == target:
            return [TranslationResult(t, "verbatim") for t in texts]
        results = [None] * len(texts)
        pending = []
        for i, t in enumerate(texts):
            hit = glossary.lookup(t, source, target)
            if hit:
                results[i] = TranslationResult(hit, "glossary")
                continue
            cached = memory.lookup(source, target, "mt-cache", t, fuzzy=False)
            if cached:
                results[i] = TranslationResult(cached[0], "mt:cache")
                continue
            pending.append(i)
        if pending:
            batch = [_case_for_engine(texts[i]) for i in pending]
            if isinstance(self.engine, OfflineTranslator) or not self.engine.supports(source, target):
                translated = self.offline.translate_batch([texts[i] for i in pending], source, target)
            else:
                try:
                    translated = self.engine.translate_batch(batch, source, target, context=context)
                    translated = [_restore_case(texts[i], r) for i, r in zip(pending, translated)]
                    for i, r in zip(pending, translated):
                        if r.text.strip() and r.text.strip() != texts[i].strip():
                            memory.remember(source, target, "mt-cache", texts[i], r.text)
                except Exception as exc:
                    logger.warning("All translation engines failed (%s); using the glossary only", exc)
                    translated = self.offline.translate_batch([texts[i] for i in pending], source, target)
            for i, res in zip(pending, translated):
                results[i] = res
        return results


def _case_for_engine(text):
    """Engines translate ALL-CAPS badly ('REPUBLIC OF ARMENIA'); send sentence case, restore caps after."""
    if text.isupper() and len(text) > 3:
        return text[:1] + text[1:].lower()
    return text


def _restore_case(src, res):
    if src.isupper() and len(src) > 3:
        return TranslationResult(res.text.upper(), res.method, res.needs_review)
    return res


def available_engines(cfg=None):
    cfg = cfg or settings.DOCLINGO
    engines = []
    if cfg.get("ANTHROPIC_API_KEY"):
        engines.append(ClaudeTranslator(cfg["ANTHROPIC_API_KEY"], cfg.get("CLAUDE_MODEL") or "claude-sonnet-5-5"))
    if cfg.get("GOOGLE_TRANSLATE_API_KEY"):
        engines.append(GoogleCloudTranslator(cfg["GOOGLE_TRANSLATE_API_KEY"]))
    if cfg.get("DEEPL_API_KEY"):
        engines.append(DeepLTranslator(cfg["DEEPL_API_KEY"]))
    engines.append(MyMemoryTranslator(cfg.get("MYMEMORY_EMAIL", "")))
    return engines


def get_translator(name=None):
    """'auto' (default): Claude -> Google -> DeepL -> MyMemory, whichever are configured, then the glossary."""
    cfg = settings.DOCLINGO
    name = (name or cfg["TRANSLATOR"]).lower()
    if name == "offline":
        return GlossaryFirst(OfflineTranslator())
    if name == "auto":
        return GlossaryFirst(ChainTranslator(available_engines(cfg)))
    single = {
        "claude": lambda: ClaudeTranslator(cfg.get("ANTHROPIC_API_KEY", ""), cfg.get("CLAUDE_MODEL") or "claude-sonnet-5-5"),
        "google": lambda: GoogleCloudTranslator(cfg.get("GOOGLE_TRANSLATE_API_KEY", "")),
        "deepl": lambda: DeepLTranslator(cfg.get("DEEPL_API_KEY", "")),
        "libretranslate": lambda: LibreTranslateTranslator(cfg["LIBRETRANSLATE_URL"], cfg["LIBRETRANSLATE_API_KEY"]),
        "mymemory": lambda: MyMemoryTranslator(cfg.get("MYMEMORY_EMAIL", "")),
    }.get(name)
    engine = single() if single else MyMemoryTranslator(cfg.get("MYMEMORY_EMAIL", ""))
    # a single named engine still falls back to the free one if it fails
    chain = [engine] + ([MyMemoryTranslator(cfg.get("MYMEMORY_EMAIL", ""))] if engine.name != "mymemory" else [])
    return GlossaryFirst(ChainTranslator(chain))
