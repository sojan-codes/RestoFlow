from django.urls import include, path

from apps.access.permissions import Permission
from apps.access.resources import resource

from . import views

branch = [
    path("stock/", views.StockListView.as_view()),
    path("stock/movements/", views.StockMovementListView.as_view()),
    path("stock/<uuid:ingredient_id>/change/", views.StockChangeView.as_view()),
    path("stock/<uuid:ingredient_id>/limit/", views.StockLimitView.as_view()),
    path("purchases/", views.PurchaseListView.as_view()),
    path("purchases/options/", views.PurchaseOptionsView.as_view()),
    path("purchases/<uuid:purchase_id>/receive/", views.PurchaseReceiveView.as_view()),
    path("purchases/<uuid:purchase_id>/cancel/", views.PurchaseCancelView.as_view()),
]

urlpatterns = [
    *resource(
        "ingredients",
        views.IngredientSerializer,
        read=Permission.STOCK_VIEW,
        write=Permission.STOCK_ADJUST,
        archive=True,
        values=("unit",),
    ),
    # A contact can be a person, so the audit log names only the company.
    *resource(
        "suppliers",
        views.SupplierSerializer,
        read=Permission.SUPPLIER_MANAGE,
        write=Permission.SUPPLIER_MANAGE,
        archive=True,
    ),
    path("restaurants/<uuid:restaurant_id>/recipes/<uuid:item_id>/", views.RecipeView.as_view()),
    path("restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/", include(branch)),
]
