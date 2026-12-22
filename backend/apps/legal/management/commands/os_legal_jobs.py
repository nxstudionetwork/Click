from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Legal jobs: contract status by date, renewal reminders, obligation due / overdue and escalation (run daily)."

    def handle(self, *args, **opts):
        from apps.legal import core

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {core.sweep(org)}")
