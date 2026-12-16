from django.apps import AppConfig


class InventoryConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.inventory"
    verbose_name = "Business OS · Inventory & Warehouse"

    def ready(self):
        from apps.access import defaults as access_defaults
        from apps.finance import ledger
        from apps.procurement import services as proc

        from . import control, integrations, operations  # noqa: F401  (approval hooks, search, AI, alerts, documents)
        from .defaults import install
        from .setup import SERIES, from_procurement

        for k, v in SERIES.items():
            ledger.SERIES.setdefault(k, v)
        if from_procurement not in proc.INVENTORY_RECEIVERS:
            proc.INVENTORY_RECEIVERS.append(from_procurement)
        if install not in access_defaults.INSTALLERS:
            access_defaults.INSTALLERS.append(install)
