from django.apps import AppConfig


class SupplyChainConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.supplychain"
    label = "supplychain"
    verbose_name = "Business OS · Supply Chain & Logistics"

    def ready(self):
        from apps.access import defaults as access_defaults
        from apps.finance import ledger
        from apps.inventory import operations as inv_ops

        from . import integrations, network, shipments  # noqa: F401  (approval hooks, search, AI, alerts, documents)
        from .defaults import SERIES, install

        for k, v in SERIES.items():
            ledger.SERIES.setdefault(k, v)
        if shipments.from_inventory not in inv_ops.DISPATCH_LISTENERS:
            inv_ops.DISPATCH_LISTENERS.append(shipments.from_inventory)
        if install not in access_defaults.INSTALLERS:
            access_defaults.INSTALLERS.append(install)
