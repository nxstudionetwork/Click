"""Services routes. Public: /api/v1/services/... ; customer: /api/v1/customer/services/... ; partner: /api/v1/partner/services/..."""

from django.urls import path

from . import partner_views as sv
from . import views

public = [
    path("home", views.HomeView.as_view(), name="services-home"),
    path("search", views.SearchView.as_view(), name="services-search"),
    path("categories/<slug:slug>", views.CategoryView.as_view(), name="services-category"),
    path("providers/<uuid:pk>", views.ProviderView.as_view(), name="services-provider"),
    path("providers/<uuid:pk>/slots", views.SlotsView.as_view(), name="services-provider-slots"),
]

customer = [
    path("attachments", views.AttachmentView.as_view(), name="services-attachments"),
    path("attachments/<uuid:pk>", views.AttachmentDetailView.as_view(), name="services-attachment"),
    path("estimate", views.EstimateView.as_view(), name="services-estimate"),
    path("bookings", views.BookingListCreateView.as_view(), name="services-bookings"),
    path("bookings/<uuid:pk>", views.BookingDetailView.as_view(), name="services-booking"),
    path("bookings/<uuid:pk>/rebook", views.RebookView.as_view(), name="services-rebook"),
    path("bookings/<uuid:pk>/<slug:action>", views.BookingActionView.as_view(), name="services-booking-action"),
    path("needs", views.NeedsView.as_view(), name="services-needs"),
    path("favorites", views.FavoritesView.as_view(), name="services-favorites"),
]

partner = [
    path("profile", views.ProProfileView.as_view(), name="services-pro-profile"),
    # Services mode of Click Partner (apps/professionals/partner_services.py)
    path("jobs", sv.JobsView.as_view(), name="partner-services-jobs"),
    path("jobs/<uuid:pk>", sv.JobView.as_view(), name="partner-services-job"),
    path("jobs/<uuid:pk>/<slug:action>", sv.JobActionView.as_view(), name="partner-services-job-action"),
    path("catalog", sv.CatalogView.as_view(), name="partner-services-catalog"),
    path("catalog/categories/<uuid:pk>", sv.CategoryView.as_view(), name="partner-services-category"),
    path("catalog/jobs/<uuid:pk>/price", sv.PriceView.as_view(), name="partner-services-price"),
    path("schedule", sv.ScheduleView.as_view(), name="partner-services-schedule"),
    path("time-off", sv.TimeOffView.as_view(), name="partner-services-time-off"),
    path("time-off/<uuid:pk>", sv.TimeOffView.as_view(), name="partner-services-time-off-item"),
    path("portfolio", sv.PortfolioView.as_view(), name="services-pro-portfolio"),
    path("portfolio/<uuid:pk>", sv.PortfolioView.as_view(), name="services-pro-portfolio-item"),
    path("performance", sv.PerformanceView.as_view(), name="partner-services-performance"),
]
