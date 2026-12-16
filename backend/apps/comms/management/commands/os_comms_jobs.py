"""Communications scheduled work: due scheduled broadcasts, the delivery queue (retries with back-off), meeting reminders,
removing deactivated people from conversations and the message retention policy. Run every few minutes."""

from django.core.management.base import BaseCommand

from apps.organization.models import Organization


class Command(BaseCommand):
    help = "Run Communications scheduled work for every organization."

    def handle(self, *args, **opts):
        from apps.comms import core

        for org in Organization.objects.filter(is_active=True):
            self.stdout.write(f"{org.code}: {core.jobs(org)}")
