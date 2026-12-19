"""The chat window on a restaurant's public page."""

from datetime import timedelta

from django.conf import settings
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.core import ratelimit
from apps.core.errors import validated
from apps.tenancy.models import Branch, Plan
from apps.tenancy.public import PublicRestaurantView

from . import services
from .models import ChatSettings, ConversationMessage
from .views import ConversationMessageSerializer

WINDOW = timedelta(minutes=10)
# Everyone on the restaurant's Wi-Fi shares one address, so this must not be low.
MESSAGES_PER_ADDRESS = 200
BEGUN_PER_ADDRESS = 40
MESSAGES_PER_CONVERSATION = 40
KEPT_FOR = timedelta(days=30)


def cookie_name(restaurant_id):
    return f"chat-{restaurant_id.hex}"


class ChatSerializer(serializers.Serializer):
    is_enabled = serializers.BooleanField()
    welcome = serializers.CharField()
    handler = serializers.ChoiceField(choices=services.Handler.choices, allow_null=True)
    with_person = serializers.CharField(allow_null=True, help_text="First name")
    is_closed = serializers.BooleanField()
    messages = ConversationMessageSerializer(many=True)


class ChatInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=1000)
    branch_id = serializers.UUIDField(required=False)


class ChatBaseView(PublicRestaurantView):
    def count_attempt(self, request):
        if request.method != "GET":
            address = ratelimit.client_address(request)
            ratelimit.hit("chat.address", address, limit=MESSAGES_PER_ADDRESS, window=WINDOW)
            if token := request.COOKIES.get(cookie_name(self.restaurant.id)):
                limit = MESSAGES_PER_CONVERSATION
                ratelimit.hit("chat.conversation", token, limit=limit, window=WINDOW)
            else:
                ratelimit.hit("chat.begun", address, limit=BEGUN_PER_ADDRESS, window=WINDOW)

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        self.settings_row = ChatSettings.current()
        self.is_enabled = self.settings_row.is_enabled and self.restaurant.has_feature(
            Plan.Feature.CHAT
        )
        if request.method != "GET" and not self.is_enabled:
            raise NotFound()
        token = request.COOKIES.get(cookie_name(self.restaurant.id))
        self.conversation = services.find(token, request.user)

    def answer(self, token=None):
        found = self.conversation
        person = found.assigned_to if found else None
        data = {
            "is_enabled": self.is_enabled,
            "welcome": self.settings_row.welcome,
            "handler": found.handler if found else None,
            "with_person": person.user.full_name.split()[0] if person else None,
            "is_closed": bool(found and found.closed_at),
            "messages": found.messages.select_related("member__user").order_by("id")
            if found
            else ConversationMessage.objects.none(),
        }
        response = Response(ChatSerializer(data).data)
        if token:
            response.set_cookie(
                cookie_name(self.restaurant.id),
                token,
                max_age=int(KEPT_FOR.total_seconds()),
                httponly=True,
                samesite="Lax",
                secure=settings.SESSION_COOKIE_SECURE,
            )
        return response


class ChatView(ChatBaseView):
    @extend_schema(operation_id="guest_chat", responses=ChatSerializer)
    def get(self, request, slug):
        return self.answer()

    @extend_schema(
        operation_id="guest_chat_write", request=ChatInputSerializer, responses=ChatSerializer
    )
    def post(self, request, slug):
        """Writing after the end begins a new conversation."""
        data = validated(ChatInputSerializer, request.data)
        token = None
        if self.conversation is None or self.conversation.closed_at:
            branches = Branch.objects.filter(is_active=True).order_by("id")
            if "branch_id" in data:
                branches = branches.filter(id=data["branch_id"])
            branch = branches.first()
            if branch is None:
                raise NotFound()
            self.conversation, token = services.begin(branch, request.user)
        self.conversation = services.lock(self.conversation)
        services.customer_writes(self.conversation, data["body"])
        return self.answer(token)


class ChatPersonView(ChatBaseView):
    @extend_schema(operation_id="guest_chat_person", request=None, responses=ChatSerializer)
    def post(self, request, slug):
        if self.conversation is None:
            raise NotFound()
        self.conversation = services.lock(self.conversation)
        services.ask_for_person(self.conversation)
        return self.answer()
