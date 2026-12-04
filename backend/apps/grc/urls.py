from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("my-work", v.MyWorkView.as_view()),
    path("my-policies", v.MyPoliciesView.as_view()),
    path("heatmap", v.HeatmapView.as_view()),
    path("risks/<uuid:pk>/<slug:action>", v.RiskActionView.as_view()),
    path("requirements/<uuid:pk>/trace", v.FindingsSummaryView.as_view()),
    path("exceptions/<uuid:pk>/<slug:action>", v.ExceptionActionView.as_view()),
    path("policies/<uuid:pk>/<slug:action>", v.PolicyActionView.as_view()),
    path("incidents/<uuid:pk>/<slug:action>", v.IncidentActionView.as_view()),
    path("kris/<uuid:pk>/reading", v.KriReadingView.as_view()),
    path("third-party-overview", v.ThirdPartyView.as_view()),
    path("third-parties/<uuid:pk>/rate", v.ThirdPartyView.as_view()),
    path("access-security", v.AccessSecurityView.as_view()),
    path("calendar", v.CalendarView.as_view()),
    path("analytics", v.AnalyticsView.as_view()),
    path("settings", v.SettingsView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
