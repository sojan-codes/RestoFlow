"""The sockets that keep screens up to date. They only send events, see live.py."""

import asyncio
from contextlib import suppress
from uuid import UUID

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.contrib.auth import get_user
from django.contrib.auth.models import AnonymousUser
from django.http import HttpRequest

from apps.access.permissions import Permission
from apps.access.resolver import resolve_access
from apps.core import live
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

from . import services
from .guest_views import cookie_name

# Told to the browser when a socket closes. It stops trying again after these.
NOT_ALLOWED = 4403
ENDED = 4410

TOPICS = {
    live.ORDERS: Permission.ORDER_VIEW,
    live.KITCHEN: Permission.KITCHEN_VIEW,
    live.TABLES: Permission.TABLE_VIEW,
    live.CHAT: Permission.CONVERSATION_HANDLE,
}


class LiveConsumer(AsyncJsonWebsocketConsumer):
    """Joins the groups this person may hear, and keeps checking that they still may."""

    # Notices within this time what no event tells us, such as a sign-out.
    check_every = 60
    closing_code = NOT_ALLOWED

    async def connect(self):
        self.joined = set()
        self.timer = None
        groups = await self.allowed_groups()
        await self.accept()  # First, because only then can the closing code be sent.
        if not groups:
            await self.close(self.closing_code)
            return
        await self.follow(groups)
        self.timer = asyncio.create_task(self.keep_checking())

    async def disconnect(self, code):
        if self.timer:
            self.timer.cancel()
            with suppress(asyncio.CancelledError):
                await self.timer
        for group in self.joined:
            await self.channel_layer.group_discard(group, self.channel_name)

    async def keep_checking(self):
        while True:
            await asyncio.sleep(self.check_every)
            await self.check()

    async def check(self):
        groups = await self.allowed_groups()
        if groups:
            await self.follow(groups)
        else:
            await self.close(self.closing_code)

    async def follow(self, groups):
        for group in groups - self.joined:
            await self.channel_layer.group_add(group, self.channel_name)
        for group in self.joined - groups:
            await self.channel_layer.group_discard(group, self.channel_name)
        self.joined = set(groups)

    async def live_event(self, message):
        await self.send_json(message["event"])

    async def access_changed(self, message):
        await self.check()
        await self.send_json({"type": "access.updated"})

    async def receive_json(self, content, **kwargs):
        """Nothing is accepted from the browser. Changes go through the API."""

    async def allowed_groups(self):
        raise NotImplementedError

    def current_user(self):
        # The session is loaded again each time, so signing out or a new password counts.
        request = HttpRequest()
        key = self.scope["session"].session_key
        if not key:
            return AnonymousUser()
        request.session = type(self.scope["session"]._wrapped)(key)
        return get_user(request)


class StaffConsumer(LiveConsumer):
    """One branch of a restaurant, for someone who works there."""

    @database_sync_to_async
    def allowed_groups(self):
        user = self.current_user()
        kwargs = self.scope["url_route"]["kwargs"]
        if not user.is_authenticated:
            return set()
        with tenant_context(kwargs["restaurant_id"]):
            access = resolve_access(user)
            branch = Branch.objects.filter(id=kwargs["branch_id"]).first()
            if (
                access is None
                or branch is None
                or access.restaurant.status != Restaurant.Status.ACTIVE
                or not access.can_access_branch(branch.id)
            ):
                return set()
            groups = {
                live.branch_group(branch.id, topic)
                for topic, needed in TOPICS.items()
                if access.has(needed, branch.id)
            }
            # The inbox shows the guests of every branch, whichever one is on the screen.
            groups |= {
                live.branch_group(place.id, live.CHAT)
                for place in access.branches()
                if access.has(TOPICS[live.CHAT], place.id)
            }
        return groups | {
            live.restaurant_group(UUID(str(kwargs["restaurant_id"]))),
            live.member_group(access.membership.id),
        }


class GuestConsumer(LiveConsumer):
    """One table, for the guests sitting there."""

    closing_code = ENDED

    @database_sync_to_async
    def allowed_groups(self):
        restaurant = Restaurant.objects.filter(
            slug=self.scope["url_route"]["kwargs"]["slug"], status=Restaurant.Status.ACTIVE
        ).first()
        if restaurant is None:
            return set()
        token = self.scope["cookies"].get(cookie_name(restaurant.id))
        with tenant_context(restaurant.id):
            participant = services.find_participant(token)
            return {live.session_group(participant.session_id)} if participant else set()

    async def live_event(self, message):
        await super().live_event(message)
        if message["event"]["type"] == "session.closed":
            await self.close(ENDED)
