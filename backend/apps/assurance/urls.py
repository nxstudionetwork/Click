from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("my-work", v.MyWorkView.as_view()),
    path("queue", v.QueueView.as_view()),
    path("coverage", v.CoverageView.as_view()),
    path("assurance", v.AssuranceView.as_view()),
    path("committee-dashboard", v.CommitteeDashboardView.as_view()),
    path("calendar", v.CalendarView.as_view()),
    path("analytics", v.AnalyticsView.as_view()),
    path("data-tests", v.DataTestsView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("engagements/<uuid:pk>/history", v.EngagementHistoryView.as_view()),
    path("engagements/<uuid:pk>/<slug:action>", v.EngagementActionView.as_view()),
    path("plans/<uuid:pk>/<slug:action>", v.PlanActionView.as_view()),
    path("requests/<uuid:pk>/<slug:action>", v.RequestRespondView.as_view()),
    path("findings/<uuid:pk>/<slug:action>", v.FindingActionView.as_view()),
    path("actions/<uuid:pk>/<slug:action>", v.ActionUpdateView.as_view()),
    path("x/<slug:kind>/<uuid:pk>/<slug:action>", v.RecordActionView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
