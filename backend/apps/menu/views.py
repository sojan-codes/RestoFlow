from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.access.api import MEMBER_OR_SUPPORT, BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit, audit_change, list_of, save_or_conflict
from apps.audit.log import Action
from apps.core.errors import Conflict, validated
from apps.core.images import ImageUploadSerializer, delete_image, store_image
from apps.discovery.tasks import refresh_listing
from apps.tenancy.models import Branch
from apps.tenancy.public import PublicRestaurantView

from . import services
from .models import BranchMenuItem, MenuCategory, MenuItem
from .serializers import (
    AvailabilitySerializer,
    BranchMenuSerializer,
    BranchOfferSerializer,
    BranchPriceSerializer,
    MenuCategorySerializer,
    MenuItemSerializer,
    OrderOfCategoriesSerializer,
    PublicMenuSerializer,
)


def categories():
    return MenuCategory.objects.filter(is_archived=False).order_by("position", "name")


def refuse_used_category(category):
    if category.items.filter(is_archived=False).exists():
        raise Conflict("Move or remove the dishes in it first.", code="in_use")


class CategoryOrderView(TenantAPIView):
    required_permissions = {"POST": Permission.MENU_EDIT}

    @extend_schema(
        operation_id="menu_category_order",
        request=OrderOfCategoriesSerializer,
        responses=list_of(MenuCategorySerializer),
    )
    def post(self, request, restaurant_id):
        ids = validated(OrderOfCategoriesSerializer, request.data)["ids"]
        for position, category_id in enumerate(ids):
            MenuCategory.objects.filter(id=category_id).update(position=position)
        return Response({"results": MenuCategorySerializer(categories(), many=True).data})


# --- dishes --------------------------------------------------------------------------------


