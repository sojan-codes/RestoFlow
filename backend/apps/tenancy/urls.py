from django.urls import path

from . import views

RESTAURANT = "restaurants/<uuid:restaurant_id>/"

urlpatterns = [
    path(RESTAURANT, views.RestaurantDetailView.as_view()),
    path(f"{RESTAURANT}settings/", views.RestaurantSettingsView.as_view()),
    path(f"{RESTAURANT}branches/", views.BranchListView.as_view()),
    path(f"{RESTAURANT}branches/<uuid:branch_id>/", views.BranchDetailView.as_view()),
    path("public/", views.ListedRestaurantsView.as_view()),
    path("public/<slug:slug>/", views.PublicPageView.as_view()),
]
