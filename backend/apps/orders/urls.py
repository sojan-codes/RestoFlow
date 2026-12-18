from django.urls import include, path

from . import guest_views, services, views

session = [
    path("", views.SessionDetailView.as_view()),
    path("orders/", views.SessionOrderView.as_view()),
    path("close/", views.SessionCloseView.as_view()),
    path("transfer/", views.SessionTransferView.as_view()),
    path("waiter/", views.SessionWaiterView.as_view()),
]

branch = [
    path("sessions/", views.SessionListView.as_view()),
    path("sessions/<uuid:session_id>/", include(session)),
    path("waiters/", views.WaiterListView.as_view()),
    path("today/", views.TodayView.as_view()),
    path("orders/", views.OrderListView.as_view()),
    path("orders/<uuid:order_id>/serve/", views.OrderServeView.as_view()),
    path("orders/<uuid:order_id>/priority/", views.OrderPriorityView.as_view()),
    path("orders/<uuid:order_id>/cancel/", views.OrderCancelView.as_view()),
    path("order-items/<uuid:item_id>/", views.OrderItemView.as_view()),
    path("order-items/<uuid:item_id>/cancel/", views.OrderItemCancelView.as_view()),
    path("order-items/<uuid:item_id>/serve/", views.OrderItemServeView.as_view()),
    path("kitchen/", views.KitchenView.as_view()),
    path(
        "kitchen/orders/<uuid:order_id>/accept/",
        views.kitchen_step("accept", services.accept).as_view(),
    ),
    path(
        "kitchen/orders/<uuid:order_id>/start/",
        views.kitchen_step("start", services.start).as_view(),
    ),
    path(
        "kitchen/orders/<uuid:order_id>/ready/",
        views.kitchen_step("ready", services.mark_ready).as_view(),
    ),
    path(
        "kitchen/items/<uuid:item_id>/ready/",
        views.kitchen_item_step("ready", services.mark_ready).as_view(),
    ),
    path(
        "kitchen/items/<uuid:item_id>/undo/",
        views.kitchen_item_step("undo", services.undo_ready).as_view(),
    ),
    path("waiter-calls/", views.WaiterCallListView.as_view()),
    path("waiter-calls/<uuid:call_id>/done/", views.WaiterCallDoneView.as_view()),
]

guest = [
    path("sessions/", guest_views.JoinView.as_view()),
    path("pickup/", guest_views.PickupView.as_view()),
    path("session/", guest_views.GuestSessionView.as_view()),
    path("cart/", guest_views.GuestCartView.as_view()),
    path("cart/<uuid:cart_item_id>/", guest_views.GuestCartItemView.as_view()),
    path("cart/<uuid:cart_item_id>/remove/", guest_views.GuestCartItemRemoveView.as_view()),
    path("orders/", guest_views.GuestOrderView.as_view()),
    path("order-items/<uuid:item_id>/", guest_views.GuestOrderItemView.as_view()),
    path("order-items/<uuid:item_id>/cancel/", guest_views.GuestOrderItemCancelView.as_view()),
    path("waiter-calls/", guest_views.GuestCallView.as_view()),
]

urlpatterns = [
    path("account/visits/", guest_views.OwnVisitsView.as_view()),
    path("restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/", include(branch)),
    path("public/<slug:slug>/", include(guest)),
]
