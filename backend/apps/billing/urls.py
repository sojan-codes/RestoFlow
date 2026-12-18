from django.urls import include, path

from apps.access.permissions import Permission
from apps.access.resources import resource

from . import guest_views, views
from .serializers import CouponSerializer, DiscountSerializer

branch = [
    path("sessions/<uuid:session_id>/bills/", views.SessionBillsView.as_view()),
    path("bills/", views.BillListView.as_view()),
    path("bills/<uuid:bill_id>/", views.BillDetailView.as_view()),
    path("bills/<uuid:bill_id>/void/", views.BillVoidView.as_view()),
    path("bills/<uuid:bill_id>/reductions/", views.BillReductionView.as_view()),
    path(
        "bills/<uuid:bill_id>/reductions/<uuid:reduction_id>/remove/",
        views.BillReductionRemoveView.as_view(),
    ),
    path("bills/<uuid:bill_id>/payments/", views.BillPaymentView.as_view()),
    path("payments/<uuid:payment_id>/refund/", views.PaymentRefundView.as_view()),
    path("discounts/", views.BranchDiscountListView.as_view()),
]

guest = [
    path("bills/", guest_views.GuestBillListView.as_view()),
    path("bills/<uuid:bill_id>/coupon/", guest_views.GuestCouponView.as_view()),
    path("bills/<uuid:bill_id>/payments/", guest_views.GuestPayView.as_view()),
    path("payments/<uuid:payment_id>/", guest_views.GuestPaymentView.as_view()),
    path("receipts/<str:token>/", guest_views.ReceiptView.as_view()),
]

reductions = {
    "read": Permission.DISCOUNT_MANAGE,
    "write": Permission.DISCOUNT_MANAGE,
    "archive": True,
    "values": ("value",),
}

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/billing-settings/", views.BillingSettingsView.as_view()),
    *resource("discounts", DiscountSerializer, **reductions),
    *resource("coupons", CouponSerializer, order=("code",), **reductions),
    path("restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/", include(branch)),
    path("public/<slug:slug>/", include(guest)),
    path("simulated-payments/<str:reference>/", guest_views.SimulatedPaymentView.as_view()),
]
