from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Projects jobs: health recalculation, deadline reminders and overdue escalation (run daily)."

    def handle(self, *args, **opts):
        from apps.projects import jobs

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {jobs.sweep(org)}")
