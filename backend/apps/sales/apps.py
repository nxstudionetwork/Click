from django.apps import AppConfig


class SalesConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.sales"
    label = "sales"
    verbose_name = "Business OS · Sales & Commerce"

    def ready(self):
        from apps.access import defaults as access_defaults
        from apps.finance import ledger

        from . import core, integrations  # noqa: F401  (approval hooks, search, AI, alerts)
        from .defaults import SERIES, install

        for k, v in SERIES.items():
            ledger.SERIES.setdefault(k, v)
        if install not in access_defaults.INSTALLERS:
            access_defaults.INSTALLERS.append(install)
