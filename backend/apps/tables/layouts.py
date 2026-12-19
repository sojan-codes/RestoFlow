"""Floor plans: where tables, walls and other things stand."""

from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.access.api import BranchAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit, audit_change, list_of, save_or_conflict
from apps.audit.log import Action
from apps.core import live
from apps.core.errors import Conflict, validated
from apps.tenancy.models import Plan

from .models import DiningTable, Floor, FloorLayout

P = Permission
TABLES = ("round_table", "square_table")
KINDS = [
    *TABLES,
    "chair",
    "sofa",
    "wall",
    "door",
    "window",
    "counter",
    "bar",
    "plant",
    "stairs",
    "toilet",
    "kitchen",
    "text",
]
MOST_OBJECTS = 500


class LayoutObjectSerializer(serializers.Serializer):
    id = serializers.RegexField(r"^[\w-]{1,40}$")
    kind = serializers.ChoiceField(choices=KINDS)
    x = serializers.IntegerField(min_value=0, max_value=10_000)
    y = serializers.IntegerField(min_value=0, max_value=10_000)
    width = serializers.IntegerField(min_value=5, max_value=10_000)
    depth = serializers.IntegerField(min_value=5, max_value=10_000)
    rotation = serializers.IntegerField(min_value=0, max_value=359, default=0)
    table_id = serializers.UUIDField(allow_null=True, default=None)
    label = serializers.CharField(max_length=40, allow_blank=True, default="")

    def validate(self, data):
        if (data["kind"] in TABLES) != (data["table_id"] is not None):
            raise serializers.ValidationError("A table, and nothing else, names its table.")
        if data["table_id"]:
            data["table_id"] = str(data["table_id"])  # As JSON keeps it.
        return data


class FloorLayoutSerializer(serializers.ModelSerializer):
    floor_id = serializers.UUIDField()
    objects = LayoutObjectSerializer(many=True, source="objects_on_it")

    class Meta:
        model = FloorLayout
        fields = [
            "id",
            "floor_id",
            "name",
            "width",
            "depth",
            "objects",
            "is_active",
            "version",
            "updated_at",
        ]
        read_only_fields = fields


class LayoutInputSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=60)
    width = serializers.IntegerField(min_value=200, max_value=10_000)
    depth = serializers.IntegerField(min_value=200, max_value=10_000)
    objects = LayoutObjectSerializer(many=True, max_length=MOST_OBJECTS)

    def validate(self, data):
        ids = [entry["id"] for entry in data["objects"]]
        tables = [entry["table_id"] for entry in data["objects"] if entry["table_id"]]
        if len(set(ids)) < len(ids) or len(set(tables)) < len(tables):
            raise serializers.ValidationError({"objects": ["Something is there twice."]})
        for entry in data["objects"]:
            if entry["x"] > data["width"] or entry["y"] > data["depth"]:
                raise serializers.ValidationError({"objects": ["Something is outside the room."]})
        return data


class LayoutChangeSerializer(LayoutInputSerializer):
    version = serializers.IntegerField(help_text="The version these changes are based on")


class LayoutView(BranchAPIView):
    feature = Plan.Feature.FLOOR_PLANS

    def layouts(self):
        return FloorLayout.objects.filter(branch=self.branch)

    def floor(self, floor_id):
        # Locked, so that two people cannot make two layouts active.
        floor = Floor.objects.select_for_update().filter(id=floor_id, branch=self.branch).first()
        if floor is None:
            raise NotFound()
        return floor

    def layout(self, floor, layout_id):
        row = self.layouts().filter(id=layout_id, floor=floor).first()
        if row is None:
            raise NotFound()
        return row

    def check_tables(self, floor, objects):
        wanted = {entry["table_id"] for entry in objects if entry["table_id"]}
        found = DiningTable.objects.filter(id__in=wanted, floor=floor, is_archived=False)
        if found.count() != len(wanted):
            raise serializers.ValidationError({"objects": ["A table is not on this floor."]})

    def tell(self, layout):
        live.tell(
            [live.branch_group(self.branch.id, live.TABLES)], "table.layout", id=str(layout.id)
        )

    def answer(self, layout, code=status.HTTP_200_OK):
        return Response(FloorLayoutSerializer(layout).data, status=code)


