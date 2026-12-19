"""Tells a visitor's chat window that there is something new."""

from channels.db import database_sync_to_async

from apps.core import live
from apps.orders.consumers import ENDED, LiveConsumer
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Restaurant

from . import services
from .guest_views import cookie_name


class VisitorConsumer(LiveConsumer):
    """The one conversation that belongs to this browser, until it ends."""

    closing_code = ENDED

    @database_sync_to_async
    def allowed_groups(self):
        restaurant = Restaurant.objects.filter(
            slug=self.scope["url_route"]["kwargs"]["slug"], status=Restaurant.Status.ACTIVE
        ).first()
        if restaurant is None:
            return set()
        token = self.scope["cookies"].get(cookie_name(restaurant.id))
        user = self.current_user()
        with tenant_context(restaurant.id):
            found = services.find(token, user)
            if found is None or found.closed_at:
                return set()
            return {live.conversation_group(found.id)}
