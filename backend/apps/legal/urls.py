from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("contracts/<uuid:pk>", v.ContractView.as_view()),
    path("contracts/<uuid:pk>/versions/<uuid:vid>", v.VersionView.as_view()),
    path("contracts/<uuid:pk>/<slug:action>", v.ContractView.as_view()),
    path("obligations/<uuid:pk>/evidence", v.ObligationEvidenceView.as_view()),
    path("renewals", v.RenewalsView.as_view()),
    path("analytics", v.AnalyticsView.as_view()),
    path("settings", v.SettingsView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
