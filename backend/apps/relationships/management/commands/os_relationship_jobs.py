from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Partners & Suppliers jobs: link new partners / suppliers / carriers to the organization master, expire documents, refresh scorecards, detect anomalies."

    def handle(self, *args, **opts):
        from django.utils import timezone

        from apps.relationships import core, quality
        from apps.relationships.models import ComplianceDocument, Relationship

        for org in Organization.objects.filter(is_active=True):
            linked = core.link_existing(org)
            expired = ComplianceDocument.objects.filter(relationship__organization=org, expires_on__lt=timezone.localdate()).exclude(status__in=["expired", "rejected"]) \
                .update(status="expired")
            cards = 0
            for r in Relationship.objects.filter(organization=org, status__in=["active", "restricted"]):
                quality.compute_scorecard(r)
                cards += 1
            flags = quality.detect(org)
            self.stdout.write(f"{org.code}: linked={linked} expired_docs={expired} scorecards={cards} new_flags={flags}")
