"""Integration jobs (every minute or few): deliver due events and retries, run scheduled syncs, move live integrations
between active / degraded / failed by health, mark expired credentials and purge logs past retention."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Run Integrations background work (deliveries, retries, scheduled syncs, health, credential expiry, log retention)."

    def handle(self, *args, **opts):
        from apps.integrations import core
        from apps.sysadmin.models import JobRun

        for org in Organization.objects.all():
            started = timezone.now()
            try:
                d = core.process_deliveries(org)
                s = core.run_scheduled_syncs(org)
                h = core.refresh_health(org)
                x = core.expire_credentials(org)
                p = core.purge_logs(org)
                summary = (f"delivered {d['delivered']}, retrying {d['retrying']}, dead-lettered {d['dead_lettered']}; syncs {s}; health changes {h}; "
                           f"expired connections {x}; logs purged {p}")
                status = "succeeded"
            except Exception as e:  # noqa: BLE001 — recorded and shown in Administration → Jobs
                summary, status = f"Failed: {e}"[:500], "failed"
            JobRun.objects.create(organization=org, job="os_integration_jobs", status=status, started_at=started, finished_at=timezone.now(),
                                  summary=summary)
            self.stdout.write(f"{org.code}: {summary}")
