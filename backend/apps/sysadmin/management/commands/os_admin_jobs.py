from django.core.management.base import BaseCommand
from django.utils import timezone

from apps.organization.models import Organization
from apps.sysadmin import core
from apps.sysadmin.models import JobRun


class Command(BaseCommand):
    help = "Administration jobs (every few minutes): apply scheduled configuration changes, start and end maintenance windows."

    def handle(self, *args, **opts):
        for org in Organization.objects.filter(is_active=True):
            started = timezone.now()
            changes = core.run_scheduled(org)
            windows = core.run_maintenance(org)
            msg = f"{org.code}: {changes} scheduled change(s) applied, {windows} maintenance window(s) started or ended"
            JobRun.objects.create(organization=org, job="os_admin_jobs", started_at=started, finished_at=timezone.now(), status="succeeded", summary=msg)
            self.stdout.write(msg)
