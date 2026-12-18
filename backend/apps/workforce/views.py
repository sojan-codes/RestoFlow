from datetime import date
from decimal import Decimal

from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.response import Response

from apps.access.api import ANY_MEMBER, BranchAPIView, TenantAPIView
from apps.access.models import Membership
from apps.access.permissions import Permission
from apps.access.resolver import load_access
from apps.access.resources import audit, audit_change, list_of, money, save_or_conflict
from apps.audit.log import Action
from apps.core.errors import Conflict, validated
from apps.core.pagination import PageQuerySerializer, newest_first
from apps.notifications.services import notify_members

from . import services
from .models import Expense, Salary, SalaryPayment, Shift, ShiftReport, Task

P = Permission


class ColleagueField(serializers.PrimaryKeyRelatedField):
    """An active member who works at the branch in the address."""

    def __init__(self, **options):
        super().__init__(queryset=Membership.objects, **options)

    def to_internal_value(self, data):
        member = super().to_internal_value(data)
        branch = self.context["view"].branch
        if member.status != Membership.Status.ACTIVE or not load_access(member).can_access_branch(
            branch.id
        ):
            raise serializers.ValidationError("This person does not work at this branch.")
        return member


class PersonSerializer(serializers.Serializer):
    id = serializers.UUIDField()
    full_name = serializers.CharField(source="user.full_name")


class ColleagueListView(BranchAPIView):
    """Names of those who work here, for planning and for the team chat. Nothing more."""

    required_permissions = {"GET": ANY_MEMBER}

    @extend_schema(operation_id="colleagues", responses=list_of(PersonSerializer))
    def get(self, request, restaurant_id, branch_id):
        members = Membership.objects.filter(status=Membership.Status.ACTIVE)
        members = members.select_related("user", "restaurant").order_by("user__full_name")
        here = [m for m in members if load_access(m).can_access_branch(self.branch.id)]
        return Response({"results": PersonSerializer(here, many=True).data})


# --- shifts and tasks ----------------------------------------------------------------------


class ShiftSerializer(serializers.ModelSerializer):
    member_id = ColleagueField(source="member")
    member = serializers.CharField(source="member.user.full_name", read_only=True)

    class Meta:
        model = Shift
        fields = [
            "id",
            "member_id",
            "member",
            "starts_at",
            "ends_at",
            "note",
            "clocked_in_at",
            "clocked_out_at",
        ]
        read_only_fields = ["id", "clocked_in_at", "clocked_out_at"]

    def validate(self, data):
        length = data["ends_at"] - data["starts_at"]
        if not 0 < length.total_seconds() <= 24 * 60 * 60:
            raise serializers.ValidationError(
                {"ends_at": ["A shift ends after it starts, within 24 hours."]}
            )
        others = Shift.objects.filter(
            member=data["member"], starts_at__lt=data["ends_at"], ends_at__gt=data["starts_at"]
        )
        if self.instance:
            others = others.exclude(id=self.instance.id)
        if others.exists():
            raise serializers.ValidationError(
                {"member_id": ["This person already has a shift at that time."]}
            )
        return data


class PeriodSerializer(serializers.Serializer):
    first = serializers.DateField(required=False)
    last = serializers.DateField(required=False)


def in_period(shifts, view):
    """Shifts of the days asked for, in the branch's own time."""
    data = validated(PeriodSerializer, view.request.query_params)
    if view.request.method != "GET" or "first" not in data:
        return shifts
    start, end = view.branch.day_bounds(data["first"], data.get("last"))
    return shifts.filter(starts_at__gte=start, starts_at__lt=end)


