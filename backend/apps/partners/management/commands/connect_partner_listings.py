"""Create the customer-facing listing for verified partners that don't have one yet (see apps/partners/listing.py).

    python manage.py connect_partner_listings            # report and connect
    python manage.py connect_partner_listings --dry-run  # report only

Safe to re-run: partners that already have their listing are skipped.
"""

from django.core.management.base import BaseCommand

from apps.partners.listing import OPERATING, connect, is_connected
from apps.partners.models import Partner


class Command(BaseCommand):
    help = "Connect verified partners to their Customer App listing (store, venue, services profile, hotel, events, bus operator)."

    def add_arguments(self, parser):
        parser.add_argument("--dry-run", action="store_true", help="Only list partners that would be connected.")

    def handle(self, *args, dry_run=False, **options):
        done = 0
        for p in Partner.objects.filter(status__in=OPERATING).select_related("category", "partner_type").order_by("created_at"):
            if is_connected(p):
                continue
            result = "would connect" if dry_run else connect(p)
            done += 1
            self.stdout.write(f"{p.partner_code}  {p.business_name}  [{p.category.slug}]  → {result}")
        self.stdout.write(self.style.SUCCESS(f"{done} partner(s) {'to connect' if dry_run else 'processed'}."))
