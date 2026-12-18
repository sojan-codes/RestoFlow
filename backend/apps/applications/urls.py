from django.urls import path

from . import views

REVIEW = "platform/applications/<uuid:application_id>/"

urlpatterns = [
    path("applications/", views.ApplyView.as_view()),
    path("applications/status/", views.ApplicationStatusView.as_view()),
    path("platform/applications/", views.ApplicationListView.as_view()),
    path(REVIEW, views.ApplicationDetailView.as_view()),
    path(f"{REVIEW}approve/", views.ApplicationApproveView.as_view()),
    path(f"{REVIEW}reject/", views.ApplicationRejectView.as_view()),
    path(f"{REVIEW}resend-invitation/", views.OwnerInvitationResendView.as_view()),
]
