from django.urls import path

from .views import NotificationView

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/notifications/", NotificationView.as_view()),
]
