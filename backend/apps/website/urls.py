from django.urls import path

from . import views

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/site/", views.SiteView.as_view()),
    path("restaurants/<uuid:restaurant_id>/site/images/", views.SiteImageListView.as_view()),
]
