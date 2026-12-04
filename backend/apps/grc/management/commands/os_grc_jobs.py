from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Risk, Compliance & Security jobs: expiries, overdue actions and escalation, reviews due, KRI readings, third-party ratings (run daily)."

    def handle(self, *args, **opts):
        from apps.grc import core

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {core.sweep(org)}")
