from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import MultiPartParser
from rest_framework.response import Response

from apps.access.api import TenantAPIView
from apps.access.permissions import Permission
from apps.access.resources import audit_change
from apps.core.errors import Conflict, validated
from apps.core.images import ImageUploadSerializer, store_image
from apps.tenancy.models import Plan

from . import services
from .models import Site, SiteImage
from .serializers import SiteImageSerializer, SiteSerializer

MOST_IMAGES = 60
FIELDS = ["brand_color", "accent_color", "font", "sections"]


class SiteEditorSerializer(SiteSerializer):
    images = SiteImageSerializer(many=True, read_only=True)


class SiteView(TenantAPIView):
    """The public page, as the owner edits it. Saving publishes it."""

    feature = Plan.Feature.WEBSITE
    required_permissions = {"GET": Permission.SITE_EDIT, "PUT": Permission.SITE_EDIT}

    def answer(self, site):
        data = services.shown(site, only_visible=False)
        data["images"] = SiteImage.objects.order_by("-id")
        return Response(SiteEditorSerializer(data).data)

    @extend_schema(operation_id="site", responses=SiteEditorSerializer)
    def get(self, request, restaurant_id):
        return self.answer(Site.current())

    @extend_schema(
        operation_id="site_change", request=SiteSerializer, responses=SiteEditorSerializer
    )
    def put(self, request, restaurant_id):
        data = validated(SiteSerializer, request.data)
        site = Site.objects.select_for_update().get(id=Site.current().id)
        if site.version != data["version"]:
            raise Conflict("Someone else changed the page meanwhile.", code="version_conflict")
        before = {name: getattr(site, name) for name in FIELDS}
        after = {name: data[name] for name in FIELDS}
        after["sections"] = services.keep_known(data["sections"])
        for name, value in after.items():
            setattr(site, name, value)
        site.version += 1
        site.save()
        audit_change(self, site, before, after, values=("brand_color", "accent_color", "font"))
        return self.answer(site)


class SiteImageListView(TenantAPIView):
    feature = Plan.Feature.WEBSITE
    required_permissions = {"POST": Permission.SITE_EDIT}
    parser_classes = [MultiPartParser]

    @extend_schema(
        operation_id="site_image_add",
        request={"multipart/form-data": ImageUploadSerializer},
        responses={201: SiteImageSerializer},
    )
    def post(self, request, restaurant_id):
        file = validated(ImageUploadSerializer, request.data)["image"]
        if SiteImage.objects.count() >= MOST_IMAGES:
            raise Conflict("Too many pictures. Unused ones disappear after a day.", code="too_many")
        image = SiteImage.objects.create(
            restaurant=self.access.restaurant,
            path=store_image(file, restaurant_id=restaurant_id, longest_side=1800),
        )
        return Response(SiteImageSerializer(image).data, status=status.HTTP_201_CREATED)
