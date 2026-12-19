from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.access.api import TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import list_of
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.platform_admin.access import PlatformAPIView
from apps.platform_admin.models import PlatformStaff
from apps.platform_admin.permissions import PlatformPermission, effective_permissions
from apps.tenancy.context import platform_context, tenant_context
from apps.tenancy.models import Restaurant

from . import services
from .models import AccessGrant, SupportMessage, SupportTicket


class TicketSerializer(serializers.ModelSerializer):
    class Meta:
        model = SupportTicket
        fields = ["id", "subject", "status", "created_at", "updated_at"]
        read_only_fields = fields


class SupportMessageSerializer(serializers.ModelSerializer):
    author = serializers.CharField(source="author.full_name")

    class Meta:
        model = SupportMessage
        fields = ["id", "author", "from_platform", "body", "created_at"]
        read_only_fields = fields


class AccessGrantSerializer(serializers.ModelSerializer):
    areas = serializers.ListField(
        child=serializers.ChoiceField(choices=AccessGrant.Area.choices), read_only=True
    )
    staff = serializers.CharField(source="staff.user.full_name")
    is_active = serializers.BooleanField()

    class Meta:
        model = AccessGrant
        fields = [
            "id",
            "staff",
            "areas",
            "hours",
            "reason",
            "status",
            "is_active",
            "issued_by_platform",
            "created_at",
            "expires_at",
        ]
        read_only_fields = fields


class TicketDetailSerializer(serializers.Serializer):
    ticket = TicketSerializer()
    messages = SupportMessageSerializer(many=True)
    grants = AccessGrantSerializer(many=True)


class TicketInputSerializer(serializers.Serializer):
    subject = serializers.CharField(max_length=150)
    body = serializers.CharField(max_length=4000)


class ReplyInputSerializer(serializers.Serializer):
    body = serializers.CharField(max_length=4000)


def find_ticket(ticket_id, *, lock=False):
    rows = SupportTicket.objects.select_related("opened_by")
    if lock:
        rows = rows.select_for_update(of=("self",))
    ticket = rows.filter(id=ticket_id).first()
    if ticket is None:
        raise NotFound()
    return ticket


def find_grant(grant_id):
    grant = AccessGrant.objects.select_for_update().filter(id=grant_id).first()
    if grant is None:
        raise NotFound()
    return grant


def detail(ticket, code=status.HTTP_200_OK):
    data = {
        "ticket": ticket,
        "messages": ticket.messages.select_related("author").order_by("id"),
        "grants": ticket.grants.select_related("staff__user").order_by("-id"),
    }
    return Response(TicketDetailSerializer(data).data, status=code)


# --- for the restaurant --------------------------------------------------------------------


class TicketListView(TenantAPIView):
    required_permissions = {"GET": Permission.SUPPORT_REQUEST, "POST": Permission.SUPPORT_REQUEST}

    @extend_schema(
        operation_id="support_list",
        parameters=[PageQuerySerializer],
        responses=list_of(TicketSerializer, paged=True),
    )
    def get(self, request, restaurant_id):
        page, cursor = newest_first(SupportTicket.objects.all(), request)
        return Response({"results": TicketSerializer(page, many=True).data, "next_cursor": cursor})

    @extend_schema(
        operation_id="support_open",
        request=TicketInputSerializer,
        responses={201: TicketDetailSerializer},
    )
    def post(self, request, restaurant_id):
        data = validated(TicketInputSerializer, request.data)
        member = self.access.membership
        ticket = services.open_ticket(restaurant_id, author=request.user, member=member, **data)
        return detail(ticket, status.HTTP_201_CREATED)


class TicketDetailView(TenantAPIView):
    required_permissions = {"GET": Permission.SUPPORT_REQUEST}

    @extend_schema(operation_id="support_detail", responses=TicketDetailSerializer)
    def get(self, request, restaurant_id, ticket_id):
        return detail(find_ticket(ticket_id))


