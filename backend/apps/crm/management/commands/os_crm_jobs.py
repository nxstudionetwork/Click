from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Customer / CRM jobs: recompute health and lifecycle, detect possible duplicates, refresh dynamic segments."

    def handle(self, *args, **opts):
        from apps.crm import core
        from apps.crm.models import Segment

        for org in Organization.objects.filter(is_active=True):
            out = core.recompute(org)
            dups = core.detect_duplicates(org)
            segs = 0
            for s in Segment.objects.filter(organization=org, is_active=True, kind="dynamic"):
                core.refresh_segment(org, s)
                segs += 1
            self.stdout.write(f"{org.code}: health={out['customers']} duplicates={dups} segments={segs}")
