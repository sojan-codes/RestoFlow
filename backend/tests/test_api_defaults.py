"""Guards the deny-by-default rule as endpoints are added."""

from django.conf import settings
from django.urls import URLPattern, get_resolver
from rest_framework.permissions import AllowAny

from apps.access.api import BranchAPIView, TenantAPIView
from apps.core.authentication import CsrfSessionAuthentication

# Adding an entry here is a security decision: the endpoint is open to anyone.
PUBLIC_ROUTES = {
    "api/v1/health/",
    "api/v1/auth/csrf/",
    "api/v1/auth/login/",
    "api/v1/auth/register/",
    "api/v1/auth/register/confirm/",
    "api/v1/auth/password-reset/",
    "api/v1/auth/password-reset/confirm/",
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
        if "restaurant_id" in path:
            assert view and issubclass(view, TenantAPIView), path
        if "branch_id" in path:
            assert view and issubclass(view, BranchAPIView), path


def test_every_route_that_changes_data_checks_csrf():
    for path, callback in routes(get_resolver().url_patterns):
        view = callback.cls
        methods = {m for m in view.http_method_names if hasattr(view, m)}
        if methods - READ_ONLY:
            assert view.authentication_classes == [CsrfSessionAuthentication], path
