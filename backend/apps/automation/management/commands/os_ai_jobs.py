from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = ("AI & automation jobs, as the automation service identity: run due scheduled and event automations (with rate limits, cooldown "
            "and loop protection), escalate exceptions past their SLA, expire stale recommendations, suggest automations and apply AI "
            "request retention. Run every 15 minutes.")

    def handle(self, *args, **opts):
        from apps.automation.views import run_jobs

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {run_jobs(org)}")
