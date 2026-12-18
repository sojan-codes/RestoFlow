from django.conf import settings
from django.db.models import Exists, OuterRef
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.access.api import BranchAPIView
from apps.access.permissions import Permission
from apps.access.resources import SameBranch, audit_change
from apps.core import live
from apps.core.errors import Conflict, validated
from apps.orders.models import TableSession
from apps.tenancy.public import PublicRestaurantView

from .models import DiningTable, Floor, TableQr


class FloorSerializer(serializers.ModelSerializer):
    class Meta:
        model = Floor
        fields = ["id", "name", "position"]
        read_only_fields = ["id"]


class DiningTableSerializer(serializers.ModelSerializer):
    floor_id = SameBranch(queryset=Floor.objects, source="floor")
    seats = serializers.IntegerField(min_value=1, max_value=100)
    is_occupied = serializers.SerializerMethodField()

    class Meta:
        model = DiningTable
        fields = ["id", "floor_id", "label", "seats", "cleaning_status", "is_occupied"]
        read_only_fields = ["id", "cleaning_status"]

    def get_is_occupied(self, table) -> bool:
        return getattr(table, "is_occupied", False)


def with_occupancy(tables, view=None):
    visits = TableSession.objects.filter(table=OuterRef("pk"), closed_at=None)
    return tables.annotate(is_occupied=Exists(visits))


def refuse_occupied(table):
    if table.is_occupied:
        raise Conflict("Guests are sitting there.", code="table_occupied")


class TableQrSerializer(serializers.Serializer):
    table_id = serializers.UUIDField()
    label = serializers.CharField(source="table.label")
    url = serializers.SerializerMethodField()

    def get_url(self, code) -> str:
        return f"{settings.FRONTEND_URL}/r/{self.context['slug']}/t/{code.token}"


class CleaningSerializer(serializers.Serializer):
    cleaning_status = serializers.ChoiceField(choices=DiningTable.Cleaning.choices)


class PublicTableSerializer(serializers.Serializer):
    label = serializers.CharField(source="table.label")
    branch_id = serializers.UUIDField()
    branch_name = serializers.CharField(source="branch.name")


class TableView(BranchAPIView):
    def table(self, table_id):
        table = (
            DiningTable.objects.select_for_update()
            .filter(id=table_id, branch=self.branch, is_archived=False)
            .first()
        )
        if table is None:
            raise NotFound()
        return table


class TableQrView(TableView):
    """The address behind a table's QR code. Posting replaces it, for example after misuse."""

    required_permissions = {"GET": Permission.TABLE_MANAGE, "POST": Permission.TABLE_MANAGE}

    def answer(self, code):
        context = {"slug": self.access.restaurant.slug}
        return Response(TableQrSerializer(code, context=context).data)

    @extend_schema(operation_id="table_qr", responses=TableQrSerializer)
    def get(self, request, restaurant_id, branch_id, table_id):
        return self.answer(TableQr.for_table(self.table(table_id)))

    @extend_schema(operation_id="table_qr_replace", request=None, responses=TableQrSerializer)
    def post(self, request, restaurant_id, branch_id, table_id):
        table = self.table(table_id)
        code = TableQr.replace(table)
        audit_change(self, table, {}, {"qr_code": "replaced"}, name=table.label)
        return self.answer(code)


class TableCleaningView(TableView):
    required_permissions = {"POST": Permission.TABLE_STATUS}

    @extend_schema(
        operation_id="table_cleaning", request=CleaningSerializer, responses=DiningTableSerializer
    )
    def post(self, request, restaurant_id, branch_id, table_id):
        table = self.table(table_id)
        table.cleaning_status = validated(CleaningSerializer, request.data)["cleaning_status"]
        table.save()
        live.table_changed(table)
        fresh = with_occupancy(DiningTable.objects.filter(id=table.id)).get()
        return Response(DiningTableSerializer(fresh).data)


class PublicTableView(PublicRestaurantView):
    """Which table a QR code belongs to."""

    @extend_schema(operation_id="public_table", responses=PublicTableSerializer)
    def get(self, request, slug, token):
        code = TableQr.find(token)
        if code is None:
            raise NotFound()
        return Response(PublicTableSerializer(code).data)
