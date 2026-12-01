import os

from django import forms
from django.utils.translation import gettext as _, gettext_lazy as _l

from .models import LANGUAGES, Priority
from .services.taxonomy import type_choices

ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp", ".bmp"}
MAX_BYTES = 20 * 1024 * 1024


class UploadForm(forms.Form):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)

    file = forms.FileField(label=_l("Document"), help_text=_l("PDF, PNG, JPG or TIFF, up to 20 MB"))
    source_lang = forms.ChoiceField(choices=LANGUAGES, initial="en", label=_l("Document language"))
    target_lang = forms.ChoiceField(choices=LANGUAGES, initial="hy", label=_l("Translate into"))
    requested_type = forms.ChoiceField(choices=type_choices, initial="auto", required=False, label=_l("Document type"))
    priority = forms.ChoiceField(choices=Priority.choices, initial="standard", required=False, label=_l("Turnaround"))
    client_reference = forms.CharField(max_length=120, required=False, widget=forms.TextInput(attrs={"autocomplete": "off"}), label=_l("Client / case reference"))

    def clean_file(self):
        f = self.cleaned_data["file"]
        ext = os.path.splitext(f.name)[1].lower()
        if ext not in ALLOWED_EXT:
            raise forms.ValidationError(_("This file type (%s) can't be read. Use PDF, JPG, PNG or TIFF.") % (ext or "?"))
        if f.size > MAX_BYTES:
            raise forms.ValidationError(_("This file is larger than 20 MB."))
        return f

    def clean(self):
        data = super().clean()
        if data.get("source_lang") and data.get("source_lang") == data.get("target_lang"):
            raise forms.ValidationError(_("Choose two different languages."))
        return data
