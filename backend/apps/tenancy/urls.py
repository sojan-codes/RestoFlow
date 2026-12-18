from django.urls import path

from .views import BranchDetailView, BranchListView, RestaurantDetailView

urlpatterns = [
    path(
        "restaurants/<uuid:restaurant_id>/",
        RestaurantDetailView.as_view(),
        name="restaurant-detail",
    ),
    path(
        "restaurants/<uuid:restaurant_id>/branches/",
        BranchListView.as_view(),
        name="branch-list",
    ),
    path(
        "restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/",
        BranchDetailView.as_view(),
        name="branch-detail",
    ),
]
