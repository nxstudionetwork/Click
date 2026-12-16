from django.apps import AppConfig


class PartnersConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.partners"
    verbose_name = "Click Partners"

    def ready(self):
        from . import notifications, os_link

        notifications.connect()
        os_link.connect()  # profile / payout edits → Business OS approvals
