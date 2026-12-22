from django.urls import path

from . import views as v

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("lookups", v.LookupsView.as_view()),
    path("control-tower", v.ControlTowerView.as_view()),
    path("network", v.NetworkView.as_view()),
    path("shipments", v.ShipmentsView.as_view()),
    path("shipments/<uuid:pk>", v.ShipmentDetailView.as_view()),
    path("shipments/<uuid:pk>/<slug:action>", v.ShipmentDetailView.as_view()),
    path("events", v.EventIngestView.as_view()),
    path("asn", v.AsnView.as_view()),
    path("routes", v.RoutesView.as_view()),
    path("stops/<uuid:pk>/<slug:action>", v.StopActionView.as_view()),
    path("carriers", v.CarriersView.as_view()),
    path("carriers/<uuid:pk>/<slug:action>", v.CarrierActionView.as_view()),
    path("cost", v.CostView.as_view()),
    path("plan", v.PlanView.as_view()),
    path("scenarios", v.ScenariosView.as_view()),
    path("risks", v.RisksView.as_view()),
    path("risks/<uuid:pk>", v.RiskDetailView.as_view()),
    path("exceptions", v.ExceptionsView.as_view()),
    path("exceptions/<uuid:pk>", v.ExceptionActionView.as_view()),
    path("analytics", v.AnalyticsView.as_view()),
    path("settings", v.SettingsView.as_view()),
]
