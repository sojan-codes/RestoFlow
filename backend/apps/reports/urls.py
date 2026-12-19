from django.urls import path

from . import views

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/reports/finance/", views.FinanceReportView.as_view()),
    path("restaurants/<uuid:restaurant_id>/reports/staff/", views.StaffReportView.as_view()),
    path("platform/analytics/", views.PlatformReportView.as_view()),
]
