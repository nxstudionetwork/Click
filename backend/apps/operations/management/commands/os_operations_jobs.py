from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Operations jobs: SLA sweep and escalation (run every few minutes in production)."

    def handle(self, *args, **opts):
        from apps.operations import core

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {core.sla_sweep(org)}")
