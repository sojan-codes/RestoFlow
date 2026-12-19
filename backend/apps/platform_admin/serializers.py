from rest_framework import serializers

from apps.accounts.models import User
from apps.accounts.serializers import EmailSerializer
from apps.audit.models import AuditLog
from apps.tenancy.models import Restaurant

from .models import PlatformSettings, PlatformStaff
from .permissions import ASSIGNABLE, PlatformPermission, effective_permissions

PERMISSION_CHOICES = [(p.value, p.value) for p in PlatformPermission]


class StaffChangeSerializer(serializers.Serializer):
    # "owner" is not a choice: Owners are created only on the server.
    role = serializers.ChoiceField(choices=["admin", "support"])
    # Required, even if empty, so nobody gets permissions the Owner did not name.
    permissions = serializers.ListField(child=serializers.ChoiceField(choices=PERMISSION_CHOICES))

    def validate(self, data):
        if refused := set(data["permissions"]) - ASSIGNABLE[data["role"]]:
            raise serializers.ValidationError(
                {"permissions": [f"{p} cannot be given to this role." for p in sorted(refused)]}
            )
        return data


class StaffAppointSerializer(EmailSerializer, StaffChangeSerializer):
    def validate(self, data):
        data = super().validate(data)
        data["user"] = User.objects.filter(email=data["email"], is_active=True).first()
        if data["user"] is None:
            raise serializers.ValidationError(
                {"email": ["No active account uses this email. Ask the person to register first."]}
            )
        return data


class StaffSerializer(serializers.ModelSerializer):
    email = serializers.EmailField(source="user.email")
    full_name = serializers.CharField(source="user.full_name")
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = PlatformStaff
        fields = ["id", "email", "full_name", "role", "permissions", "is_active", "created_at"]
        read_only_fields = fields

    def get_permissions(self, staff) -> list[str]:
        granted = [p.permission for p in staff.granted_permissions.all()]
        return sorted(effective_permissions(staff.role, granted))


class StaffListSerializer(serializers.Serializer):
    results = StaffSerializer(many=True)


class PlatformRestaurantSerializer(serializers.ModelSerializer):
    """Account details only. Nothing about what happens inside the restaurant."""

    plan_id = serializers.UUIDField(allow_null=True)
    plan = serializers.SerializerMethodField(help_text="Its name. Empty for no limits.")

    class Meta:
        model = Restaurant
        fields = ["id", "name", "slug", "status", "plan_id", "plan", "created_at"]
        read_only_fields = fields

    def get_plan(self, restaurant) -> str | None:
        return restaurant.plan.name if restaurant.plan else None


class PlatformRestaurantPageSerializer(serializers.Serializer):
    results = PlatformRestaurantSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class SuspendSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class AuditActorSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    email = serializers.EmailField()


class AuditLogSerializer(serializers.ModelSerializer):
    actor = serializers.SerializerMethodField()
    details = serializers.DictField()

    class Meta:
        model = AuditLog
        fields = [
            "id",
            "created_at",
            "action",
            "source",
            "actor",
            "target_type",
            "target_id",
            "ip",
            "details",
        ]
        read_only_fields = fields

    def get_actor(self, entry) -> AuditActorSerializer(allow_null=True):
        return AuditActorSerializer(entry.actor).data if entry.actor else None


class AuditLogPageSerializer(serializers.Serializer):
    results = AuditLogSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class PlatformSettingsSerializer(serializers.Serializer):
    audit_retention_months = serializers.IntegerField(
        min_value=PlatformSettings.MIN_RETENTION_MONTHS,
        max_value=PlatformSettings.MAX_RETENTION_MONTHS,
    )
