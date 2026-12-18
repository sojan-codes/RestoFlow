"""Endpoints written badly on purpose, to show what still holds when a developer slips."""

from django.urls import path
from rest_framework.response import Response

from apps.access.api import ANY_MEMBER, TenantAPIView
from apps.tenancy.models import Branch
from config.urls import urlpatterns as real_urlpatterns


class UnfilteredView(TenantAPIView):
    required_permissions = {"GET": ANY_MEMBER, "POST": ANY_MEMBER}

    def get(self, request, restaurant_id):
        return Response([b.name for b in Branch._base_manager.order_by("name")])

    def post(self, request, restaurant_id):
        # Trusts an ID from the request body.
        changed = Branch._base_manager.filter(id=request.data["id"]).update(name="hacked")
        return Response({"changed": changed})


class WriteThenFailView(TenantAPIView):
    required_permissions = {"POST": ANY_MEMBER}

    def post(self, request, restaurant_id):
        Branch.objects.create(restaurant_id=restaurant_id, name="half done")
        if request.data.get("crash"):
            raise RuntimeError
        self.permission_denied(request)


class ExportLikeView(TenantAPIView):
    required_permissions = {"GET": ANY_MEMBER}
    owner_access_while_suspended = True

    def get(self, request, restaurant_id):
        return Response({"branches": Branch.objects.count()})


class ForgottenPermissionView(TenantAPIView):
    def get(self, request, restaurant_id):
        return Response("should never be reached")


urlpatterns = [
    *real_urlpatterns,
    path("t/<uuid:restaurant_id>/unfiltered/", UnfilteredView.as_view()),
    path("t/<uuid:restaurant_id>/write-then-fail/", WriteThenFailView.as_view()),
    path("t/<uuid:restaurant_id>/forgotten/", ForgottenPermissionView.as_view()),
    path("t/<uuid:restaurant_id>/export/", ExportLikeView.as_view()),
]
