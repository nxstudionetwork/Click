from django.apps import AppConfig


class BiConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.bi"
    label = "bi"
    verbose_name = "Business OS · Analytics & BI"

    def ready(self):
        from apps.access import defaults as access_defaults
        from apps.finance import ledger

        from . import core, integrations, semantic  # noqa: F401  (semantic layer, approval hooks, search, AI, alerts)
        from .defaults import install

        for k, v in core.SERIES.items():
            ledger.SERIES.setdefault(k, v)
        if install not in access_defaults.INSTALLERS:
            access_defaults.INSTALLERS.append(install)