class TaskSerializer(serializers.ModelSerializer):
    assigned_to_id = ColleagueField(
        source="assigned_to", allow_null=True, required=False, default=None
    )
    assigned_to = serializers.SerializerMethodField()
    done_by = serializers.SerializerMethodField()

    class Meta:
        model = Task
        fields = [
            "id",
            "title",
            "note",
            "assigned_to_id",
            "assigned_to",
            "due_at",
            "done_at",
            "done_by",
        ]
        read_only_fields = ["id", "done_at"]

    def get_assigned_to(self, task) -> str | None:
        return task.assigned_to.user.full_name if task.assigned_to else None

    def get_done_by(self, task) -> str | None:
        return task.done_by.user.full_name if task.done_by else None

    def create(self, data):
        task = super().create(data)
        if task.assigned_to:
            notify_members([task.assigned_to], "task.assigned", title=task.title)
        return task


class MyDaySerializer(serializers.Serializer):
    shifts = ShiftSerializer(many=True)
    tasks = TaskSerializer(many=True)


class OwnDayView(BranchAPIView):
    """One's own shifts from today on, and the tasks one can do."""

    def mine(self):
        start, _ = self.branch.day_bounds(self.branch.business_day())
        me = self.access.membership
        shifts = Shift.objects.filter(branch=self.branch, member=me, ends_at__gte=start)
        tasks = Task.objects.filter(branch=self.branch, done_at=None)
        return (
            shifts.select_related("member__user").order_by("starts_at"),
            (tasks.filter(assigned_to=me) | tasks.filter(assigned_to=None)).order_by("due_at"),
        )

    def answer(self):
        shifts, tasks = self.mine()
        data = {
            "shifts": shifts[:20],
            "tasks": tasks.select_related("assigned_to__user", "done_by__user"),
        }
        return Response(MyDaySerializer(data, context={"view": self}).data)


class MyDayView(OwnDayView):
    required_permissions = {"GET": ANY_MEMBER}

    @extend_schema(operation_id="my_day", responses=MyDaySerializer)
    def get(self, request, restaurant_id, branch_id):
        return self.answer()


class ClockView(OwnDayView):
    """Start or end one's own shift. The same button does both."""

    required_permissions = {"POST": ANY_MEMBER}

    @extend_schema(operation_id="clock", request=None, responses=MyDaySerializer)
    def post(self, request, restaurant_id, branch_id, shift_id):
        shift = (
            Shift.objects.select_for_update()
            .filter(id=shift_id, branch=self.branch, member=self.access.membership)
            .first()
        )
        if shift is None:
            raise NotFound()
        if shift.clocked_out_at:
            raise Conflict("This shift is over.", code="wrong_status")
        field = "clocked_out_at" if shift.clocked_in_at else "clocked_in_at"
        setattr(shift, field, timezone.now())
        shift.save()
        return self.answer()


class TaskDoneView(OwnDayView):
    required_permissions = {"POST": ANY_MEMBER}

    @extend_schema(operation_id="task_done", request=None, responses=MyDaySerializer)
    def post(self, request, restaurant_id, branch_id, task_id):
        task = self.mine()[1].select_for_update().filter(id=task_id).first()
        if task is None:
            raise NotFound()
        task.done_at, task.done_by = timezone.now(), self.access.membership
        task.save()
        return self.answer()


# --- money ---------------------------------------------------------------------------------


class ExpenseSerializer(serializers.ModelSerializer):
    amount = money(min_value=Decimal("0.01"))

    class Meta:
        model = Expense
        fields = ["id", "category", "amount", "spent_on", "note", "from_till"]
        read_only_fields = ["id"]

    def create(self, data):
        return super().create(data | {"recorded_by": self.context["view"].access.membership})


class DayFiguresSerializer(serializers.Serializer):
    orders = serializers.IntegerField()
    cancelled_orders = serializers.IntegerField()
    bills = serializers.IntegerField()
    open_bills = serializers.IntegerField()
    discounts = money()
    tax = money()
    cash = money()
    card = money()
    online = money()
    refunds = money()
    cash_refunds = money()
    expenses = money()
    till_expenses = money()
    simulated = money(help_text="Pretend payments. In no other sum.")


