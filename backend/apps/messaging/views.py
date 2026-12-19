"""Conversations with visitors, the chatbot's rules and the team chat, for staff."""

from django.db.models import OuterRef, Subquery
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response

from apps.access.api import ANY_MEMBER, BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit_change, list_of
from apps.core import live
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.tenancy.models import Branch, Plan

from . import services
from .models import ChatbotRule, ChatSettings, Conversation, ConversationMessage, TeamMessage

P = Permission


class MessageInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=2000)


class ConversationMessageSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField(help_text="First name, for staff only")

    class Meta:
        model = ConversationMessage
        fields = ["id", "sender", "author", "body", "created_at"]
        read_only_fields = fields

    def get_author(self, message) -> str | None:
        return message.member.user.full_name.split()[0] if message.member else None


class ConversationBranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name"]
        read_only_fields = fields


class ConversationSerializer(serializers.ModelSerializer):
    branch = ConversationBranchSerializer(read_only=True)
    person = serializers.SerializerMethodField()
    assigned_to = serializers.SerializerMethodField()
    is_mine = serializers.SerializerMethodField()
    last_message = serializers.CharField(read_only=True)

    class Meta:
        model = Conversation
        fields = [
            "id",
            "branch",
            "person",
            "handler",
            "assigned_to",
            "is_mine",
            "last_message",
            "last_message_at",
            "created_at",
            "closed_at",
        ]
        read_only_fields = fields

    def get_person(self, conversation) -> str:
        return conversation.customer.user.full_name if conversation.customer else "Guest"

    def get_assigned_to(self, conversation) -> str | None:
        return conversation.assigned_to.user.full_name if conversation.assigned_to else None

    def get_is_mine(self, conversation) -> bool:
        return conversation.assigned_to_id == self.context["access"].membership.id


class ConversationDetailSerializer(serializers.Serializer):
    conversation = ConversationSerializer()
    messages = ConversationMessageSerializer(many=True)


def shown(conversations):
    newest = ConversationMessage.objects.filter(conversation=OuterRef("id")).order_by("-id")
    return conversations.select_related("branch", "customer__user", "assigned_to__user").annotate(
        last_message=Subquery(newest.values("body")[:1])
    )


def inbox(conversations, access):
    """Those still open, then the latest that ended."""
    rows = shown(conversations).order_by("-last_message_at")
    found = [*rows.filter(closed_at=None)[:200], *rows.exclude(closed_at=None)[:50]]
    results = ConversationSerializer(found, many=True, context={"access": access}).data
    return Response({"results": results})


class InboxView(TenantAPIView):
    """Of every branch where one may answer. Visitors choose a branch on the public page, and
    nobody should have to guess which one to find them."""

    any_branch = True
    required_permissions = {"GET": P.CONVERSATION_HANDLE}

    @extend_schema(operation_id="conversation_inbox", responses=list_of(ConversationSerializer))
    def get(self, request, restaurant_id):
        conversations = Conversation.objects.all()
        places = self.access.branches_with(P.CONVERSATION_HANDLE)
        if places is not None:
            conversations = conversations.filter(branch_id__in=places)
        return inbox(conversations, self.access)


class ConversationBaseView(BranchAPIView):
    def rows(self):
        return shown(Conversation.objects.filter(branch=self.branch))

    def locked(self, conversation_id):
        row = Conversation.objects.filter(id=conversation_id, branch=self.branch).first()
        if row is None:
            raise NotFound()
        return services.lock(row)

    def detail(self, conversation_id):
        row = self.rows().filter(id=conversation_id).first()
        if row is None:
            raise NotFound()
        data = {
            "conversation": row,
            "messages": row.messages.select_related("member__user").order_by("id"),
        }
        return Response(ConversationDetailSerializer(data, context={"access": self.access}).data)


class ConversationListView(ConversationBaseView):
    required_permissions = {"GET": P.CONVERSATION_HANDLE}

    @extend_schema(operation_id="conversation_list", responses=list_of(ConversationSerializer))
    def get(self, request, restaurant_id, branch_id):
        return inbox(Conversation.objects.filter(branch=self.branch), self.access)


class ConversationDetailView(ConversationBaseView):
    required_permissions = {"GET": P.CONVERSATION_HANDLE}

    @extend_schema(operation_id="conversation_detail", responses=ConversationDetailSerializer)
    def get(self, request, restaurant_id, branch_id, conversation_id):
        return self.detail(conversation_id)


class ConversationReplyView(ConversationBaseView):
    required_permissions = {"POST": P.CONVERSATION_HANDLE}

    @extend_schema(
        operation_id="conversation_reply",
        request=MessageInputSerializer,
        responses=ConversationDetailSerializer,
    )
    def post(self, request, restaurant_id, branch_id, conversation_id):
        body = validated(MessageInputSerializer, request.data)["body"]
        services.staff_writes(self.locked(conversation_id), self.access, body)
        return self.detail(conversation_id)