class TicketReplyView(TenantAPIView):
    required_permissions = {"POST": Permission.SUPPORT_REQUEST}

    @extend_schema(
        operation_id="support_reply",
        request=ReplyInputSerializer,
        responses=TicketDetailSerializer,
    )
    def post(self, request, restaurant_id, ticket_id):
        body = validated(ReplyInputSerializer, request.data)["body"]
        ticket = find_ticket(ticket_id, lock=True)
        services.write(ticket, request.user, body, from_platform=False)
        return detail(ticket)


class TicketCloseView(TenantAPIView):
    required_permissions = {"POST": Permission.SUPPORT_REQUEST}

    @extend_schema(operation_id="support_close", request=None, responses=TicketDetailSerializer)
    def post(self, request, restaurant_id, ticket_id):
        ticket = find_ticket(ticket_id, lock=True)
        services.close(ticket)
        return detail(ticket)


class GrantListView(TenantAPIView):
    """Who of the platform may look at the restaurant, or asked to."""

    required_permissions = {"GET": Permission.RESTAURANT_SETTINGS}

    @extend_schema(
        operation_id="support_access_list",
        parameters=[PageQuerySerializer],
        responses=list_of(AccessGrantSerializer, paged=True),
    )
    def get(self, request, restaurant_id):
        rows = AccessGrant.objects.select_related("staff__user")
        page, cursor = newest_first(rows, request)
        results = AccessGrantSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class GrantApproveView(TenantAPIView):
    required_permissions = {"POST": Permission.RESTAURANT_SETTINGS}
    recent_password_for = frozenset({"POST"})

    @extend_schema(
        operation_id="support_access_approve", request=None, responses=AccessGrantSerializer
    )
    def post(self, request, restaurant_id, grant_id):
        grant = find_grant(grant_id)
        services.approve(grant, self.access.membership, request)
        return Response(AccessGrantSerializer(grant).data)


class GrantRefuseView(TenantAPIView):
    required_permissions = {"POST": Permission.RESTAURANT_SETTINGS}

    @extend_schema(
        operation_id="support_access_refuse", request=None, responses=AccessGrantSerializer
    )
    def post(self, request, restaurant_id, grant_id):
        grant = find_grant(grant_id)
        services.refuse(grant, self.access.membership, request)
        return Response(AccessGrantSerializer(grant).data)


class GrantEndView(TenantAPIView):
    required_permissions = {"POST": Permission.RESTAURANT_SETTINGS}

    @extend_schema(operation_id="support_access_end", request=None, responses=AccessGrantSerializer)
    def post(self, request, restaurant_id, grant_id):
        grant = find_grant(grant_id)
        services.end(grant, request)
        return Response(AccessGrantSerializer(grant).data)


# --- for the platform ----------------------------------------------------------------------


class PlatformTicketSerializer(TicketSerializer):
    restaurant_id = serializers.UUIDField()
    restaurant = serializers.CharField(source="restaurant.name")

    class Meta(TicketSerializer.Meta):
        fields = [*TicketSerializer.Meta.fields, "restaurant_id", "restaurant"]
        read_only_fields = fields


class TicketFilterSerializer(PageQuerySerializer):
    status = serializers.ChoiceField(choices=SupportTicket.Status.choices, required=False)


class PlatformTicketInputSerializer(TicketInputSerializer):
    restaurant_id = serializers.UUIDField()


class GrantInputSerializer(serializers.Serializer):
    areas = serializers.ListField(
        child=serializers.ChoiceField(choices=AccessGrant.Area.choices), min_length=1, max_length=4
    )
    hours = serializers.IntegerField(min_value=1, max_value=72)
    reason = serializers.CharField(max_length=300)


class GrantIssueSerializer(GrantInputSerializer):
    staff_id = serializers.UUIDField()


class PlatformSupportView(PlatformAPIView):
    required_permission = PlatformPermission.SUPPORT_HANDLE


