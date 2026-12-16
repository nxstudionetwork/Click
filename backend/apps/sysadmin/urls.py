from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("me", v.MeView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("settings/<str:key>", v.SettingDetailView.as_view()),
    path("scope-options", v.ScopeOptionsView.as_view()),
    path("changes", v.ChangesView.as_view()),
    path("changes/<uuid:pk>/<str:action>", v.ChangeActionView.as_view()),
    path("flags/<uuid:pk>/toggle", v.FlagToggleView.as_view()),
    path("modules", v.ModulesView.as_view()),
    path("numbering", v.NumberingView.as_view()),
    path("picklists/<uuid:pk>/values", v.PicklistValuesView.as_view()),
    path("picklist-values/<uuid:pk>", v.PicklistValueView.as_view()),
    path("custom-values", v.CustomValuesView.as_view()),
    path("health", v.HealthView.as_view()),
    path("diagnostics", v.DiagnosticsView.as_view()),
    path("jobs", v.JobsView.as_view()),
    path("jobs/<str:name>/run", v.JobRunView.as_view()),
    path("configuration/export", v.ExportView.as_view()),
    path("configuration/drift", v.DriftView.as_view()),
    path("configuration/import/<str:mode>", v.ImportView.as_view()),
    path("snapshots/<uuid:pk>/download", v.SnapshotDownloadView.as_view()),
    path("history", v.HistoryView.as_view()),
    path("search", v.SearchView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
