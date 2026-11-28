from django.apps import AppConfig


class CrmConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.crm"
    label = "crm"
    verbose_name = "Business OS · Customer / CRM"

    def ready(self):
        from apps.access import defaults as access_defaults
        from apps.finance import ledger

        from . import core, integrations  # noqa: F401  (merge approval hook, search, AI, alerts)
        from .defaults import SERIES, install

        for k, v in SERIES.items():
            ledger.SERIES.setdefault(k, v)
        if install not in access_defaults.INSTALLERS:
            access_defaults.INSTALLERS.append(install)