class ItemView(TenantAPIView):
    def item(self, item_id):
        item = services.items_with_options().filter(id=item_id).first()
        if item is None:
            raise NotFound()
        return item

    def answer(self, item_id, code=status.HTTP_200_OK):
        return Response(MenuItemSerializer(self.item(item_id)).data, status=code)

    def save(self, item=None):
        serializer = MenuItemSerializer(item, data=self.request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        groups = data.pop("option_groups")
        item = item or MenuItem(restaurant=self.access.restaurant)
        for field, value in data.items():
            setattr(item, field, value)
        save_or_conflict(item.save)
        services.save_options(item, groups)
        refresh_listing.enqueue(restaurant_id=str(item.restaurant_id))
        return item


class ItemListView(ItemView):
    required_permissions = {"GET": MEMBER_OR_SUPPORT, "POST": Permission.MENU_EDIT}

    @extend_schema(operation_id="menu_item_list", responses=list_of(MenuItemSerializer))
    def get(self, request, restaurant_id):
        items = services.items_with_options()
        return Response({"results": MenuItemSerializer(items, many=True).data})

    @extend_schema(
        operation_id="menu_item_add",
        request=MenuItemSerializer,
        responses={201: MenuItemSerializer},
    )
    def post(self, request, restaurant_id):
        item = self.save()
        audit(self, Action.RECORD_ADDED, item, name=item.name)
        return self.answer(item.id, status.HTTP_201_CREATED)


class ItemDetailView(ItemView):
    required_permissions = {"PUT": Permission.MENU_EDIT}

    @extend_schema(
        operation_id="menu_item_change", request=MenuItemSerializer, responses=MenuItemSerializer
    )
    def put(self, request, restaurant_id, item_id):
        item = self.item(item_id)
        before = MenuItemSerializer(item).data
        self.save(item)
        response = self.answer(item_id)
        audit_change(self, item, before, response.data, name=item.name, values=("name", "price"))
        return response


class ItemRemoveView(ItemView):
    required_permissions = {"POST": Permission.MENU_EDIT}

    @extend_schema(operation_id="menu_item_remove", request=None, responses={204: None})
    def post(self, request, restaurant_id, item_id):
        item = self.item(item_id)
        item.is_archived = True
        item.save()
        refresh_listing.enqueue(restaurant_id=str(restaurant_id))
        audit(self, Action.RECORD_REMOVED, item, name=item.name)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ItemImageView(ItemView):
    required_permissions = {"POST": Permission.MENU_EDIT}
    parser_classes = [MultiPartParser]

    @extend_schema(
        operation_id="menu_item_image",
        request={"multipart/form-data": ImageUploadSerializer},
        responses=MenuItemSerializer,
    )
    def post(self, request, restaurant_id, item_id):
        item = self.item(item_id)
        file = validated(ImageUploadSerializer, request.data)["image"]
        old, item.image = item.image, store_image(file, restaurant_id=restaurant_id)
        item.save()
        delete_image(old)
        refresh_listing.enqueue(restaurant_id=str(restaurant_id))
        return self.answer(item_id)


class ItemImageRemoveView(ItemView):
    required_permissions = {"POST": Permission.MENU_EDIT}

    @extend_schema(operation_id="menu_item_image_remove", request=None, responses={204: None})
    def post(self, request, restaurant_id, item_id):
        item = self.item(item_id)
        delete_image(item.image)
        item.image = ""
        item.save()
        refresh_listing.enqueue(restaurant_id=str(restaurant_id))
        return Response(status=status.HTTP_204_NO_CONTENT)


# --- at a branch ---------------------------------------------------------------------------


class BranchMenuView(BranchAPIView):
    """The menu as this branch sells it. Everyone who works here may see it."""

    required_permissions = {"GET": MEMBER_OR_SUPPORT}

    @extend_schema(operation_id="branch_menu", responses=BranchMenuSerializer)
    def get(self, request, restaurant_id, branch_id):
        data = {"categories": categories(), "items": list(services.offers(self.branch))}
        return Response(BranchMenuSerializer(data).data)


class _BranchItemView(BranchAPIView):
    def change(self, item_id, data):
        item = services.items_with_options().filter(id=item_id).first()
        if item is None:
            raise NotFound()
        row, _ = BranchMenuItem.objects.get_or_create(
            restaurant=self.access.restaurant, branch=self.branch, item=item
        )
        before = {field: str(getattr(row, field)) for field in data}
        for field, value in data.items():
            setattr(row, field, value)
        row.save()
        after = {field: str(value) for field, value in data.items()}
        audit_change(
            self, item, before, after, name=f"{item.name}, {self.branch.name}", values=data
        )
        [offer] = services.offers(self.branch, [item])
        return Response(BranchOfferSerializer(offer).data)


class AvailabilityView(_BranchItemView):
    """Mark a dish as sold out, or as available again."""

    required_permissions = {"POST": Permission.MENU_AVAILABILITY}

    @extend_schema(
        operation_id="menu_item_availability",
        request=AvailabilitySerializer,
        responses=BranchOfferSerializer,
    )
    def post(self, request, restaurant_id, branch_id, item_id):
        return self.change(item_id, validated(AvailabilitySerializer, request.data))


class BranchPriceView(_BranchItemView):
    required_permissions = {"POST": Permission.MENU_EDIT}

    @extend_schema(
        operation_id="menu_item_branch_price",
        request=BranchPriceSerializer,
        responses=BranchOfferSerializer,
    )
    def post(self, request, restaurant_id, branch_id, item_id):
        return self.change(item_id, validated(BranchPriceSerializer, request.data))


# --- for guests ----------------------------------------------------------------------------


class PublicMenuView(PublicRestaurantView):
    @extend_schema(
        operation_id="public_menu",
        parameters=[OpenApiParameter("branch", str, required=True)],
        responses=PublicMenuSerializer,
    )
    def get(self, request, slug):
        wanted = request.query_params.get("branch", "")
        branch = next(
            (b for b in Branch.objects.filter(is_active=True) if str(b.id) == wanted), None
        )
        if branch is None:
            raise NotFound()
        offers = list(services.offers(branch))
        used = {offer.item.category_id for offer in offers}
        data = {"categories": [c for c in categories() if c.id in used], "items": offers}
        return Response(PublicMenuSerializer(data).data)
