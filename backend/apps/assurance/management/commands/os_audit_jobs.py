from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Audit jobs: evidence-request reminders and escalation, overdue corrective actions, audits due by risk-based frequency (run daily)."

    def handle(self, *args, **opts):
        from apps.assurance import core

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {core.sweep(org)}")