class ConversationTakeView(ConversationBaseView):
    required_permissions = {"POST": P.CONVERSATION_HANDLE}

    @extend_schema(
        operation_id="conversation_take", request=None, responses=ConversationDetailSerializer
    )
    def post(self, request, restaurant_id, branch_id, conversation_id):
        services.take(self.locked(conversation_id), self.access)
        return self.detail(conversation_id)


class ConversationCloseView(ConversationBaseView):
    required_permissions = {"POST": P.CONVERSATION_HANDLE}

    @extend_schema(
        operation_id="conversation_close", request=None, responses=ConversationDetailSerializer
    )
    def post(self, request, restaurant_id, branch_id, conversation_id):
        services.close(self.locked(conversation_id), self.access)
        return self.detail(conversation_id)


# --- the chatbot ---------------------------------------------------------------------------


class ChatSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = ChatSettings
        fields = ["is_enabled", "welcome", "closing_message"]


class ChatSettingsView(TenantAPIView):
    feature = Plan.Feature.CHAT
    required_permissions = {"GET": P.CONVERSATION_TAKEOVER, "PUT": P.CONVERSATION_TAKEOVER}

    @extend_schema(operation_id="chat_settings", responses=ChatSettingsSerializer)
    def get(self, request, restaurant_id):
        return Response(ChatSettingsSerializer(ChatSettings.current()).data)

    @extend_schema(
        operation_id="chat_settings_change",
        request=ChatSettingsSerializer,
        responses=ChatSettingsSerializer,
    )
    def put(self, request, restaurant_id):
        row = ChatSettings.current()
        before = ChatSettingsSerializer(row).data
        serializer = ChatSettingsSerializer(row, data=request.data)
        serializer.is_valid(raise_exception=True)
        after = ChatSettingsSerializer(serializer.save()).data
        audit_change(self, row, before, after, values=("is_enabled",))
        return Response(after)


class ChatbotRuleSerializer(serializers.ModelSerializer):
    keywords = serializers.ListField(
        child=serializers.CharField(max_length=60), min_length=1, max_length=20
    )

    class Meta:
        model = ChatbotRule
        fields = ["id", "keywords", "answer_type", "answer", "position"]

    def validate(self, data):
        if data.get("answer_type", "text") == "text" and not data.get("answer"):
            raise serializers.ValidationError({"answer": ["Write what the chatbot should say."]})
        return data


# --- the team's own chat -------------------------------------------------------------------


class TeamMessageSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="member.user.full_name")
    is_mine = serializers.SerializerMethodField()

    class Meta:
        model = TeamMessage
        fields = ["id", "author", "is_mine", "body", "created_at"]
        read_only_fields = fields

    def get_is_mine(self, message) -> bool:
        return message.member_id == self.context["access"].membership.id


class RoomSerializer(PageQuerySerializer):
    branch_id = serializers.UUIDField(required=False, help_text="Empty for the whole team")


class TeamMessageInputSerializer(MessageInputSerializer):
    branch_id = serializers.UUIDField(allow_null=True, default=None)


class TeamChatView(TenantAPIView):
    """One room for everyone, and one for each branch, for those who work there."""

    required_permissions = {"GET": ANY_MEMBER, "POST": ANY_MEMBER}

    def room(self, branch_id):
        if branch_id and not self.access.branches().filter(id=branch_id).exists():
            raise PermissionDenied("You do not have access to this branch.")
        return branch_id

    def shown(self, rows):
        return TeamMessageSerializer(rows, many=True, context={"access": self.access}).data

    @extend_schema(
        operation_id="team_chat",
        parameters=[RoomSerializer],
        responses=list_of(TeamMessageSerializer, paged=True),
    )
    def get(self, request, restaurant_id):
        branch_id = self.room(validated(RoomSerializer, request.query_params).get("branch_id"))
        rows = TeamMessage.objects.filter(branch_id=branch_id).select_related("member__user")
        page, cursor = newest_first(rows, request)
        return Response({"results": self.shown(page), "next_cursor": cursor})

    @extend_schema(
        operation_id="team_chat_write",
        request=TeamMessageInputSerializer,
        responses={201: TeamMessageSerializer},
    )
    def post(self, request, restaurant_id):
        data = validated(TeamMessageInputSerializer, request.data)
        row = TeamMessage.objects.create(
            restaurant=self.access.restaurant,
            branch_id=self.room(data["branch_id"]),
            member=self.access.membership,
            body=data["body"],
        )
        live.tell([live.restaurant_group(restaurant_id)], "team_chat.new")
        return Response(self.shown([row])[0], status=status.HTTP_201_CREATED)
