from datetime import timedelta

from django.http import HttpResponse
from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.access.api import TenantAPIView
from apps.access.permissions import Permission
from apps.core import ratelimit

from . import services
from .models import DataExport

PER_DAY = 5


class ExportSerializer(serializers.ModelSerializer):
    """Never includes the file's name or key."""

    class Meta:
        model = DataExport
        fields = ["id", "status", "size", "sha256", "created_at", "expires_at"]
        read_only_fields = fields


class ExportListSerializer(serializers.Serializer):
    results = ExportSerializer(many=True)


class ExportView(TenantAPIView):
    # An owner keeps the right to their data while the restaurant is suspended.
    owner_access_while_suspended = True


class ExportListView(ExportView):
    """The signed-in owner's own exports."""

    required_permissions = {"GET": Permission.DATA_EXPORT, "POST": Permission.DATA_EXPORT}
    recent_password_for = {"POST"}

    @extend_schema(operation_id="export_list", responses=ExportListSerializer)
    def get(self, request, restaurant_id):
        exports = DataExport.objects.filter(
            requested_by=self.access.membership,
            created_at__gt=timezone.now() - timedelta(days=30),
        ).order_by("-id")
        return Response({"results": ExportSerializer(exports, many=True).data})

    @extend_schema(operation_id="export_request", request=None, responses={202: ExportSerializer})
    def post(self, request, restaurant_id):
        ratelimit.hit("export", str(restaurant_id), limit=PER_DAY, window=timedelta(days=1))
        export = services.request_export(request=request, access=self.access)
        return Response(ExportSerializer(export).data, status=status.HTTP_202_ACCEPTED)


class ExportDownloadView(ExportView):
    required_permissions = {"GET": Permission.DATA_EXPORT}
    recent_password_for = {"GET"}

    @extend_schema(
        operation_id="export_download", responses={(200, "application/zip"): OpenApiTypes.BINARY}
    )
    def get(self, request, restaurant_id, export_id):
        export, content = services.download(
            request=request, access=self.access, export_id=export_id
        )
        name = f"{self.access.restaurant.slug}-{export.created_at:%Y-%m-%d}.zip"
        return HttpResponse(
            content,
            content_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store, private",
            },
        )
