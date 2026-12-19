from django.urls import path

from . import plan_views, views

urlpatterns = [
    path("platform/staff/", views.StaffListView.as_view()),
    path("platform/staff/<uuid:staff_id>/", views.StaffDetailView.as_view()),
    path("platform/staff/<uuid:staff_id>/remove/", views.StaffRemoveView.as_view()),
    path("platform/restaurants/", views.RestaurantListView.as_view()),
    path("platform/restaurants/<uuid:restaurant_id>/", views.RestaurantDetailView.as_view()),
    path(
        "platform/restaurants/<uuid:restaurant_id>/suspend/",
        views.RestaurantSuspendView.as_view(),
    ),
    path(
        "platform/restaurants/<uuid:restaurant_id>/reinstate/",
        views.RestaurantReinstateView.as_view(),
    ),
    path(
        "platform/restaurants/<uuid:restaurant_id>/plan/", plan_views.RestaurantPlanView.as_view()
    ),
    path("platform/plans/", plan_views.PlanListView.as_view()),
    path("platform/plans/add/", plan_views.PlanAddView.as_view()),
    path("platform/plans/<uuid:plan_id>/", plan_views.PlanDetailView.as_view()),
    path("platform/plans/<uuid:plan_id>/remove/", plan_views.PlanRemoveView.as_view()),
    path("platform/system/", plan_views.SystemStatusView.as_view()),
    path("platform/settings/", views.SettingsView.as_view()),
    path("platform/audit-log/", views.AuditLogView.as_view()),
]
