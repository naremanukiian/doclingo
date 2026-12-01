"""Template context shared by every page: the viewer's role, command-palette entries and strings for app.js."""
from django.conf import settings
from django.contrib.messages import get_messages
from django.urls import reverse
from django.utils.translation import gettext as _

from .services import workflow


def js_strings():
    """Every sentence app.js can show, in the interface language."""
    return {
        "saving": _("Saving…"), "saved_now": _("Saved just now"), "saved_s": _("Saved %s s ago"),
        "saved_m": _("Saved %s min ago"), "editing": _("Editing…"), "not_saved": _("Not saved — check your connection"),
        "couldnt_save": _("Couldn't save: %s"), "translating": _("Translating…"),
        "new_translation_from": _("New translation from %s. It saves automatically; edit it if needed."),
        "machine_translation": _("Machine translation (%s)"), "corrected": _("Corrected by reviewer"),
        "nothing_left": _("Nothing left to check."), "all_checked": _("Everything is checked. You can send it on now."),
        "left_one": _("item left to check"), "left_many": _("items left to check"),
        "copied": _("Link copied"), "copy_failed": _("Copy failed — select the link manually"),
        "uploading": _("Uploading…"), "reading": _("Reading the document…"), "upload": _("Upload and translate"),
        "upload_failed": _("Upload failed. Check your connection and try again."),
        "bad_type": _("This file type can't be read. Use PDF, JPG, PNG or TIFF."),
        "too_big": _("This file is larger than 20 MB. Export a smaller PDF or take a photo instead."),
        "ready_file": _("%s — ready"), "same_lang": _("Choose two different languages."),
        "waiting_worker": _("Waiting for a worker"), "no_matches": _("No matches. Try a file name or a certificate number."),
        "go_to": _("Go to"), "documents": _("Documents"), "settings": _("Settings"), "verify": _("Verify"),
        "verify_cert": _("Verify certificate %s"), "theme_light": _("Switch to light theme"),
        "theme_dark": _("Switch to dark theme"), "checked": _("checked"), "reason_needed": _("Please write a reason."),
    }


def ui(request):
    user = request.user
    role = "guest"
    if user.is_authenticated:
        role = ("notary" if workflow.has_role(user, "notary")
                else "translator" if workflow.has_role(user, "translator") else "client")
    role_labels = {"notary": _("Notary"), "translator": _("Sworn translator"), "client": _("Client"), "guest": ""}
    actions = [{"label": _("Verify a certificate"), "hint": _("public check"), "href": reverse("verify")}]
    if user.is_authenticated:
        actions = [{"label": _("New translation"), "hint": _("upload"), "href": reverse("new_translation")},
                   {"label": _("My translations") if role == "client" else _("All documents"), "hint": _("list"),
                    "href": reverse("index") + ("" if role == "client" else "?view=all")}] + actions
        if role in ("notary", "translator"):
            actions.insert(0, {"label": _("Review queue"), "hint": _("work"), "href": reverse("review_queue")})
        if user.is_superuser:
            actions.append({"label": _("Administration"), "hint": "admin", "href": "/admin/"})
    msgs = [{"text": str(m), "level": "error" if m.level >= 40 else "success"} for m in get_messages(request)]
    cfg = settings.DOCLINGO
    engine = (_("glossary only") if cfg["TRANSLATOR"] == "offline" else
              "Claude" if cfg.get("ANTHROPIC_API_KEY") else
              "Google Cloud Translation" if cfg.get("GOOGLE_TRANSLATE_API_KEY") else "MyMemory")
    return {
        "ui_version": "5.0",
        "ui_engine": engine,
        "ui_engine_premium": engine in ("Claude", "Google Cloud Translation"),
        "ui_role": role,
        "ui_role_label": role_labels[role],
        "ui_palette": {"signedIn": user.is_authenticated, "actions": actions},
        "ui_messages": msgs,
        "ui_strings": js_strings(),
    }
