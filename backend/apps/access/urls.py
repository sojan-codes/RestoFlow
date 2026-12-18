from django.urls import include, path

from . import views

member = [
    path("", views.MemberDetailView.as_view()),
    path("suspend/", views.MemberSuspendView.as_view()),
    path("reinstate/", views.MemberReinstateView.as_view()),
    path("remove/", views.MemberRemoveView.as_view()),
    path("roles/", views.MemberRoleAddView.as_view()),
    path("roles/<uuid:assignment_id>/remove/", views.MemberRoleRemoveView.as_view()),
    path("overrides/", views.MemberOverrideSetView.as_view()),
    path("overrides/<uuid:override_id>/remove/", views.MemberOverrideRemoveView.as_view()),
]

restaurant = [
    path("access/", views.OwnAccessView.as_view()),
    path("permissions/", views.PermissionListView.as_view()),
    path("roles/", views.RoleListView.as_view()),
    path("roles/<uuid:role_id>/", views.RoleDetailView.as_view()),
    path("roles/<uuid:role_id>/remove/", views.RoleRemoveView.as_view()),
    path("members/", views.MemberListView.as_view()),
    path("members/<uuid:member_id>/", include(member)),
    path("audit-log/", views.RestaurantAuditLogView.as_view()),
]

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/", include(restaurant)),
    path("auth/invitations/accept/", views.InvitationAcceptView.as_view()),
]
