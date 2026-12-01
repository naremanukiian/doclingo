"""Plain-language labels for internal codes shown in the interface."""
from django import template
from django.utils.translation import get_language, gettext as _, gettext_lazy

register = template.Library()

EXTRACTION = {
    "anchor": gettext_lazy("Read next to its label"),
    "anchor+mrz": gettext_lazy("Confirmed by the machine-readable zone"),
    "anchor→mrz": gettext_lazy("Corrected using the machine-readable zone"),
    "mrz": gettext_lazy("Taken from the machine-readable zone"),
    "anchor~fuzzy": gettext_lazy("Label read approximately"), "missing": gettext_lazy("Not found on the page"),
    "manual": gettext_lazy("Entered by hand"),
}
TRANSLATION = {
    "transliteration": gettext_lazy("Transliterated"), "date": gettext_lazy("Date rewritten"),
    "verbatim": gettext_lazy("Copied as is"), "vocabulary": gettext_lazy("Standard term"),
    "glossary": gettext_lazy("Legal glossary"), "glossary-partial": gettext_lazy("Partly from glossary"),
    "glossary+transliteration": gettext_lazy("Glossary and transliteration"),
    "tm": gettext_lazy("Translation memory"), "tm-fuzzy": gettext_lazy("Similar past translation"),
    "untranslated": gettext_lazy("Needs translating"), "unit": gettext_lazy("Unit converted"),
    "none": gettext_lazy("Empty"), "edited": gettext_lazy("Corrected by reviewer"),
}
ACTIONS = {
    "submitted": gettext_lazy("uploaded the document"), "processed": gettext_lazy("read and translated the document"),
    "claim_translation": gettext_lazy("started translation review"),
    "release_translation": gettext_lazy("released translation review"),
    "submit_to_notary": gettext_lazy("sent it to a notary"), "claim_notary": gettext_lazy("started certification"),
    "release_notary": gettext_lazy("released certification"),
    "request_changes": gettext_lazy("returned it to the translator"),
    "approve": gettext_lazy("certified and signed"), "reject": gettext_lazy("rejected the document"),
    "reprocess": gettext_lazy("re-ran the pipeline"), "revoke": gettext_lazy("revoked the certificate"),
    "edited": gettext_lazy("edited the translation"), "downloaded": gettext_lazy("downloaded a copy"),
    "pipeline_error": gettext_lazy("hit a processing error"),
    "purged": gettext_lazy("deleted the source files (retention)"),
}
# what a client sees in their activity list: whole sentences, no internal steps
CLIENT_ACTIONS = {
    "submitted": gettext_lazy("You uploaded the document"),
    "processed": gettext_lazy("Text read and machine-translated"),
    "claim_translation": gettext_lazy("A sworn translator started checking it"),
    "submit_to_notary": gettext_lazy("Translator finished; sent to a notary"),
    "claim_notary": gettext_lazy("A notary started the certification"),
    "request_changes": gettext_lazy("The notary asked the translator for corrections"),
    "approve": gettext_lazy("Certified and signed by the notary"),
    "reject": gettext_lazy("The document couldn't be certified"),
    "revoke": gettext_lazy("The certificate was revoked"),
    "pipeline_error": gettext_lazy("The file couldn't be read"),
    "purged": gettext_lazy("Your original was deleted after the retention period"),
}
STAGES = [("render", gettext_lazy("Open file"), "#7F959C"), ("ocr", gettext_lazy("Straighten and read"), "#2EB8A0"),
          ("classify", gettext_lazy("Classify"), "#A98CF0"), ("extract", gettext_lazy("Extract fields"), "#E8C66A"),
          ("translate", gettext_lazy("Translate"), "#14313D")]
TONES = {"queued": "busy", "processing": "busy", "approved": "ok", "failed": "bad", "rejected": "bad",
         "revoked": "bad"}


@register.filter
def extraction_label(code):
    return EXTRACTION.get(code, code or "")


@register.filter
def translation_label(code):
    if code and code.startswith("mt:"):
        return _("Machine translation (%s)") % code[3:]
    return TRANSLATION.get(code, code or "")


@register.filter
def action_label(code):
    return ACTIONS.get(code, (code or "").replace("_", " "))


@register.filter
def client_visible(code):
    return code in CLIENT_ACTIONS


@register.filter
def client_action_label(code):
    return CLIENT_ACTIONS.get(code, "")


@register.filter
def status_tone(status):
    """busy (machine working), wait (with a person), ok, bad — drives colour and icon."""
    return TONES.get(status, "wait")


@register.filter
def schema_title(schema):
    """A document type's name in the interface language."""
    lang = (get_language() or "en")[:2]
    return schema.titles.get(lang) or schema.titles.get("en", "")


@register.simple_tag
def timing_segments(metrics):
    t = (metrics or {}).get("timings_ms", {})
    total = sum(t.get(k, 0) for k, _l, _c in STAGES) or 1
    return [{"label": label, "ms": t.get(k, 0), "pct": round(100 * t.get(k, 0) / total, 2), "color": color}
            for k, label, color in STAGES if t.get(k)]
