from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("people", v.PeopleView.as_view()),
    path("conversations", v.ConversationsView.as_view()),
    path("conversations/<uuid:pk>", v.ConversationView.as_view()),
    path("conversations/<uuid:pk>/messages", v.PostMessageView.as_view()),
    path("conversations/<uuid:pk>/participants", v.ParticipantsView.as_view()),
    path("conversations/<uuid:pk>/participants/<uuid:user_id>", v.ParticipantView.as_view()),
    path("conversations/<uuid:pk>/mute", v.MuteView.as_view()),
    path("conversations/<uuid:pk>/<str:what>", v.AssistView.as_view()),
    path("messages/<uuid:pk>", v.MessageView.as_view()),
    path("messages/<uuid:pk>/react", v.ReactView.as_view()),
    path("messages/<uuid:pk>/report", v.ReportView.as_view()),
    path("announcements", v.AnnouncementsView.as_view()),
    path("announcements/<uuid:pk>/<str:action>", v.AnnouncementActionView.as_view()),
    path("templates/<uuid:pk>/preview", v.TemplatePreviewView.as_view()),
    path("meetings/<uuid:pk>/<str:action>", v.MeetingActionView.as_view()),
    path("preferences", v.PreferencesView.as_view()),
    path("health", v.HealthView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("jobs", v.JobsView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
