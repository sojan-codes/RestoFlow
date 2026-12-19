from datetime import timedelta

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.access.api import TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import list_of
from apps.core.errors import validated
from apps.platform_admin.access import PlatformAPIView
from apps.platform_admin.permissions import PlatformPermission
from apps.tenancy.models import Plan

from . import finance, platform, staff

LONGEST = timedelta(days=366)


class PeriodSerializer(serializers.Serializer):
    first = serializers.DateField()
    last = serializers.DateField()

    def validate(self, data):
        if data["last"] < data["first"]:
            raise serializers.ValidationError({"last": ["This is before the start."]})
        if data["last"] - data["first"] > LONGEST:
            raise serializers.ValidationError({"last": ["Choose at most a year."]})
        return data


class ReportQuerySerializer(PeriodSerializer):
    branch_id = serializers.UUIDField(required=False, help_text="Empty for every branch")


def amount(**options):
    """Unlike a price, a result can be below zero."""
    return serializers.DecimalField(max_digits=16, decimal_places=2, **options)


class FiguresSerializer(serializers.Serializer):
    income = amount(help_text="Verified payments less refunds, without simulated ones")
    cash = amount()
    card = amount()
    online = amount()
    refunds = amount()
    tax = amount(help_text="The part of the income that is tax")
    revenue = amount(help_text="Income without tax")
    purchases = amount()
    expenses = amount()
    pay = amount(allow_null=True, help_text="Empty for a branch, or without salary.manage")
    spending = amount()
    profit = amount()
    discounts = amount()
    simulated = amount(help_text="Pretend payments, which are in no other figure")
    orders = serializers.IntegerField()
    bills = serializers.IntegerField()
    average_bill = amount(allow_null=True)


class BranchFiguresSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    figures = FiguresSerializer()
    previous = FiguresSerializer()


class MoneyDaySerializer(serializers.Serializer):
    day = serializers.DateField()
    income = amount()
    spending = amount(help_text="Purchases and expenses, without pay")


class ExpenseSumSerializer(serializers.Serializer):
    category = serializers.CharField()
    amount = amount()


class DishSumSerializer(serializers.Serializer):
    item_id = serializers.UUIDField()
    name = serializers.CharField()
    quantity = serializers.IntegerField(source="sold")
    value = amount()


class FinanceReportSerializer(serializers.Serializer):
    first = serializers.DateField()
    last = serializers.DateField()
    previous_first = serializers.DateField()
    previous_last = serializers.DateField()
    total = FiguresSerializer()
    previous = FiguresSerializer()
    branches = BranchFiguresSerializer(many=True)
    days = MoneyDaySerializer(many=True)
    expenses = ExpenseSumSerializer(many=True)
    dishes = DishSumSerializer(many=True)
    hours = serializers.ListField(child=serializers.IntegerField(), help_text="Orders per hour")


class StaffFiguresSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    name = serializers.CharField()
    shifts = serializers.IntegerField(help_text="Planned shifts that are over")
    missed = serializers.IntegerField(help_text="Shifts without clocking in")
    late = serializers.IntegerField(help_text="More than five minutes")
    planned = serializers.DecimalField(max_digits=8, decimal_places=1, help_text="Hours")
    worked = serializers.DecimalField(max_digits=8, decimal_places=1, help_text="Hours")
    tasks_done = serializers.IntegerField()
    orders_taken = serializers.IntegerField()
    parties = serializers.IntegerField(help_text="Visits this person was the waiter of")
    served_value = amount(help_text="What these parties ordered")
    payments = serializers.IntegerField()


class ReportView(TenantAPIView):
    """Limited to the branches where the person holds the permission."""

    any_branch = True
    feature = Plan.Feature.REPORTS
    feature_for_reading = True

    def scope(self, request):
        """(branches, whether these are all of the restaurant, first, last)"""
        data = validated(ReportQuerySerializer, request.query_params)
        needed = self.needed_permission(request)
        allowed = self.access.branches_with(needed)
        # Branches that closed stay in, because their past did not go away.
        branches = [
            branch
            for branch in self.access.branches().order_by("name")
            if allowed is None or branch.id in allowed
        ]
        everything = allowed is None
        if wanted := data.get("branch_id"):
            branches = [branch for branch in branches if branch.id == wanted]
            everything = False
            if not branches:
                raise PermissionDenied("You do not have access to this branch.")
        return branches, everything, data["first"], data["last"]


class FinanceReportView(ReportView):
    required_permissions = {"GET": Permission.REPORT_FINANCE}

    @extend_schema(
        operation_id="report_finance",
        parameters=[ReportQuerySerializer],
        responses=FinanceReportSerializer,
    )
    def get(self, request, restaurant_id):
        branches, everything, first, last = self.scope(request)
        # Fewer people may know what others earn than how the business is doing.
        with_pay = everything and self.access.has(Permission.SALARY_MANAGE)
        data = finance.report(branches, first, last, with_pay=with_pay)
        return Response(FinanceReportSerializer(data).data)


class StaffReportView(ReportView):
    required_permissions = {"GET": Permission.REPORT_STAFF}

    @extend_schema(
        operation_id="report_staff",
        parameters=[ReportQuerySerializer],
        responses=list_of(StaffFiguresSerializer),
    )
    def get(self, request, restaurant_id):
        branches, _, first, last = self.scope(request)
        rows = staff.report(branches, first, last)
        return Response({"results": StaffFiguresSerializer(rows, many=True).data})


class PlatformSumsSerializer(serializers.Serializer):
    orders = serializers.IntegerField()
    reservations = serializers.IntegerField()
    reviews = serializers.IntegerField()
    new_accounts = serializers.IntegerField()
    new_restaurants = serializers.IntegerField()
    applications = serializers.IntegerField()


class PlatformDaySerializer(serializers.Serializer):
    day = serializers.DateField()
    orders = serializers.IntegerField(allow_null=True, help_text="Empty when not counted yet")
    restaurants = serializers.IntegerField(allow_null=True)


class PlatformReportSerializer(serializers.Serializer):
    first = serializers.DateField()
    last = serializers.DateField()
    total = PlatformSumsSerializer()
    previous = PlatformSumsSerializer()
    active_restaurants = serializers.IntegerField()
    suspended_restaurants = serializers.IntegerField()
    listed_restaurants = serializers.IntegerField()
    waiting_applications = serializers.IntegerField()
    accounts = serializers.IntegerField()
    days = PlatformDaySerializer(many=True)


class PlatformReportView(PlatformAPIView):
    """Counts of the whole platform, up to yesterday. No restaurant and no money in it."""

    required_permission = PlatformPermission.ANALYTICS_VIEW

    @extend_schema(
        operation_id="platform_analytics",
        parameters=[PeriodSerializer],
        responses=PlatformReportSerializer,
    )
    def get(self, request):
        data = validated(PeriodSerializer, request.query_params)
        yesterday = timezone.localdate() - timedelta(days=1)
        last = min(data["last"], yesterday)
        first = min(data["first"], last)
        return Response(PlatformReportSerializer(platform.report(first, last)).data)
