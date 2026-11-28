from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Locations jobs: link new warehouses / branches, expire compliance items and temporary sites, end acting managers, detect duplicates."

    def handle(self, *args, **opts):
        from django.utils import timezone

        from apps.locations import core
        from apps.locations.models import ComplianceItem

        today = timezone.localdate()
        for org in Organization.objects.filter(is_active=True):
            linked = core.link_existing(org)
            expired = ComplianceItem.objects.filter(organization=org, expires_on__lt=today).exclude(status__in=["expired", "rejected"]).update(status="expired")
            dups = core.detect_duplicates(org)
            self.stdout.write(f"{org.code}: linked={linked} compliance_expired={expired} duplicates={dups}")