class PlatformTicketListView(PlatformSupportView):
    @extend_schema(
        operation_id="platform_support_list",
        parameters=[TicketFilterSerializer],
        responses=list_of(PlatformTicketSerializer, paged=True),
    )
    def get(self, request):
        wanted = validated(TicketFilterSerializer, request.query_params).get("status")
        with platform_context(request.user.pk):
            # The usual manager needs one restaurant. PostgreSQL's own policy limits this.
            rows = SupportTicket._base_manager.select_related("restaurant")
            if wanted:
                rows = rows.filter(status=wanted)
            page, cursor = newest_first(rows, request)
            results = PlatformTicketSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})

    @extend_schema(
        operation_id="platform_support_open",
        request=PlatformTicketInputSerializer,
        responses={201: TicketDetailSerializer},
    )
    def post(self, request):
        """For a restaurant that called or wrote an email."""
        data = dict(validated(PlatformTicketInputSerializer, request.data))
        restaurant_id = data.pop("restaurant_id")
        if not Restaurant.objects.filter(id=restaurant_id).exists():
            raise NotFound()
        with tenant_context(restaurant_id):
            ticket = services.open_ticket(restaurant_id, author=request.user, **data)
            return detail(ticket, status.HTTP_201_CREATED)


class PlatformTicketDetailView(PlatformSupportView):
    @extend_schema(operation_id="platform_support_detail", responses=TicketDetailSerializer)
    def get(self, request, restaurant_id, ticket_id):
        with tenant_context(restaurant_id):
            return detail(find_ticket(ticket_id))


class PlatformTicketReplyView(PlatformSupportView):
    @extend_schema(
        operation_id="platform_support_reply",
        request=ReplyInputSerializer,
        responses=TicketDetailSerializer,
    )
    def post(self, request, restaurant_id, ticket_id):
        body = validated(ReplyInputSerializer, request.data)["body"]
        with tenant_context(restaurant_id):
            ticket = find_ticket(ticket_id, lock=True)
            services.write(ticket, request.user, body, from_platform=True)
            return detail(ticket)


class PlatformTicketCloseView(PlatformSupportView):
    @extend_schema(
        operation_id="platform_support_close", request=None, responses=TicketDetailSerializer
    )
    def post(self, request, restaurant_id, ticket_id):
        with tenant_context(restaurant_id):
            ticket = find_ticket(ticket_id, lock=True)
            services.close(ticket)
            return detail(ticket)


class PlatformGrantAskView(PlatformSupportView):
    """Ask the restaurant's owners to let oneself look at some areas."""

    @extend_schema(
        operation_id="platform_support_ask",
        request=GrantInputSerializer,
        responses={201: TicketDetailSerializer},
    )
    def post(self, request, restaurant_id, ticket_id):
        data = validated(GrantInputSerializer, request.data)
        staff = PlatformStaff.objects.get(user=request.user)
        with tenant_context(restaurant_id):
            ticket = find_ticket(ticket_id, lock=True)
            services.ask(ticket, staff, request, **data)
            return detail(ticket, status.HTTP_201_CREATED)


class PlatformGrantEndView(PlatformSupportView):
    """Give one's own access back early."""

    @extend_schema(
        operation_id="platform_support_end", request=None, responses=TicketDetailSerializer
    )
    def post(self, request, restaurant_id, ticket_id, grant_id):
        with tenant_context(restaurant_id):
            ticket = find_ticket(ticket_id)
            grant = find_grant(grant_id)
            if grant.ticket_id != ticket.id or grant.staff.user_id != request.user.pk:
                raise NotFound()
            services.end(grant, request)
            return detail(ticket)


class PlatformGrantIssueView(PlatformAPIView):
    """Access without an owner's approval. Only the Platform Owner can do this."""

    required_permission = PlatformPermission.SUPPORT_ISSUE
    recent_password_for = frozenset({"POST"})

    @extend_schema(
        operation_id="platform_support_issue",
        request=GrantIssueSerializer,
        responses={201: TicketDetailSerializer},
    )
    def post(self, request, restaurant_id, ticket_id):
        data = dict(validated(GrantIssueSerializer, request.data))
        staff = PlatformStaff.objects.filter(id=data.pop("staff_id"), is_active=True).first()
        held = staff and effective_permissions(
            staff.role, staff.granted_permissions.values_list("permission", flat=True)
        )
        if not held or PlatformPermission.SUPPORT_HANDLE not in held:
            raise ValidationError({"staff_id": ["This person does not handle support."]})
        with tenant_context(restaurant_id):
            ticket = find_ticket(ticket_id, lock=True)
            services.issue(ticket, staff, request, **data)
            return detail(ticket, status.HTTP_201_CREATED)
