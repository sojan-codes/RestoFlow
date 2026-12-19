"""Endpoints for ordinary records: list, add, change and remove.

For tables without rules of their own, such as suppliers or floors. Anything with a state or
consequences, such as an order or a payment, gets its own views and services instead.
"""

from functools import cache

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.urls import path
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response

from apps.audit.log import Action, record
from apps.core.errors import Conflict
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.tenancy.models import Branch

from .api import BranchAPIView, TenantAPIView

UNIQUE_VIOLATION = "23505"


def money(**options):
    return serializers.DecimalField(max_digits=12, decimal_places=2, **({"min_value": 0} | options))


class SameBranch(serializers.PrimaryKeyRelatedField):
    """A link to a record of the branch in the address. Give it queryset=Model.objects."""

    def get_queryset(self):
        return super().get_queryset().filter(branch=self.context["view"].branch)


def list_of(serializer_class, *, paged=False):
    """Describes {"results": [...]} for the API schema."""
    return _list_class(serializer_class, paged)


@cache  # The schema must see one class, however many endpoints use it.
def _list_class(serializer_class, paged):
    fields = {"results": serializer_class(many=True)}
    if paged:
        fields["next_cursor"] = serializers.UUIDField(allow_null=True)
    name = serializer_class.__name__.removesuffix("Serializer") + ("Page" if paged else "List")
    return type(f"{name}Serializer", (serializers.Serializer,), fields)


def save_or_conflict(save):
    """Run a save, and turn a duplicate into an answer people understand."""
    try:
        with transaction.atomic():
            return save()
    except IntegrityError as error:
        if getattr(error.__cause__, "sqlstate", None) == UNIQUE_VIOLATION:
            raise Conflict("There is already one like this.", code="duplicate") from error
        raise


def audit(view, action, target, **details):
    record(
        action,
        actor=view.request.user,
        request=view.request,
        target=target,
        restaurant_id=view.access.restaurant.id,
        **details,
    )


class BranchNameSerializer(serializers.ModelSerializer):
    """For lists that cover several branches."""

    class Meta:
        model = Branch
        fields = ["id", "name"]
        read_only_fields = fields


def where_allowed(rows, access, permission):
    """Only those of branches where this person holds the permission. For views with any_branch."""
    places = access.branches_with(permission)
    return rows if places is None else rows.filter(branch_id__in=places)


def audit_change(view, target, before, after, *, name="", values=()):
    """Record which fields changed, and for those in `values` also how."""
    fields = sorted(k for k in after if before.get(k) != after[k])
    if fields:
        changes = [f"{k}: {before.get(k)} to {after[k]}" for k in fields if k in values]
        audit(view, Action.RECORD_CHANGED, target, name=name, fields=fields, changes=changes)


def resource(
    prefix,
    serializer_class,
    *,
    read,
    write,
    name=None,
    at_branch=False,
    order=("name",),
    archive=False,
    paged=False,
    related=(),
    values=(),
    label=lambda row: getattr(row, "name", ""),
    limit_to=None,
    before_remove=None,
):
    """URL patterns for one kind of record.

    prefix     the path, such as "suppliers"
    read/write the permission for seeing and for changing
    archive    keep the row with is_archived, because older records may refer to it
    values     fields whose old and new value the audit log keeps, such as a price
    label      what the audit log calls the record. Never a person's name.
    limit_to   takes (queryset, view) and returns what this person may see
    """
    model = serializer_class.Meta.model
    name = name or model._meta.model_name
    base = BranchAPIView if at_branch else TenantAPIView
    listing = list_of(serializer_class, paged=paged)

    class Base(base):
        def rows(self):
            rows = model.objects.select_related(*related)
            if at_branch:
                rows = rows.filter(branch=self.branch)
            if archive:
                rows = rows.filter(is_archived=False)
            return limit_to(rows, self) if limit_to else rows

        def row(self, record_id):
            row = self.rows().select_for_update(of=("self",)).filter(id=record_id).first()
            if row is None:
                raise NotFound()
            return row

        def serializer(self, *args, **options):
            return serializer_class(*args, context={"view": self}, **options)

    class ListView(Base):
        required_permissions = {"GET": read, "POST": write}

        @extend_schema(
            operation_id=f"{name}_list",
            parameters=[PageQuerySerializer] if paged else [],
            responses=listing,
        )
        def get(self, request, **kwargs):
            if paged:
                page, cursor = newest_first(self.rows(), request)
                return Response(
                    {"results": self.serializer(page, many=True).data, "next_cursor": cursor}
                )
            rows = self.rows().order_by(*order, "id")
            return Response({"results": self.serializer(rows, many=True).data})

        @extend_schema(
            operation_id=f"{name}_add", request=serializer_class, responses={201: serializer_class}
        )
        def post(self, request, **kwargs):
            serializer = self.serializer(data=request.data)
            serializer.is_valid(raise_exception=True)
            owner = {"restaurant": self.access.restaurant}
            if at_branch:
                owner["branch"] = self.branch
            row = save_or_conflict(lambda: serializer.save(**owner))
            audit(self, Action.RECORD_ADDED, row, name=label(row))
            return Response(self.serializer(row).data, status=status.HTTP_201_CREATED)

    class DetailView(Base):
        required_permissions = {"PUT": write}

        @extend_schema(
            operation_id=f"{name}_change", request=serializer_class, responses=serializer_class
        )
        def put(self, request, record_id, **kwargs):
            row = self.row(record_id)
            before = self.serializer(row).data
            serializer = self.serializer(row, data=request.data)
            serializer.is_valid(raise_exception=True)
            row = save_or_conflict(serializer.save)
            after = self.serializer(row).data
            audit_change(self, row, before, after, name=label(row), values=values)
            return Response(after)

    class RemoveView(Base):
        required_permissions = {"POST": write}

        @extend_schema(operation_id=f"{name}_remove", request=None, responses={204: None})
        def post(self, request, record_id, **kwargs):
            row = self.row(record_id)
            if before_remove:
                before_remove(row)
            audit(self, Action.RECORD_REMOVED, row, name=label(row))
            if archive:
                row.is_archived = True
                row.save()
            else:
                try:
                    row.delete()
                except ProtectedError as error:
                    raise Conflict("Something still uses this.", code="in_use") from error
            return Response(status=status.HTTP_204_NO_CONTENT)

    scope = "restaurants/<uuid:restaurant_id>/"
    if at_branch:
        scope += "branches/<uuid:branch_id>/"
    return [
        path(f"{scope}{prefix}/", ListView.as_view()),
        path(f"{scope}{prefix}/<uuid:record_id>/", DetailView.as_view()),
        path(f"{scope}{prefix}/<uuid:record_id>/remove/", RemoveView.as_view()),
    ]
