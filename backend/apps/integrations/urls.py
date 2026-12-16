from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("catalog", v.CatalogView.as_view()),
    path("connections/<uuid:pk>/<str:action>", v.ConnectionActionView.as_view()),
    path("integrations/<uuid:pk>/<str:action>", v.IntegrationActionView.as_view()),
    path("api-clients/<uuid:pk>/key", v.ApiClientKeyView.as_view()),
    path("events", v.EventsView.as_view()),
    path("feed", v.EventFeedView.as_view()),
    path("console/<str:action>", v.ConsoleView.as_view()),
    path("deliveries/process", v.ProcessQueueView.as_view()),
    path("deliveries/<uuid:pk>/<str:action>", v.DeliveryActionView.as_view()),
    path("webhooks/<uuid:pk>/test", v.WebhookTestView.as_view()),
    path("webhooks/<uuid:pk>/subscriptions", v.SubscriptionsForEndpointView.as_view()),
    path("conflicts/<uuid:pk>/resolve", v.ConflictResolveView.as_view()),
    path("inbound-messages", v.InboundMessagesView.as_view()),
    path("inbound/<uuid:pk>", v.InboundView.as_view()),
    path("logs", v.LogsView.as_view()),
    path("monitoring", v.MonitoringView.as_view()),
    path("graph", v.GraphView.as_view()),
    path("search", v.SearchView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
