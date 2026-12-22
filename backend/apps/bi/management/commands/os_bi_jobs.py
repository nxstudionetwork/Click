from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = ("Analytics jobs, as the analytics service identity: KPI snapshot refresh, data quality rules, reconciliation against the source, "
            "metric alerts, scheduled reports (links only) and insight detection. Run hourly.")

    def handle(self, *args, **opts):
        from apps.bi.views import run_jobs

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {run_jobs(org)}")