class ShiftReportSerializer(serializers.ModelSerializer):
    figures = DayFiguresSerializer()
    submitted_by = serializers.CharField(source="submitted_by.user.full_name")
    difference = serializers.SerializerMethodField()

    class Meta:
        model = ShiftReport
        fields = [
            "id",
            "business_day",
            "opening_cash",
            "expected_cash",
            "counted_cash",
            "difference",
            "note",
            "figures",
            "submitted_by",
            "submitted_at",
        ]
        read_only_fields = fields

    def get_difference(self, report) -> serializers.DecimalField(max_digits=12, decimal_places=2):
        return str(report.counted_cash - report.expected_cash)


class ShiftReportInputSerializer(serializers.Serializer):
    opening_cash = money(default=services.ZERO)
    counted_cash = money()
    note = serializers.CharField(max_length=2000, allow_blank=True, default="")


class DayReportSerializer(serializers.Serializer):
    business_day = serializers.DateField()
    figures = DayFiguresSerializer(help_text="As they are now")
    report = ShiftReportSerializer(allow_null=True)


class ShiftReportListView(BranchAPIView):
    required_permissions = {"GET": P.REPORT_SHIFT}

    @extend_schema(
        operation_id="shift_report_list",
        parameters=[PageQuerySerializer],
        responses=list_of(ShiftReportSerializer, paged=True),
    )
    def get(self, request, restaurant_id, branch_id):
        rows = ShiftReport.objects.filter(branch=self.branch).select_related("submitted_by__user")
        page, cursor = newest_first(rows, request)
        results = ShiftReportSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})


class ShiftReportView(BranchAPIView):
    """One business day: its figures now, and the report if it was closed."""

    required_permissions = {"GET": P.REPORT_SHIFT, "PUT": P.REPORT_SHIFT}

    def day(self, text):
        if text == "today":
            return self.branch.business_day()
        try:
            day = date.fromisoformat(text)
        except ValueError as error:
            raise NotFound() from error
        if day > self.branch.business_day():
            raise ValidationError({"business_day": ["This day has not begun yet."]})
        return day

    def answer(self, day):
        rows = ShiftReport.objects.filter(branch=self.branch, business_day=day)
        data = {
            "business_day": day,
            "figures": services.day_figures(self.branch, day),
            "report": rows.select_related("submitted_by__user").first(),
        }
        return Response(DayReportSerializer(data).data)

    @extend_schema(operation_id="shift_report", responses=DayReportSerializer)
    def get(self, request, restaurant_id, branch_id, day):
        return self.answer(self.day(day))

    @extend_schema(
        operation_id="shift_report_submit",
        request=ShiftReportInputSerializer,
        responses=DayReportSerializer,
    )
    def put(self, request, restaurant_id, branch_id, day):
        day = self.day(day)
        data = validated(ShiftReportInputSerializer, request.data)
        figures = services.day_figures(self.branch, day)
        before = ShiftReport.objects.filter(branch=self.branch, business_day=day).first()
        report, _ = ShiftReport.objects.update_or_create(
            restaurant=self.access.restaurant,
            branch=self.branch,
            business_day=day,
            defaults={
                **data,
                "expected_cash": services.expected_cash(figures, data["opening_cash"]),
                "figures": DayFiguresSerializer(figures).data,
                "submitted_by": self.access.membership,
            },
        )
        audit_change(
            self,
            report,
            {"counted_cash": str(before.counted_cash)} if before else {},
            {"counted_cash": str(report.counted_cash)},
            name=f"{self.branch.name}, {day}",
            values=("counted_cash",),
        )
        return self.answer(day)


# --- pay -----------------------------------------------------------------------------------


class SalarySerializer(serializers.ModelSerializer):
    amount = money()

    class Meta:
        model = Salary
        fields = ["amount", "period", "starts_on"]


