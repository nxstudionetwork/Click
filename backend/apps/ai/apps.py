from django.apps import AppConfig


class AiConfig(AppConfig):
    name = "apps.ai"
    label = "ai"

    def ready(self):
        # Buddy's operational questions for Business OS, through Business AI's permission-checked tool registry.
        from .business_tools import register

        register()
        # Alerts for Buddy reviewers in Business OS (phrasings to review, retired phrasings, understanding dropping).
        from .os_views import register_alerts

        register_alerts()
