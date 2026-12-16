from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("executive", v.ExecutiveView.as_view()),
    path("financials", v.FinancialsView.as_view()),
    path("measures", v.MeasuresView.as_view()),
    path("explore", v.ExploreView.as_view()),
    path("explore/export", v.ExploreExportView.as_view()),
    path("ask", v.AskView.as_view()),
    path("quality", v.QualityView.as_view()),
    path("freshness", v.FreshnessView.as_view()),
    path("insights/detect", v.InsightDetectView.as_view()),
    path("annotations", v.AnnotationsView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("jobs", v.JobsView.as_view()),
    path("kpis/<uuid:pk>/card", v.KPICardView.as_view()),
    path("kpis/<uuid:pk>/<slug:action>", v.KPIActionView.as_view()),
    path("dashboards/<uuid:pk>/data", v.DashboardDataView.as_view()),
    path("reports/<uuid:pk>/data", v.ReportDataView.as_view()),
    path("reports/<uuid:pk>/<slug:action>", v.ReportActionView.as_view()),
    path("datasets/<uuid:pk>/<slug:action>", v.DatasetActionView.as_view()),
    path("alerts/<uuid:pk>/<slug:action>", v.AlertActionView.as_view()),
    path("forecasts/<uuid:pk>/<slug:action>", v.ForecastActionView.as_view()),
    path("scenarios/<uuid:pk>/<slug:action>", v.ScenarioActionView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
