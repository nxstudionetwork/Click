from django.urls import path

from . import views as v

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("lookups", v.LookupsView.as_view()),
    path("locations", v.LocationsView.as_view()),
    path("locations/<uuid:pk>", v.LocationDetailView.as_view()),
    path("locations/<uuid:pk>/<slug:action>", v.LocationDetailView.as_view()),
    path("branches", v.BranchesView.as_view()),
    path("branches/<uuid:pk>", v.BranchDetailView.as_view()),
    path("branches/<uuid:pk>/<slug:action>", v.BranchDetailView.as_view()),
    path("requests", v.RequestsView.as_view()),
    path("compliance", v.ComplianceView.as_view()),
    path("compliance/<uuid:pk>/<slug:action>", v.ComplianceView.as_view()),
    path("quality", v.QualityView.as_view()),
    path("quality/<uuid:pk>/<slug:action>", v.QualityView.as_view()),
    path("network", v.NetworkView.as_view()),
    path("coverage", v.CoverageView.as_view()),
    path("analytics", v.AnalyticsView.as_view()),
    path("settings", v.SettingsView.as_view()),
]
