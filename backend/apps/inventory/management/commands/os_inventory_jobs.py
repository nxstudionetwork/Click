from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Inventory jobs: expire batches out of available stock, sync Click-held store orders, release lapsed reservations, ABC classes, exception detection."

    def handle(self, *args, **opts):
        from apps.inventory import control, insight, operations

        for org in Organization.objects.filter(is_active=True):
            expired = control.expire_batches(org)
            synced = operations.sync_orders(org)
            insight.abc_classes(org)
            flags = insight.detect(org)
            self.stdout.write(f"{org.code}: expired={expired} orders={synced} new_flags={flags}")
