from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Supply chain jobs: sync shipments with POs / transfers / dispatches, detect delays, silent tracking, temperature breaches and risks."

    def handle(self, *args, **opts):
        from apps.supplychain import planning, shipments

        for org in Organization.objects.filter(is_active=True):
            synced = shipments.sync(org)
            flags = planning.detect(org)
            risks = planning.detect_risks(org)
            self.stdout.write(f"{org.code}: synced={synced} new_flags={flags} new_risks={risks}")
