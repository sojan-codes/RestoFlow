"""Tries every endpoint of a restaurant as the wrong person.

The list comes from the URL configuration, so a new endpoint is covered without anyone having
to remember it.
"""

import re
import uuid

import pytest
from django.urls import get_resolver
from rest_framework.parsers import MultiPartParser

from apps.access.api import ANY_MEMBER, MEMBER_OR_SUPPORT, BranchAPIView, TenantAPIView
from apps.access.permissions import ALLOWED_IN, Permission

from .conftest import Browser, sign_in
from .test_api_defaults import routes
from .test_restaurant_access import code, make_member, make_role

OPEN_TO_ALL = (ANY_MEMBER, MEMBER_OR_SUPPORT)


def endpoints(tenant, branch=None):
    """(method, path, view, needed permission) for every tenant endpoint."""
    for route, callback in routes(get_resolver().url_patterns):
        view = getattr(callback, "cls", None)
        if not (view and issubclass(view, TenantAPIView)):
            continue
        path = route.removeprefix("api/v1")
        path = path.replace("<uuid:restaurant_id>", str(tenant.id))
        path = path.replace("<uuid:branch_id>", str((branch or tenant.main).id))
        path = re.sub(r"<uuid:\w+>", lambda _: str(uuid.uuid7()), path)
        path = re.sub(r"<\w+:\w+>", "x", path)
        for method, needed in view.required_permissions.items():
            yield method, path, view, needed


def call(browser, method, path, token, view):
    if method == "GET":
        return browser.get(path)
    if MultiPartParser in view.parser_classes:
        return browser.client.post(f"/api/v1{path}", {}, headers={"X-CSRFToken": token})
    return browser.post(path, {}, token=token, method=method.lower())


def test_visitors_and_outsiders_never_get_in(a, b):
    visitor, outsider = Browser(), sign_in(b.owner)
    visitor_token, outsider_token = visitor.csrf(), outsider.csrf()
    checked = 0
    for method, path, view, _ in endpoints(a):
        assert call(visitor, method, path, visitor_token, view).status_code == 401, (method, path)
        assert call(outsider, method, path, outsider_token, view).status_code == 404, (method, path)
        checked += 1
    assert checked > 50  # So an empty list cannot pass unnoticed.


def test_a_member_without_permissions_is_refused(a):
    role = make_role(a, "Nothing", [])
    browser = sign_in(make_member(a, "nobody", (role, None)).user)
    token = browser.csrf()
    for method, path, view, needed in endpoints(a):
        if needed not in OPEN_TO_ALL:
            response = call(browser, method, path, token, view)
            assert response.status_code == 403, (method, path)
            assert code(response) == "permission_denied", (method, path)


def test_every_permission_stops_at_the_branch(a):
    role = make_role(a, "Everything", ALLOWED_IN["manager"], tier="manager")
    browser = sign_in(make_member(a, "here", (role, a.second)).user)
    token = browser.csrf()
    for method, path, view, _ in endpoints(a, branch=a.main):
        if issubclass(view, BranchAPIView):
            assert call(browser, method, path, token, view).status_code == 403, (method, path)


@pytest.mark.parametrize("permission", sorted(ALLOWED_IN["manager"]))
def test_the_named_permission_is_the_one_that_opens_it(a, permission):
    """With that permission alone, the answer may be anything but "you may not"."""
    role = make_role(a, "Only one", [permission], tier="manager")
    browser = sign_in(make_member(a, "holder", (role, None)).user)
    token = browser.csrf()
    for method, path, view, needed in endpoints(a):
        response = call(browser, method, path, token, view)
        if needed == Permission(permission):
            refused = response.status_code == 403 and code(response) == "permission_denied"
            assert not refused, (method, path)
            assert response.status_code < 500, (method, path)
        elif needed not in OPEN_TO_ALL:
            assert response.status_code == 403, (method, path)
