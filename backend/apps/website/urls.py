from django.urls import path

from . import views

urlpatterns = [
    path("site/enquiries", views.EnquiryCreateView.as_view(), name="site-enquiries"),
    path("site/voices", views.VoicesView.as_view(), name="site-voices"),
    path("site/enquiry-topics", views.TopicsView.as_view(), name="site-enquiry-topics"),
]
