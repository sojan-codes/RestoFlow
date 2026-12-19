import logging

from django.conf import settings
from django.db import DatabaseError, connection
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.tenancy.models import Restaurant

logger = logging.getLogger(__name__)


class HealthSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["ok", "unavailable"])
    database = serializers.BooleanField()


class HealthView(APIView):
    """Reports whether the API can reach its database. Public, and gives no error details."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses={200: HealthSerializer, 503: HealthSerializer})
    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
        except DatabaseError:
            logger.exception("Health check could not reach the database")
            return Response(
                {"status": "unavailable", "database": False},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        return Response({"status": "ok", "database": True})


class SiteInfoSerializer(serializers.Serializer):
    is_single = serializers.BooleanField(help_text="The website of one restaurant")
    slug = serializers.CharField(allow_null=True, help_text="Of that restaurant, once it exists")
    name = serializers.CharField(allow_null=True)


class SiteInfoView(APIView):
    """Whether this is the shared platform, or the website of one restaurant."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(operation_id="site_info", responses=SiteInfoSerializer)
    def get(self, request):
        only = None
        if settings.SINGLE_RESTAURANT:
            only = Restaurant.objects.filter(status="active").order_by("created_at").first()
        data = {
            "is_single": settings.SINGLE_RESTAURANT,
            "slug": only.slug if only else None,
            "name": only.name if only else None,
        }
        return Response(SiteInfoSerializer(data).data)
