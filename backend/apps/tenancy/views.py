from drf_spectacular.utils import extend_schema
from rest_framework.response import Response

from apps.access.api import ANY_MEMBER, BranchAPIView, TenantAPIView

from .serializers import BranchListSerializer, BranchSerializer, RestaurantSerializer


class RestaurantDetailView(TenantAPIView):
    required_permissions = {"GET": ANY_MEMBER}

    @extend_schema(operation_id="restaurant_detail", responses=RestaurantSerializer)
    def get(self, request, restaurant_id):
        return Response(RestaurantSerializer(self.access.restaurant).data)


class BranchListView(TenantAPIView):
    """Branches the signed-in member may work at."""

    required_permissions = {"GET": ANY_MEMBER}

    @extend_schema(operation_id="branch_list", responses=BranchListSerializer)
    def get(self, request, restaurant_id):
        branches = self.access.branches().order_by("name")
        return Response({"results": BranchSerializer(branches, many=True).data})


class BranchDetailView(BranchAPIView):
    required_permissions = {"GET": ANY_MEMBER}

    @extend_schema(operation_id="branch_detail", responses=BranchSerializer)
    def get(self, request, restaurant_id, branch_id):
        return Response(BranchSerializer(self.branch).data)
