"""makemessages that also extracts ``_l("…")`` (the project's alias for gettext_lazy).

Without this, lazy labels such as workflow action names and form labels never reach the .po catalogs
and stay in English in the Armenian and Russian interfaces.
"""
from django.core.management.commands import makemessages


class Command(makemessages.Command):
    xgettext_options = makemessages.Command.xgettext_options + ["--keyword=_l"]