class SalaryPaymentSerializer(serializers.ModelSerializer):
    amount = money(min_value=Decimal("0.01"))
    member = serializers.CharField(source="member.user.full_name", read_only=True)

    class Meta:
        model = SalaryPayment
        fields = ["id", "member", "amount", "period_start", "period_end", "paid_on", "note"]
        read_only_fields = ["id"]

    def validate(self, data):
        if data["period_end"] < data["period_start"]:
            raise serializers.ValidationError({"period_end": ["This is before the start."]})
        return data


class PayrollRowSerializer(serializers.Serializer):
    member_id = serializers.UUIDField()
    full_name = serializers.CharField()
    salary = SalarySerializer(allow_null=True)
    last_payment = SalaryPaymentSerializer(allow_null=True)


class PayrollView(TenantAPIView):
    """What everyone earns. Owners have no salary here: their share is the profit."""

    required_permissions = {"GET": P.SALARY_MANAGE}

    @extend_schema(operation_id="payroll", responses=list_of(PayrollRowSerializer))
    def get(self, request, restaurant_id):
        members = Membership.objects.filter(
            status__in=[Membership.Status.ACTIVE, Membership.Status.SUSPENDED], is_owner=False
        )
        salaries = services.current_salaries(timezone.localdate())
        last = {}
        for payment in SalaryPayment.objects.select_related("member__user").order_by("id"):
            last[payment.member_id] = payment
        rows = [
            {
                "member_id": m.id,
                "full_name": m.user.full_name,
                "salary": salaries.get(m.id),
                "last_payment": last.get(m.id),
            }
            for m in members.select_related("user").order_by("user__full_name")
        ]
        return Response({"results": PayrollRowSerializer(rows, many=True).data})


class _MemberPayView(TenantAPIView):
    def member(self, member_id):
        member = Membership.objects.filter(id=member_id, is_owner=False).first()
        if member is None or member.user is None:
            raise NotFound()
        if member.id == self.access.membership.id:
            raise Conflict("Someone else must decide about your own pay.", code="own_pay")
        return member


class SalaryView(_MemberPayView):
    required_permissions = {"POST": P.SALARY_MANAGE}

    @extend_schema(
        operation_id="salary_set", request=SalarySerializer, responses={201: SalarySerializer}
    )
    def post(self, request, restaurant_id, member_id):
        member = self.member(member_id)
        data = validated(SalarySerializer, request.data)
        owner = {"restaurant": self.access.restaurant, "member": member}
        salary = save_or_conflict(lambda: Salary.objects.create(**owner, **data))
        # Not how much: the audit log can be read by more people than this page.
        audit(self, Action.SALARY_SET, member)
        return Response(SalarySerializer(salary).data, status=status.HTTP_201_CREATED)


class SalaryPaymentView(_MemberPayView):
    required_permissions = {"GET": P.SALARY_MANAGE, "POST": P.SALARY_MANAGE}

    @extend_schema(
        operation_id="salary_payments",
        parameters=[PageQuerySerializer],
        responses=list_of(SalaryPaymentSerializer, paged=True),
    )
    def get(self, request, restaurant_id, member_id):
        rows = SalaryPayment.objects.filter(member_id=member_id).select_related("member__user")
        page, cursor = newest_first(rows, request)
        results = SalaryPaymentSerializer(page, many=True).data
        return Response({"results": results, "next_cursor": cursor})

    @extend_schema(
        operation_id="salary_pay",
        request=SalaryPaymentSerializer,
        responses={201: SalaryPaymentSerializer},
    )
    def post(self, request, restaurant_id, member_id):
        member = self.member(member_id)
        data = validated(SalaryPaymentSerializer, request.data)
        payment = SalaryPayment.objects.create(
            restaurant=self.access.restaurant,
            member=member,
            recorded_by=self.access.membership,
            **data,
        )
        audit(self, Action.SALARY_PAID, member)
        return Response(SalaryPaymentSerializer(payment).data, status=status.HTTP_201_CREATED)
