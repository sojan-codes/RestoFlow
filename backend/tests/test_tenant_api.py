"""Attacks through the HTTP API."""

import asyncio
import threading
import uuid

import pytest
from asgiref.sync import sync_to_async
from django.db import connection, connections
from django.test import AsyncClient, Client

from apps.access.models import Membership
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch, Restaurant

from .conftest import database_setting


def url(tenant_id, *parts):
    return "/".join(["/api/v1/restaurants", str(tenant_id), *map(str, parts), ""])


def get(user, path):
    client = Client()
    if user:
        client.force_login(user)
    return client.get(path)


def branch_names(user, tenant):
    return [x["name"] for x in get(user, url(tenant.id, "branches")).json()["results"]]


def paths(tenant):
    return [
        url(tenant.id),
        url(tenant.id, "branches"),
        url(tenant.id, "branches", tenant.main.id),
    ]


def test_owner_reaches_own_restaurant(a, b):
    assert [get(a.owner, p).status_code for p in paths(a)] == [200, 200, 200]
    assert branch_names(a.owner, a) == ["a main", "a second"]


@pytest.mark.parametrize("role", ["owner", "waiter", "floater", "unassigned"])
def test_other_restaurant_looks_like_it_does_not_exist(a, b, role):
    user = getattr(a, role)
    missing = get(user, url(uuid.uuid7()))
    assert missing.status_code == 404
    for path in paths(b):
        response = get(user, path)
        assert response.status_code == 404
        assert response.content == missing.content


def test_other_restaurants_branch_is_not_found_under_own_restaurant(a, b):
    foreign = get(a.owner, url(a.id, "branches", b.main.id))
    missing = get(a.owner, url(a.id, "branches", uuid.uuid7()))
    assert foreign.status_code == missing.status_code == 404
    assert foreign.content == missing.content


def test_owning_one_restaurant_gives_nothing_in_another(a, b):
    with tenant_context(b.id):
        Membership.objects.create(restaurant=b.restaurant, user=a.owner)
    assert branch_names(a.owner, a) == ["a main", "a second"]
    assert branch_names(a.owner, b) == []
    assert get(a.owner, url(b.id, "branches", b.main.id)).status_code == 403


def test_waiter_is_limited_to_assigned_branch(a):
    assert branch_names(a.waiter, a) == ["a main"]
    assert get(a.waiter, url(a.id, "branches", a.main.id)).status_code == 200
    assert get(a.waiter, url(a.id, "branches", a.second.id)).status_code == 403


def test_employee_for_all_branches(a):
    assert branch_names(a.floater, a) == ["a main", "a second"]
    assert get(a.floater, url(a.id, "branches", a.second.id)).status_code == 200


def test_employee_without_a_branch_reaches_none(a):
    assert branch_names(a.unassigned, a) == []
    assert get(a.unassigned, url(a.id, "branches", a.main.id)).status_code == 403


def test_anonymous_and_deactivated_people_are_refused(a):
    assert {get(None, p).status_code for p in paths(a)} == {401}
    a.owner.is_active = False
    a.owner.save()
    assert {get(a.owner, p).status_code for p in paths(a)} == {401}


def test_suspending_a_member_applies_to_the_next_request(a):
    client = Client()
    client.force_login(a.waiter)
    assert client.get(url(a.id)).status_code == 200
    with tenant_context(a.id):
        Membership.objects.filter(user=a.waiter).update(status="suspended")
    assert client.get(url(a.id)).status_code == 404


class TestSuspendedRestaurant:
    @pytest.fixture(autouse=True)
    def suspend(self, a):
        with tenant_context(a.id):
            Restaurant.objects.filter(id=a.id).update(status="suspended")

    @pytest.mark.parametrize("role", ["owner", "waiter", "floater"])
    def test_everyone_is_blocked_and_records_stay(self, a, role):
        for path in paths(a):
            response = get(getattr(a, role), path)
            assert response.status_code == 403
            assert response.json()["error"]["code"] == "restaurant_suspended"
        with tenant_context(a.id):
            assert Branch.objects.count() == 2

    def test_outsiders_do_not_learn_of_it(self, a, b):
        assert get(b.owner, url(a.id)).status_code == 404

    @pytest.mark.urls("tests.careless_urls")
    def test_only_the_owner_passes_where_an_endpoint_allows_it(self, a, b):
        path = f"/t/{a.id}/export/"
        assert get(a.owner, path).json() == {"branches": 2}
        assert get(a.waiter, path).status_code == 403
        assert get(a.floater, path).status_code == 403
        assert get(b.owner, path).status_code == 404


@pytest.mark.urls("tests.careless_urls")
class TestCarelessEndpoints:
    def test_forgotten_filter_still_shows_only_own_rows(self, a, b):
        assert get(a.owner, f"/t/{a.id}/unfiltered/").json() == ["a main", "a second"]

    def test_id_from_the_body_cannot_change_another_restaurant(self, a, b):
        client = Client()
        client.force_login(a.owner)
        response = client.post(
            f"/t/{a.id}/unfiltered/", {"id": str(b.main.id)}, content_type="application/json"
        )
        assert response.json() == {"changed": 0}
        with tenant_context(b.id):
            assert Branch.objects.filter(name="b main").exists()

    def test_endpoint_without_a_permission_refuses_even_the_owner(self, a):
        assert get(a.owner, f"/t/{a.id}/forgotten/").status_code == 403

    @pytest.mark.parametrize("crash", [False, True])
    def test_failed_request_leaves_nothing_behind(self, a, crash):
        client = Client(raise_request_exception=False)
        client.force_login(a.owner)
        response = client.post(
            f"/t/{a.id}/write-then-fail/", {"crash": crash}, content_type="application/json"
        )
        assert response.status_code == (500 if crash else 403)
        assert database_setting() == ""
        with tenant_context(a.id):
            assert Branch.objects.count() == 2


@pytest.mark.django_db(transaction=True)
class TestRequestsSharingConnections:
    def test_alternating_requests_on_one_connection(self, a, b):
        pid = connection.connection.info.backend_pid
        for tenant, other in [(a, b), (b, a)] * 3:
            assert branch_names(tenant.owner, tenant) == [tenant.main.name, tenant.second.name]
            assert database_setting() == ""
            assert get(tenant.owner, url(other.id)).status_code == 404
            assert database_setting() == ""
        assert connection.connection.info.backend_pid == pid

    def test_parallel_requests(self, a, b):
        done, wrong = [], []

        def work(tenant):
            try:
                for _ in range(15):
                    names = branch_names(tenant.owner, tenant)
                    if names != [tenant.main.name, tenant.second.name]:
                        wrong.append(names)
                done.append(tenant.id)
            finally:
                connection.close()

        threads = [threading.Thread(target=work, args=(t,)) for t in (a, b) * 3]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert wrong == []
        assert len(done) == len(threads)

    async def test_interleaved_requests_through_asgi(self, a, b):
        """The production server type: many requests take turns on shared threads."""
        clients = []
        for tenant in (a, b):
            client = AsyncClient()
            await client.aforce_login(tenant.owner)
            clients.append((tenant, client))

        async def fetch(tenant, client):
            response = await client.get(url(tenant.id, "branches"))
            names = [x["name"] for x in response.json()["results"]]
            assert names == [tenant.main.name, tenant.second.name]

        try:
            await asyncio.gather(*(fetch(*pair) for pair in clients * 15))
            assert await sync_to_async(database_setting)() == ""
        finally:
            await sync_to_async(connections.close_all)()
