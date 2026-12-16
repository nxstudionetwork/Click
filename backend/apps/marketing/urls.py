from django.urls import path

from . import views as v

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("lookups", v.LookupsView.as_view()),
    path("programs", v.ProgramsView.as_view()),
    path("programs/<uuid:pk>/<slug:action>", v.ProgramsView.as_view()),
    path("audiences", v.AudiencesView.as_view()),
    path("audiences/<uuid:pk>/<slug:action>", v.AudiencesView.as_view()),
    path("campaigns", v.CampaignsView.as_view()),
    path("campaigns/<uuid:pk>", v.CampaignDetailView.as_view()),
    path("campaigns/<uuid:pk>/<slug:action>", v.CampaignDetailView.as_view()),
    path("content", v.ContentView.as_view()),
    path("content/<uuid:pk>/<slug:action>", v.ContentView.as_view()),
    path("journeys", v.JourneysView.as_view()),
    path("journeys/<uuid:pk>/<slug:action>", v.JourneysView.as_view()),
    path("advertising", v.AdvertisingView.as_view()),
    path("advertising/<uuid:pk>/<slug:action>", v.AdvertisingView.as_view()),
    path("growth", v.GrowthView.as_view()),
    path("analytics", v.AnalyticsView.as_view()),
    path("settings", v.SettingsView.as_view()),
]
