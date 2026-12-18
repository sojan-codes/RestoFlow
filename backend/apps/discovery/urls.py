from django.urls import path

from .views import DiscoverHomeView, DiscoverSearchView

urlpatterns = [
    path("", DiscoverSearchView.as_view()),
    path("home/", DiscoverHomeView.as_view()),
]
