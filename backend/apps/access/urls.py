from django.urls import include, path

from . import ownership_views, views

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
    path("owners/", ownership_views.OwnerListView.as_view()),
    path("owners/invite/", ownership_views.OwnerInviteView.as_view()),
    path("owners/transfer/", ownership_views.OwnershipTransferView.as_view()),
    path("owners/<uuid:member_id>/remove/", ownership_views.OwnerRemoveView.as_view()),
    path("owners/changes/<uuid:change_id>/cancel/", ownership_views.OwnershipCancelView.as_view()),
]

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/", include(restaurant)),
    path("auth/invitations/accept/", views.InvitationAcceptView.as_view()),
    path("auth/ownership/confirm/", ownership_views.OwnershipConfirmView.as_view()),
    path("auth/ownership/accept/", ownership_views.OwnershipAcceptView.as_view()),
    path(
        "platform/restaurants/<uuid:restaurant_id>/recoveries/",
        ownership_views.RecoveryListView.as_view(),
    ),
    path(
        "platform/restaurants/<uuid:restaurant_id>/recoveries/<uuid:change_id>/cancel/",
        ownership_views.RecoveryCancelView.as_view(),
    ),
]
