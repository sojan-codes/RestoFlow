from rest_framework import serializers

from apps.accounts.serializers import EmailSerializer
from apps.tenancy.models import Branch, Plan

from .models import Membership, PermissionOverride, Role
from .permissions import Permission

PERMISSION_CHOICES = [(p.value, p.value) for p in Permission]


def permission_list():
    return serializers.ListField(child=serializers.ChoiceField(choices=PERMISSION_CHOICES))


class AssignmentInputSerializer(serializers.Serializer):
    role_id = serializers.UUIDField()
    # Must be sent, so that "every branch" is always a deliberate choice.
    branch_id = serializers.UUIDField(allow_null=True, help_text="null means every branch")


class InviteSerializer(EmailSerializer):
    assignments = AssignmentInputSerializer(many=True, allow_empty=False)


class OverrideInputSerializer(serializers.Serializer):
    permission = serializers.ChoiceField(choices=PERMISSION_CHOICES)
    effect = serializers.ChoiceField(choices=PermissionOverride.Effect.choices)
    branch_id = serializers.UUIDField(allow_null=True, help_text="null means every branch")


class RoleChangeSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    permissions = permission_list()
    may_give = permission_list()


class RoleCreateSerializer(RoleChangeSerializer):
    tier = serializers.ChoiceField(choices=Role.Tier.choices)


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=1000, write_only=True)


class JoinedRestaurantSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    slug = serializers.CharField()


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()
    may_give = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["id", "name", "tier", "permissions", "may_give"]
        read_only_fields = fields

    def get_permissions(self, role) -> list[str]:
        return sorted(p.permission for p in role.permissions.all())

    def get_may_give(self, role) -> list[str]:
        return sorted(p.permission for p in role.permissions.all() if p.can_delegate)


class RoleListSerializer(serializers.Serializer):
    results = RoleSerializer(many=True)


class NamedRoleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ["id", "name", "tier"]
        read_only_fields = fields


class NamedBranchSerializer(serializers.ModelSerializer):
    class Meta:
        model = Branch
        fields = ["id", "name"]
        read_only_fields = fields


class AssignmentSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    role = NamedRoleSerializer()
    branch = NamedBranchSerializer(allow_null=True)


class OverrideSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    permission = serializers.CharField()
    effect = serializers.CharField()
    branch = NamedBranchSerializer(allow_null=True)
    set_by_owner = serializers.BooleanField()


class MemberSerializer(serializers.ModelSerializer):
    """Pass context["branch_ids"], so a viewer sees only what concerns their branches."""

    email = serializers.SerializerMethodField()
    full_name = serializers.SerializerMethodField()
    assignments = serializers.SerializerMethodField()
    overrides = serializers.SerializerMethodField()

    class Meta:
        model = Membership
        fields = ["id", "status", "is_owner", "email", "full_name", "assignments", "overrides"]
        read_only_fields = fields

    def _visible(self, rows):
        branch_ids = self.context["branch_ids"]
        return [
            r
            for r in rows
            if branch_ids is None or r.branch_id is None or r.branch_id in branch_ids
        ]

    def get_email(self, member) -> str:
        return member.user.email if member.user else member.invited_email

    def get_full_name(self, member) -> str:
        return member.user.full_name if member.user else ""

    def get_assignments(self, member) -> AssignmentSerializer(many=True):
        return AssignmentSerializer(self._visible(member.branch_assignments.all()), many=True).data

    def get_overrides(self, member) -> OverrideSerializer(many=True):
        return OverrideSerializer(self._visible(member.overrides.all()), many=True).data


class MemberPageSerializer(serializers.Serializer):
    results = MemberSerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)


class PermissionInfoSerializer(serializers.Serializer):
    name = serializers.CharField()
    module = serializers.CharField()
    allowed_in = serializers.ListField(
        child=serializers.CharField(), help_text="Role tiers that may contain it"
    )


class PermissionListSerializer(serializers.Serializer):
    results = PermissionInfoSerializer(many=True)


class BranchAccessSerializer(NamedBranchSerializer):
    permissions = serializers.ListField(child=serializers.CharField())

    class Meta(NamedBranchSerializer.Meta):
        fields = ["id", "name", "timezone", "permissions"]
        read_only_fields = fields


class OwnAccessSerializer(serializers.Serializer):
    is_owner = serializers.BooleanField()
    is_manager = serializers.BooleanField()
    everywhere = serializers.ListField(child=serializers.CharField())
    features = serializers.ListField(
        child=serializers.ChoiceField(choices=Plan.Feature.choices),
        help_text="What the restaurant's plan includes",
    )
    branches = BranchAccessSerializer(many=True)


class RestaurantAuditEntrySerializer(serializers.Serializer):
    """Without addresses or devices: an owner does not need to know where staff were."""

    id = serializers.UUIDField()
    created_at = serializers.DateTimeField()
    action = serializers.CharField()
    actor = serializers.SerializerMethodField()
    target_type = serializers.CharField()
    target_id = serializers.UUIDField(allow_null=True)
    target_name = serializers.SerializerMethodField()
    details = serializers.DictField()

    def get_actor(self, entry) -> str | None:
        return entry.actor.full_name if entry.actor else None

    def get_target_name(self, entry) -> str | None:
        return self.context["member_names"].get(entry.target_id)


class RestaurantAuditPageSerializer(serializers.Serializer):
    results = RestaurantAuditEntrySerializer(many=True)
    next_cursor = serializers.UUIDField(allow_null=True)
