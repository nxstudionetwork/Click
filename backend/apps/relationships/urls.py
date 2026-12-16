from django.urls import path

from . import views as v

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("lookups", v.LookupsView.as_view()),
    path("organizations", v.OrganizationsView.as_view()),
    path("organizations/<uuid:pk>", v.OrganizationDetailView.as_view()),
    path("organizations/<uuid:pk>/<slug:action>", v.OrganizationDetailView.as_view()),
    path("relationships", v.RelationshipsView.as_view()),
    path("relationships/<uuid:pk>", v.RelationshipDetailView.as_view()),
    path("relationships/<uuid:pk>/<slug:action>", v.RelationshipDetailView.as_view()),
    path("records/<slug:kind>/<uuid:pk>", v.SubActionView.as_view()),
    path("lists/<slug:kind>", v.ListsView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("portal", v.PortalView.as_view()),
    path("portal/orders/<uuid:pk>/<slug:action>", v.PortalView.as_view()),
]
