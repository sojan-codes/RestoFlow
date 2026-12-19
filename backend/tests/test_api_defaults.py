"""Guards the deny-by-default rule as endpoints are added."""

from django.conf import settings
from django.urls import URLPattern, get_resolver
from rest_framework.permissions import AllowAny

from apps.access.api import ANY_MEMBER, MEMBER_OR_SUPPORT, BranchAPIView, TenantAPIView
from apps.access.permissions import Permission
from apps.core.authentication import CsrfSessionAuthentication
from apps.platform_admin.access import PlatformAPIView
from apps.platform_admin.permissions import PlatformPermission
from apps.tenancy.public import PublicRestaurantView

# Adding an entry here is a security decision: the endpoint is open to anyone.
PUBLIC_ROUTES = {
    "api/v1/health/",
    "api/v1/site-info/",
    "api/v1/auth/csrf/",
    "api/v1/auth/login/",
    "api/v1/auth/register/",
    "api/v1/auth/register/confirm/",
    "api/v1/auth/password-reset/",
    "api/v1/auth/password-reset/confirm/",
    "api/v1/applications/",
    "api/v1/applications/status/",
    "api/v1/public/",
    "api/v1/public/<slug:slug>/",
    "api/v1/public/<slug:slug>/menu/",
    "api/v1/public/<slug:slug>/tables/<str:token>/",
    "api/v1/discover/",
    "api/v1/discover/home/",
    "api/v1/public/<slug:slug>/sessions/",
    # Asks for an account by itself.
    "api/v1/public/<slug:slug>/pickup/",
    # These need the secret of someone on a visit.
    "api/v1/public/<slug:slug>/session/",
    "api/v1/public/<slug:slug>/cart/",
    "api/v1/public/<slug:slug>/cart/<uuid:cart_item_id>/",
    "api/v1/public/<slug:slug>/cart/<uuid:cart_item_id>/remove/",
    "api/v1/public/<slug:slug>/orders/",
    "api/v1/public/<slug:slug>/order-items/<uuid:item_id>/",
    "api/v1/public/<slug:slug>/order-items/<uuid:item_id>/cancel/",
    "api/v1/public/<slug:slug>/waiter-calls/",
    "api/v1/public/<slug:slug>/bills/",
    "api/v1/public/<slug:slug>/bills/<uuid:bill_id>/coupon/",
    "api/v1/public/<slug:slug>/bills/<uuid:bill_id>/payments/",
    # Says only whether a payment went through.
    "api/v1/public/<slug:slug>/payments/<uuid:payment_id>/",
    # For whoever has the link.
    "api/v1/public/<slug:slug>/receipts/<str:token>/",
    "api/v1/public/<slug:slug>/reviews/",
    "api/v1/public/<slug:slug>/chat/",
    "api/v1/public/<slug:slug>/chat/person/",
    "api/v1/public/<slug:slug>/bills/<uuid:bill_id>/points/",
    # These ask for an account by themselves.
    "api/v1/public/<slug:slug>/reservations/",
    "api/v1/public/<slug:slug>/reservations/<uuid:reservation_id>/cancel/",
    "api/v1/public/<slug:slug>/visits/<uuid:session_id>/review/",
    "api/v1/public/<slug:slug>/visits/<uuid:session_id>/complaint/",
    # Answers only where pretend payments are allowed.
    "api/v1/simulated-payments/<str:reference>/",
}
READ_ONLY = {"get", "head", "options"}


def routes(patterns, prefix=""):
    for pattern in patterns:
        path = prefix + str(pattern.pattern)
        if isinstance(pattern, URLPattern):
            yield path, pattern.callback
        else:
            yield from routes(pattern.url_patterns, path)


def test_default_permission_requires_login():
    assert settings.REST_FRAMEWORK["DEFAULT_PERMISSION_CLASSES"] == [
        "rest_framework.permissions.IsAuthenticated"
    ]


def test_only_listed_routes_are_public():
    public = set()
    for path, callback in routes(get_resolver().url_patterns):
        view = getattr(callback, "cls", None)
        # A view that is not a DRF view skips the default permission entirely.
        if view is None or not view.permission_classes or AllowAny in view.permission_classes:
            public.add(path)
    assert public == PUBLIC_ROUTES


def test_routes_naming_a_restaurant_use_the_tenant_base_views():
    for path, callback in routes(get_resolver().url_patterns):
        view = getattr(callback, "cls", None)
        if path.startswith("api/v1/platform/"):
            continue  # Checked below. These give account details only, never tenant data.
        if "restaurant_id" in path:
            assert view and issubclass(view, TenantAPIView), path
        if "branch_id" in path:
            assert view and issubclass(view, BranchAPIView), path


def test_public_routes_of_a_restaurant_use_the_public_base_view():
    """It opens the tenant context and hides suspended restaurants."""
    for path, callback in routes(get_resolver().url_patterns):
        if "<slug:slug>" in path:
            assert path.startswith("api/v1/public/<slug:slug>/"), path
            assert issubclass(callback.cls, PublicRestaurantView), path


def test_every_route_that_changes_data_checks_csrf():
    for path, callback in routes(get_resolver().url_patterns):
        view = callback.cls
        methods = {m for m in view.http_method_names if hasattr(view, m)}
        if methods - READ_ONLY:
            assert view.authentication_classes == [CsrfSessionAuthentication], path


def test_platform_routes_name_the_permission_they_need():
    found = [(p, c.cls) for p, c in routes(get_resolver().url_patterns) if "/platform/" in p]
    assert found
    for path, view in found:
        assert issubclass(view, PlatformAPIView), path
        assert isinstance(view.required_permission, PlatformPermission), path


def test_tenant_routes_name_a_permission_for_every_method():
    found = [
        (path, callback.cls)
        for path, callback in routes(get_resolver().url_patterns)
        if issubclass(callback.cls, TenantAPIView)
    ]
    assert found
    for path, view in found:
        methods = {m.upper() for m in view.http_method_names if hasattr(view, m)}
        assert set(view.required_permissions) == methods - {"OPTIONS", "HEAD"}, path
        for needed in view.required_permissions.values():
            open_to_all = needed in (ANY_MEMBER, MEMBER_OR_SUPPORT)
            assert open_to_all or isinstance(needed, Permission), path
