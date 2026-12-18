from datetime import timedelta

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.reauth import require_recent_password
from apps.accounts.serializers import EmailSerializer
from apps.core import ratelimit
from apps.core.errors import validated
from apps.platform_admin.access import PlatformAPIView
from apps.platform_admin.permissions import PlatformPermission

from . import ownership
from .api import TenantAPIView
from .models import Membership, OwnershipChange
from .permissions import Permission
from .serializers import AcceptInvitationSerializer, JoinedRestaurantSerializer

REQUESTS_PER_DAY = 10


class OwnerSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email")
    full_name = serializers.CharField(source="user.full_name")

    class Meta:
        model = Membership
        fields = ["id", "email", "full_name"]
        read_only_fields = fields


class OwnershipChangeSerializer(serializers.ModelSerializer):
    target_id = serializers.UUIDField(read_only=True, allow_null=True)

    class Meta:
        model = OwnershipChange
        fields = [
            "id",
            "kind",
            "status",
            "email",
            "target_id",
            "replaces_owners",
            "not_before",
            "expires_at",
            "created_at",
        ]
        read_only_fields = fields


class OwnersSerializer(serializers.Serializer):
    owners = OwnerSerializer(many=True)
    changes = OwnershipChangeSerializer(many=True)


class ConfirmNameSerializer(serializers.Serializer):
    confirm_name = serializers.CharField(
        max_length=150, help_text="The restaurant's name, typed by the person as confirmation"
    )


class NewOwnerSerializer(EmailSerializer, ConfirmNameSerializer):
    pass


class RecoverySerializer(NewOwnerSerializer):
    # Choices instead of free text, so no personal documents end up in the log.
    methods = serializers.ListField(
        child=serializers.ChoiceField(
            choices=[
                "business_registration",
                "government_id",
                "known_phone_number",
                "in_person",
                "video_call",
            ]
        ),
        help_text="How the person was verified. At least two different ways.",
    )
    case = serializers.RegexField(
        r"^[A-Za-z0-9 ._/#-]+$", max_length=60, help_text="Reference to the file with the evidence"
    )
    replaces_owners = serializers.BooleanField(
        help_text="Whether all current owners lose their access"
    )

    def validate_methods(self, value):
        if len(set(value)) < 2:
            raise serializers.ValidationError("Verify the person in at least two different ways.")
        return sorted(set(value))


# --- for owners ----------------------------------------------------------------------------


class OwnerActionView(TenantAPIView):
    required_permissions = {"POST": Permission.OWNERSHIP_MANAGE}
    recent_password_for = {"POST"}

    def limit(self):
        ratelimit.hit(
            "ownership", str(self.access.restaurant.id), limit=REQUESTS_PER_DAY, window=timedelta(1)
        )

    def check_name(self, data):
        if data.pop("confirm_name") != self.access.restaurant.name:
            raise serializers.ValidationError(
                {"confirm_name": ["This is not the name of the restaurant."]}
            )
        return data


class OwnerListView(TenantAPIView):
    required_permissions = {"GET": Permission.OWNERSHIP_MANAGE}

    @extend_schema(operation_id="owner_list", responses=OwnersSerializer)
    def get(self, request, restaurant_id):
        data = {
            "owners": ownership.active_owners().select_related("user").order_by("id"),
            "changes": ownership.open_changes().order_by("id"),
        }
        return Response(OwnersSerializer(data).data)


class OwnerInviteView(OwnerActionView):
    """Ask to add another owner. It continues with a link sent to the owner who asks."""

    transfer = False

    @extend_schema(
        operation_id="owner_invite",
        request=NewOwnerSerializer,
        responses={202: OwnershipChangeSerializer},
    )
    def post(self, request, restaurant_id):
        data = self.check_name(validated(NewOwnerSerializer, request.data))
        self.limit()
        row = ownership.request_new_owner(request=request, transfer=self.transfer, **data)
        return Response(OwnershipChangeSerializer(row).data, status=status.HTTP_202_ACCEPTED)


class OwnershipTransferView(OwnerInviteView):
    """Ask to hand one's own ownership to someone else. Continues like an invitation."""

    transfer = True

    @extend_schema(
        operation_id="ownership_transfer",
        request=NewOwnerSerializer,
        responses={202: OwnershipChangeSerializer},
    )
    def post(self, request, restaurant_id):
        return super().post(request, restaurant_id)


class OwnerRemoveView(OwnerActionView):
    """Ask to remove an owner, or to step down oneself."""

    @extend_schema(
        operation_id="owner_remove",
        request=ConfirmNameSerializer,
        responses={202: OwnershipChangeSerializer},
    )
    def post(self, request, restaurant_id, member_id):
        self.check_name(validated(ConfirmNameSerializer, request.data))
        self.limit()
        row = ownership.request_removal(request=request, member_id=member_id)
        return Response(OwnershipChangeSerializer(row).data, status=status.HTTP_202_ACCEPTED)


class OwnershipCancelView(TenantAPIView):
    """Stop a change that has not taken effect. Needs no password, so it is always quick."""

    required_permissions = {"POST": Permission.OWNERSHIP_MANAGE}

    @extend_schema(operation_id="ownership_cancel", request=None, responses={204: None})
    def post(self, request, restaurant_id, change_id):
        ownership.cancel_change(request=request, change_id=change_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- links from emails ---------------------------------------------------------------------


class OwnershipConfirmView(APIView):
    @extend_schema(
        operation_id="ownership_confirm",
        request=AcceptInvitationSerializer,
        responses=OwnershipChangeSerializer,
    )
    def post(self, request):
        require_recent_password(request)
        token = validated(AcceptInvitationSerializer, request.data)["token"]
        row = ownership.confirm_change(request=request, token=token)
        return Response(OwnershipChangeSerializer(row).data)


class OwnershipAcceptView(APIView):
    @extend_schema(
        operation_id="ownership_accept",
        request=AcceptInvitationSerializer,
        responses=JoinedRestaurantSerializer,
    )
    def post(self, request):
        require_recent_password(request)
        token = validated(AcceptInvitationSerializer, request.data)["token"]
        restaurant = ownership.accept_ownership(request=request, token=token)
        return Response(JoinedRestaurantSerializer(restaurant).data)


# --- for Platform Owners -------------------------------------------------------------------


class RecoveryListSerializer(serializers.Serializer):
    results = OwnershipChangeSerializer(many=True)


class RecoveryListView(PlatformAPIView):
    required_permission = PlatformPermission.OWNERSHIP_RECOVER
    recent_password_for = {"POST"}

    @extend_schema(operation_id="platform_recovery_list", responses=RecoveryListSerializer)
    def get(self, request, restaurant_id):
        rows = ownership.recoveries(restaurant_id)
        return Response({"results": OwnershipChangeSerializer(rows, many=True).data})

    @extend_schema(
        operation_id="platform_recovery_start",
        request=RecoverySerializer,
        responses={201: OwnershipChangeSerializer},
    )
    def post(self, request, restaurant_id):
        data = validated(RecoverySerializer, request.data)
        row = ownership.start_recovery(request=request, restaurant_id=restaurant_id, **data)
        return Response(OwnershipChangeSerializer(row).data, status=status.HTTP_201_CREATED)


class RecoveryCancelView(PlatformAPIView):
    required_permission = PlatformPermission.OWNERSHIP_RECOVER

    @extend_schema(operation_id="platform_recovery_cancel", request=None, responses={204: None})
    def post(self, request, restaurant_id, change_id):
        ownership.cancel_recovery(request=request, restaurant_id=restaurant_id, change_id=change_id)
        return Response(status=status.HTTP_204_NO_CONTENT)
