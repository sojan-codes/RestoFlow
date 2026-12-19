from django.urls import include, path

from . import views

restaurant = [
    path("support/", views.TicketListView.as_view()),
    path("support/<uuid:ticket_id>/", views.TicketDetailView.as_view()),
    path("support/<uuid:ticket_id>/reply/", views.TicketReplyView.as_view()),
    path("support/<uuid:ticket_id>/close/", views.TicketCloseView.as_view()),
    path("support-access/", views.GrantListView.as_view()),
    path("support-access/<uuid:grant_id>/approve/", views.GrantApproveView.as_view()),
    path("support-access/<uuid:grant_id>/refuse/", views.GrantRefuseView.as_view()),
    path("support-access/<uuid:grant_id>/end/", views.GrantEndView.as_view()),
]

ticket = [
    path("", views.PlatformTicketDetailView.as_view()),
    path("reply/", views.PlatformTicketReplyView.as_view()),
    path("close/", views.PlatformTicketCloseView.as_view()),
    path("access/", views.PlatformGrantAskView.as_view()),
    path("access/issue/", views.PlatformGrantIssueView.as_view()),
    path("access/<uuid:grant_id>/end/", views.PlatformGrantEndView.as_view()),
]

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/", include(restaurant)),
    path("platform/support/", views.PlatformTicketListView.as_view()),
    path("platform/support/<uuid:restaurant_id>/<uuid:ticket_id>/", include(ticket)),
]
