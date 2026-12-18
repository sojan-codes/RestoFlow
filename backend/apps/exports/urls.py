from django.urls import path

from . import views

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/exports/", views.ExportListView.as_view()),
    path(
        "restaurants/<uuid:restaurant_id>/exports/<uuid:export_id>/download/",
        views.ExportDownloadView.as_view(),
    ),
]
