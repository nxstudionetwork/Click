from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Marketing jobs: run active journeys, record conversions for attribution, detect abuse patterns, end finished campaigns."

    def handle(self, *args, **opts):
        from django.utils import timezone

        from apps.marketing import core
        from apps.marketing.models import Campaign

        for org in Organization.objects.filter(is_active=True):
            j = core.run_journeys(org)
            conv = core.record_conversions(org)
            flags = core.detect_abuse(org)
            ended = Campaign.objects.filter(organization=org, status__in=["active", "paused"], ends_at__lt=timezone.now()).update(status="completed")
            self.stdout.write(f"{org.code}: journeys={j} conversions={conv} flags={flags} ended={ended}")
