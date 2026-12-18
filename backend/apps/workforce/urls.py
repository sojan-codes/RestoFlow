from django.urls import include, path

from apps.access.permissions import Permission
from apps.access.resources import resource

from . import views

branch = [
    path("colleagues/", views.ColleagueListView.as_view()),
    path("my-day/", views.MyDayView.as_view()),
    path("my-day/shifts/<uuid:shift_id>/clock/", views.ClockView.as_view()),
    path("my-day/tasks/<uuid:task_id>/done/", views.TaskDoneView.as_view()),
    path("shift-reports/", views.ShiftReportListView.as_view()),
    path("shift-reports/<str:day>/", views.ShiftReportView.as_view()),
]

urlpatterns = [
    *resource(
        "shifts",
        views.ShiftSerializer,
        read=Permission.SHIFT_MANAGE,
        write=Permission.SHIFT_MANAGE,
        at_branch=True,
        order=("starts_at",),
        related=("member__user",),
        limit_to=views.in_period,
    ),
    *resource(
        "tasks",
        views.TaskSerializer,
        read=Permission.TASK_MANAGE,
        write=Permission.TASK_MANAGE,
        at_branch=True,
        paged=True,
        related=("assigned_to__user", "done_by__user"),
        label=lambda task: task.title,
    ),
    *resource(
        "expenses",
        views.ExpenseSerializer,
        read=Permission.EXPENSE_MANAGE,
        write=Permission.EXPENSE_MANAGE,
        at_branch=True,
        paged=True,
        values=("amount",),
        label=lambda expense: expense.category,
    ),
    path("restaurants/<uuid:restaurant_id>/payroll/", views.PayrollView.as_view()),
    path(
        "restaurants/<uuid:restaurant_id>/payroll/<uuid:member_id>/salary/",
        views.SalaryView.as_view(),
    ),
    path(
        "restaurants/<uuid:restaurant_id>/payroll/<uuid:member_id>/payments/",
        views.SalaryPaymentView.as_view(),
    ),
    path("restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/", include(branch)),
]
