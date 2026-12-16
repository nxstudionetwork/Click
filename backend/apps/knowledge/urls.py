from django.urls import path

from apps.access import registers
from apps.finance.views import FinView

from . import views as v
from .regs import REGISTRY

urlpatterns = [
    path("nav", v.NavView.as_view()),
    path("home", v.HomeView.as_view()),
    path("library", v.LibraryView.as_view()),
    path("upload", v.UploadView.as_view()),
    path("search", v.SearchView.as_view()),
    path("ask", v.AskView.as_view()),
    path("quality", v.QualityView.as_view()),
    path("usage", v.UsageView.as_view()),
    path("policies", v.PoliciesView.as_view()),
    path("graph", v.GraphView.as_view()),
    path("files", v.FilesView.as_view()),
    path("settings", v.SettingsView.as_view()),
    path("jobs", v.JobsView.as_view()),
    path("shared/<str:token>", v.ExternalShareView.as_view()),
    path("documents/<uuid:pk>/upload", v.VersionUploadView.as_view()),
    path("documents/<uuid:pk>/download", v.DownloadView.as_view()),
    path("documents/<uuid:pk>/preview", v.PreviewView.as_view()),
    path("documents/<uuid:pk>/compare", v.CompareView.as_view()),
    path("documents/<uuid:pk>/assist", v.AssistView.as_view()),
    path("documents/<uuid:pk>/share", v.ShareView.as_view()),
    path("documents/<uuid:pk>/favorite", v.FavoriteView.as_view()),
    path("articles/<uuid:pk>/read", v.ArticleReadView.as_view()),
    path("shares/<uuid:pk>/revoke", v.RevokeShareView.as_view()),
    path("templates/<uuid:pk>/generate", v.GenerateView.as_view()),
    path("requests/<uuid:pk>/fulfil", v.RequestFulfilView.as_view()),
    path("holds/<uuid:pk>/release", v.HoldReleaseView.as_view()),
    path("dispositions/<uuid:pk>/execute", v.DispositionExecuteView.as_view()),
    *registers.urls(REGISTRY, FinView),
]
