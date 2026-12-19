from django.urls import path

from apps.messaging.consumers import VisitorConsumer
from apps.orders.consumers import GuestConsumer, StaffConsumer

from .consumers import HealthConsumer

websocket_urlpatterns = [
    path("ws/health/", HealthConsumer.as_asgi()),
    path("ws/restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/", StaffConsumer.as_asgi()),
    path("ws/public/<slug:slug>/session/", GuestConsumer.as_asgi()),
    path("ws/public/<slug:slug>/chat/", VisitorConsumer.as_asgi()),
]
