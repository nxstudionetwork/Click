from django.urls import path

from . import views as v

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("customers", v.CustomersView.as_view()),
    path("customers/<str:pk>", v.CustomerDetailView.as_view()),
    path("customers/<str:pk>/<slug:action>", v.CustomerDetailView.as_view()),
    path("accounts", v.AccountsView.as_view()),
    path("accounts/<uuid:pk>", v.AccountDetailView.as_view()),
    path("accounts/<uuid:pk>/<slug:action>", v.AccountDetailView.as_view()),
    path("plans", v.PlansView.as_view()),
    path("plans/<uuid:pk>", v.PlansView.as_view()),
    path("segments", v.SegmentsView.as_view()),
    path("segments/<uuid:pk>", v.SegmentDetailView.as_view()),
    path("segments/<uuid:pk>/<slug:action>", v.SegmentDetailView.as_view()),
    path("retention", v.RetentionView.as_view()),
    path("retention/<uuid:pk>/<slug:action>", v.RetentionDetailView.as_view()),
    path("feedback", v.FeedbackView.as_view()),
    path("feedback/<uuid:pk>", v.FeedbackDetailView.as_view()),
    path("privacy", v.PrivacyView.as_view()),
    path("privacy/<uuid:pk>/<slug:action>", v.PrivacyDetailView.as_view()),
    path("quality", v.QualityView.as_view()),
    path("quality/<uuid:pk>/<slug:action>", v.QualityView.as_view()),
    path("analytics", v.AnalyticsView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("jobs", v.JobsView.as_view()),
    path("tasks", v.TasksView.as_view()),
    path("owners-picker", v.OwnersPickerView.as_view()),
    path("tasks/<uuid:pk>/<slug:action>", v.TasksView.as_view()),
]
