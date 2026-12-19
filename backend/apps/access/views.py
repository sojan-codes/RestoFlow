from datetime import timedelta

from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit.models import AuditLog
from apps.audit.serializers import AuditFilterSerializer
from apps.core import ratelimit
from apps.core.errors import validated
from apps.core.pagination import PageQuerySerializer, newest_first

from . import management
from .api import MEMBER_OR_SUPPORT, TenantAPIView
from .invitations import accept_invitation
from .models import Membership, Role
from .permissions import ALLOWED_IN, Permission
from .resolver import EVERYWHERE
from .serializers import (
    AcceptInvitationSerializer,
    AssignmentInputSerializer,
    InviteSerializer,
    JoinedRestaurantSerializer,
    MemberPageSerializer,
    MemberSerializer,
    OverrideInputSerializer,
    OwnAccessSerializer,
    PermissionListSerializer,
    RestaurantAuditEntrySerializer,
    RestaurantAuditPageSerializer,
    RoleChangeSerializer,
    RoleCreateSerializer,
    RoleListSerializer,
    RoleSerializer,
)

INVITATIONS_PER_DAY = 100
INVITATIONS_PER_RECIPIENT = 3


class OwnAccessView(TenantAPIView):
    """What the signed-in member may do, for deciding what to show. The API still checks."""

    required_permissions = {"GET": MEMBER_OR_SUPPORT}

    @extend_schema(operation_id="own_access", responses=OwnAccessSerializer)
    def get(self, request, restaurant_id):
        access = self.access
        branches = []
        for branch in access.branches().order_by("name"):
            branch.permissions = sorted(access.permissions_at(branch.id))
            branches.append(branch)
        data = {
            "is_owner": access.is_owner,
            "is_manager": access.is_manager,
            "everywhere": sorted(access.permissions_at(EVERYWHERE)),
            "features": access.restaurant.features(),
            "branches": branches,
        }
        return Response(OwnAccessSerializer(data).data)


class PermissionListView(TenantAPIView):
    """Every permission a role can contain, grouped by module."""

    required_permissions = {"GET": Permission.STAFF_VIEW}
    any_branch = True

    @extend_schema(operation_id="permission_list", responses=PermissionListSerializer)
    def get(self, request, restaurant_id):
        results = [
            {
                "name": permission,
                "module": permission.split(".")[0],
                "allowed_in": [
                    tier for tier, allowed in ALLOWED_IN.items() if permission in allowed
                ],
            }
            for permission in Permission
            if permission in ALLOWED_IN["manager"]
        ]
        return Response({"results": results})


# --- roles ---------------------------------------------------------------------------------


def role_response(role, code=status.HTTP_200_OK):
    fresh = Role.objects.prefetch_related("permissions").get(id=role.id)
    return Response(RoleSerializer(fresh).data, status=code)


class RoleListView(TenantAPIView):
    required_permissions = {"GET": Permission.STAFF_VIEW, "POST": Permission.ROLE_MANAGE}

    @property
    def any_branch(self):
        return self.request.method in ("GET", "HEAD")  # Roles belong to the whole restaurant.

    @extend_schema(operation_id="role_list", responses=RoleListSerializer)
    def get(self, request, restaurant_id):
        roles = Role.objects.prefetch_related("permissions").order_by("-tier", "name")
        return Response({"results": RoleSerializer(roles, many=True).data})

    @extend_schema(
        operation_id="role_create", request=RoleCreateSerializer, responses={201: RoleSerializer}
    )
    def post(self, request, restaurant_id):
        data = validated(RoleCreateSerializer, request.data)
        role = management.create_role(request=request, **data)
        return role_response(role, status.HTTP_201_CREATED)


class RoleDetailView(TenantAPIView):
    required_permissions = {"PUT": Permission.ROLE_MANAGE}

    @extend_schema(
        operation_id="role_change", request=RoleChangeSerializer, responses=RoleSerializer
    )
    def put(self, request, restaurant_id, role_id):
        data = validated(RoleChangeSerializer, request.data)
        return role_response(management.change_role(request=request, role_id=role_id, **data))


