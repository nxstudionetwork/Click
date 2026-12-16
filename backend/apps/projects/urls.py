from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("my-work", v.MyWorkView.as_view()),
    path("p/<uuid:pk>", v.ProjectView.as_view()),
    path("p/<uuid:pk>/baseline", v.BaselineCompareView.as_view()),
    path("p/<uuid:pk>/<slug:action>", v.ProjectView.as_view()),
    path("tasks/<uuid:pk>/<slug:action>", v.TaskActionView.as_view()),
    path("templates/<uuid:pk>/use", v.TemplateUseView.as_view()),
    path("capacity", v.CapacityView.as_view()),
    path("portfolio", v.PortfolioView.as_view()),
    path("settings", v.SettingsView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
