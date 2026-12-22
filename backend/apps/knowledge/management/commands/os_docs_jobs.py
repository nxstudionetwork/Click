"""Daily Documents & Knowledge work: expiry alerts at the configured thresholds, review-due flags and review tasks, records at
the end of retention proposed for disposition (never disposed automatically), overdue document requests."""

from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Run Documents & Knowledge scheduled work for every organization."

    def handle(self, *args, **opts):
        from apps.knowledge import core

        for org in Organization.objects.filter(is_active=True):
            out = core.sweep(org)
            self.stdout.write(f"{org.code}: {out}")
