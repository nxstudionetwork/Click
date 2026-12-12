from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("assistant", v.AssistantView.as_view()),
    path("analyst", v.AnalystView.as_view()),
    path("catalog", v.CatalogView.as_view()),
    path("builder", v.BuilderView.as_view()),
    path("process", v.ProcessView.as_view()),
    path("usage", v.UsageView.as_view()),
    path("emergency", v.EmergencyView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("jobs", v.JobsView.as_view()),
    path("agents/<uuid:pk>/run", v.AgentRunView.as_view()),
    path("recommendations/<uuid:pk>/accept", v.RecommendationAcceptView.as_view()),
    path("templates/<uuid:pk>/use", v.FromTemplateView.as_view()),
    path("automations/<uuid:pk>/<slug:action>", v.AutomationActionView.as_view()),
    path("exceptions/<uuid:pk>/retry", v.ExceptionRetryView.as_view()),
    path("stops/<uuid:pk>/lift", v.LiftStopView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
