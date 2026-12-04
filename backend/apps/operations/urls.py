from django.urls import path

from . import views as v
from . import views_more as m

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("daily", v.DailyView.as_view()),
    path("control-tower", v.TowerView.as_view()),
    path("lookups", v.LookupsView.as_view()),
    path("work", v.WorkView.as_view()),
    path("work/<uuid:pk>", v.WorkDetailView.as_view()),
    path("work/<uuid:pk>/<slug:action>", v.WorkDetailView.as_view()),
    path("incidents", m.IncidentsView.as_view()),
    path("incidents/<uuid:pk>", m.IncidentDetailView.as_view()),
    path("incidents/<uuid:pk>/<slug:action>", m.IncidentDetailView.as_view()),
    path("exceptions", m.ExceptionsView.as_view()),
    path("exceptions/<uuid:pk>/<slug:action>", m.ExceptionDetailView.as_view()),
    path("capa", m.CapaView.as_view()),
    path("capa/<uuid:pk>/<slug:action>", m.CapaView.as_view()),
    path("processes", m.ProcessesView.as_view()),
    path("capacity", m.CapacityView.as_view()),
    path("plans", m.PlansView.as_view()),
    path("plans/<uuid:pk>/<slug:action>", m.PlansView.as_view()),
    path("improvement", m.ImprovementView.as_view()),
    path("improvement/<uuid:pk>/<slug:action>", m.ImprovementView.as_view()),
    path("analytics", m.AnalyticsView.as_view()),
    path("settings", m.SettingsView.as_view()),
]
