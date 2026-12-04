from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Sales & Commerce jobs: expire quotes past validity, start / end promotions, detect commercial-risk patterns."

    def handle(self, *args, **opts):
        from apps.sales import core

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: quotes_expired={core.expire_quotes(org)} promotions_rolled={core.roll_promotions(org)} "
                              f"new_flags={core.detect_flags(org)}")