class RoleRemoveView(TenantAPIView):
    required_permissions = {"POST": Permission.ROLE_MANAGE}

    @extend_schema(operation_id="role_remove", request=None, responses={204: None})
    def post(self, request, restaurant_id, role_id):
        management.delete_role(request=request, role_id=role_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- members -------------------------------------------------------------------------------


class MemberView(TenantAPIView):
    """Base for member pages. What may really be done is decided in management.py."""

    required_permissions = {"POST": Permission.STAFF_MANAGE}
    any_branch = True

    def visible_members(self):
        """Members at the branches where the viewer may see staff."""
        members = (
            Membership.objects.exclude(status=Membership.Status.REMOVED)
            .select_related("user")
            .prefetch_related(
                "branch_assignments__role",
                "branch_assignments__branch",
                "overrides__branch",
            )
        )
        branch_ids = self.access.branches_with(Permission.STAFF_VIEW)
        if branch_ids is not None:
            here = Membership.objects.filter(
                Q(branch_assignments__branch__in=branch_ids)
                | Q(branch_assignments__isnull=False, branch_assignments__branch=None)
            )
            members = members.filter(id__in=here.values("id"))
        return members, {"branch_ids": branch_ids}

    def member_response(self, member_id, code=status.HTTP_200_OK):
        members, context = self.visible_members()
        member = members.filter(id=member_id).first()
        if member is None:
            # After a change, the person may no longer work where the viewer can see them.
            if self.request.method == "POST":
                return Response(status=status.HTTP_204_NO_CONTENT)
            raise NotFound()
        return Response(MemberSerializer(member, context=context).data, status=code)


class MemberListView(MemberView):
    required_permissions = {"GET": Permission.STAFF_VIEW, "POST": Permission.STAFF_MANAGE}

    @extend_schema(
        operation_id="member_list", parameters=[PageQuerySerializer], responses=MemberPageSerializer
    )
    def get(self, request, restaurant_id):
        members, context = self.visible_members()
        page, cursor = newest_first(members, request)
        results = MemberSerializer(page, many=True, context=context).data
        return Response({"results": results, "next_cursor": cursor})

    @extend_schema(
        operation_id="member_invite", request=InviteSerializer, responses={201: MemberSerializer}
    )
    def post(self, request, restaurant_id):
        data = validated(InviteSerializer, request.data)
        ratelimit.hit(
            "invite.restaurant",
            str(restaurant_id),
            limit=INVITATIONS_PER_DAY,
            window=timedelta(days=1),
        )
        ratelimit.hit(
            "invite.recipient",
            data["email"],
            limit=INVITATIONS_PER_RECIPIENT,
            window=timedelta(hours=1),
        )
        member = management.invite_member(request=request, **data)
        return self.member_response(member.id, status.HTTP_201_CREATED)


class MemberDetailView(MemberView):
    required_permissions = {"GET": Permission.STAFF_VIEW}

    @extend_schema(operation_id="member_detail", responses=MemberSerializer)
    def get(self, request, restaurant_id, member_id):
        return self.member_response(member_id)


class MemberSuspendView(MemberView):
    @extend_schema(operation_id="member_suspend", request=None, responses=MemberSerializer)
    def post(self, request, restaurant_id, member_id):
        management.suspend_member(request=request, member_id=member_id)
        return self.member_response(member_id)


class MemberReinstateView(MemberView):
    @extend_schema(operation_id="member_reinstate", request=None, responses=MemberSerializer)
    def post(self, request, restaurant_id, member_id):
        management.reinstate_member(request=request, member_id=member_id)
        return self.member_response(member_id)


class MemberRemoveView(MemberView):
    """Removes a member, or cancels an invitation."""

    @extend_schema(operation_id="member_remove", request=None, responses={204: None})
    def post(self, request, restaurant_id, member_id):
        management.remove_member(request=request, member_id=member_id)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MemberRoleAddView(MemberView):
    @extend_schema(
        operation_id="member_role_add",
        request=AssignmentInputSerializer,
        responses=MemberSerializer,
    )
    def post(self, request, restaurant_id, member_id):
        data = validated(AssignmentInputSerializer, request.data)
        management.add_role(request=request, member_id=member_id, **data)
        return self.member_response(member_id)


class MemberRoleRemoveView(MemberView):
    @extend_schema(operation_id="member_role_remove", request=None, responses=MemberSerializer)
    def post(self, request, restaurant_id, member_id, assignment_id):
        management.remove_role(request=request, member_id=member_id, assignment_id=assignment_id)
        return self.member_response(member_id)


class MemberOverrideSetView(MemberView):
    @extend_schema(
        operation_id="member_override_set",
        request=OverrideInputSerializer,
        responses=MemberSerializer,
    )
    def post(self, request, restaurant_id, member_id):
        data = validated(OverrideInputSerializer, request.data)
        management.set_override(request=request, member_id=member_id, **data)
        return self.member_response(member_id)


class MemberOverrideRemoveView(MemberView):
    @extend_schema(operation_id="member_override_remove", request=None, responses=MemberSerializer)
    def post(self, request, restaurant_id, member_id, override_id):
        management.remove_override(request=request, member_id=member_id, override_id=override_id)
        return self.member_response(member_id)


class InvitationAcceptView(APIView):
    """Join the restaurant named in an invitation. Needs the invited account."""

    @extend_schema(
        operation_id="invitation_accept",
        request=AcceptInvitationSerializer,
        responses=JoinedRestaurantSerializer,
    )
    def post(self, request):
        token = validated(AcceptInvitationSerializer, request.data)["token"]
        restaurant = accept_invitation(request=request, token=token)
        return Response(JoinedRestaurantSerializer(restaurant).data)


# --- audit log -----------------------------------------------------------------------------


class RestaurantAuditLogView(TenantAPIView):
    """This restaurant's own events. PostgreSQL shows no others here."""

    required_permissions = {"GET": Permission.AUDIT_VIEW}

    @extend_schema(
        operation_id="restaurant_audit_log",
        parameters=[AuditFilterSerializer, PageQuerySerializer],
        responses=RestaurantAuditPageSerializer,
    )
    def get(self, request, restaurant_id):
        filters = validated(AuditFilterSerializer, request.query_params)
        page, cursor = newest_first(
            AuditLog.objects.select_related("actor").filter(**filters), request
        )
        members = Membership.objects.select_related("user").filter(
            id__in=[e.target_id for e in page if e.target_type == "membership"]
        )
        names = {m.id: m.user.full_name if m.user else m.invited_email for m in members}
        results = RestaurantAuditEntrySerializer(
            page, many=True, context={"member_names": names}
        ).data
        return Response({"results": results, "next_cursor": cursor})