class BranchLayoutsView(LayoutView):
    """The active layouts of every floor, for showing them live."""

    required_permissions = {"GET": P.TABLE_VIEW}

    @extend_schema(operation_id="active_layouts", responses=list_of(FloorLayoutSerializer))
    def get(self, request, restaurant_id, branch_id):
        rows = self.layouts().filter(is_active=True).order_by("floor__position", "id")
        return Response({"results": FloorLayoutSerializer(rows, many=True).data})


class LayoutListView(LayoutView):
    required_permissions = {"GET": P.TABLE_VIEW, "POST": P.FLOOR_EDIT}

    @extend_schema(operation_id="layout_list", responses=list_of(FloorLayoutSerializer))
    def get(self, request, restaurant_id, branch_id, floor_id):
        rows = self.layouts().filter(floor_id=floor_id).order_by("-is_active", "name")
        return Response({"results": FloorLayoutSerializer(rows, many=True).data})

    @extend_schema(
        operation_id="layout_add",
        request=LayoutInputSerializer,
        responses={201: FloorLayoutSerializer},
    )
    def post(self, request, restaurant_id, branch_id, floor_id):
        """The first layout of a floor is active at once."""
        data = validated(LayoutInputSerializer, request.data)
        floor = self.floor(floor_id)
        self.check_tables(floor, data["objects"])
        if self.layouts().filter(floor=floor).count() >= 20:
            raise Conflict("A floor can have 20 layouts. Remove one first.", code="too_many")
        row = save_or_conflict(
            lambda: FloorLayout.objects.create(
                restaurant=self.access.restaurant,
                branch=self.branch,
                floor=floor,
                name=data["name"],
                width=data["width"],
                depth=data["depth"],
                objects_on_it=data["objects"],
                is_active=not self.layouts().filter(floor=floor).exists(),
            )
        )
        audit(self, Action.RECORD_ADDED, row, name=f"{floor.name}, {row.name}")
        self.tell(row)
        return self.answer(row, status.HTTP_201_CREATED)


class LayoutDetailView(LayoutView):
    required_permissions = {"PUT": P.FLOOR_EDIT}

    @extend_schema(
        operation_id="layout_change",
        request=LayoutChangeSerializer,
        responses=FloorLayoutSerializer,
    )
    def put(self, request, restaurant_id, branch_id, floor_id, layout_id):
        data = validated(LayoutChangeSerializer, request.data)
        floor = self.floor(floor_id)
        row = self.layout(floor, layout_id)
        if row.version != data.pop("version"):
            raise Conflict("Someone else changed this plan meanwhile.", code="version_conflict")
        self.check_tables(floor, data["objects"])
        data["objects_on_it"] = data.pop("objects")
        before = {name: getattr(row, name) for name in data}
        for name, value in data.items():
            setattr(row, name, value)
        row.version += 1
        save_or_conflict(row.save)
        audit_change(self, row, before, data, name=f"{floor.name}, {row.name}")
        self.tell(row)
        return self.answer(row)


class LayoutActivateView(LayoutView):
    required_permissions = {"POST": P.FLOOR_EDIT}

    @extend_schema(operation_id="layout_activate", request=None, responses=FloorLayoutSerializer)
    def post(self, request, restaurant_id, branch_id, floor_id, layout_id):
        floor = self.floor(floor_id)
        row = self.layout(floor, layout_id)
        if not row.is_active:
            self.layouts().filter(floor=floor, is_active=True).update(is_active=False)
            row.is_active = True
            row.save()
            changed = ({"is_active": False}, {"is_active": True})
            audit_change(self, row, *changed, name=f"{floor.name}, {row.name}")
            self.tell(row)
        return self.answer(row)


class LayoutRemoveView(LayoutView):
    required_permissions = {"POST": P.FLOOR_EDIT}

    @extend_schema(operation_id="layout_remove", request=None, responses={204: None})
    def post(self, request, restaurant_id, branch_id, floor_id, layout_id):
        floor = self.floor(floor_id)
        row = self.layout(floor, layout_id)
        if row.is_active and self.layouts().filter(floor=floor).count() > 1:
            raise Conflict("Use another layout first.", code="layout_active")
        audit(self, Action.RECORD_REMOVED, row, name=f"{floor.name}, {row.name}")
        self.tell(row)
        row.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)
