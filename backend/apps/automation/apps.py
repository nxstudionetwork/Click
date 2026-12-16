from django.apps import AppConfig


class AutomationConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.automation"
    label = "automation"
    verbose_name = "Business OS · AI & Automation"

    def ready(self):
        from apps.access import defaults as access_defaults
        from apps.finance import ledger

        from . import core, integrations  # noqa: F401  (approval hooks, search, AI tools, alerts)
        from .defaults import install

        for k, v in core.SERIES.items():
            ledger.SERIES.setdefault(k, v)
        if install not in access_defaults.INSTALLERS:
            access_defaults.INSTALLERS.append(install)
