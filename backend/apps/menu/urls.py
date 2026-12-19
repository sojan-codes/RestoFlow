from django.urls import path

from apps.access.api import MEMBER_OR_SUPPORT
from apps.access.permissions import Permission
from apps.access.resources import resource

from . import views
from .serializers import MenuCategorySerializer

ITEMS = "restaurants/<uuid:restaurant_id>/menu/items/"
BRANCH = "restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/menu/"

urlpatterns = [
    # Before the records, whose pattern only matches IDs.
    path(
        "restaurants/<uuid:restaurant_id>/menu/categories/order/",
        views.CategoryOrderView.as_view(),
    ),
    *resource(
        "menu/categories",
        MenuCategorySerializer,
        name="menu_category",
        read=MEMBER_OR_SUPPORT,
        write=Permission.MENU_EDIT,
        order=("position", "name"),
        archive=True,
        before_remove=views.refuse_used_category,
    ),
    path(ITEMS, views.ItemListView.as_view()),
    path(f"{ITEMS}<uuid:item_id>/", views.ItemDetailView.as_view()),
    path(f"{ITEMS}<uuid:item_id>/remove/", views.ItemRemoveView.as_view()),
    path(f"{ITEMS}<uuid:item_id>/image/", views.ItemImageView.as_view()),
    path(f"{ITEMS}<uuid:item_id>/image/remove/", views.ItemImageRemoveView.as_view()),
    path(BRANCH, views.BranchMenuView.as_view()),
    path(f"{BRANCH}items/<uuid:item_id>/availability/", views.AvailabilityView.as_view()),
    path(f"{BRANCH}items/<uuid:item_id>/price/", views.BranchPriceView.as_view()),
    path("public/<slug:slug>/menu/", views.PublicMenuView.as_view()),
]
