"""The tenant context must never outlive its block, whatever ends it."""

import threading

import pytest
from django.db import DatabaseError, connection, transaction

from apps.tenancy.context import TenantContextError, current_restaurant_id, tenant_context
from apps.tenancy.models import Branch

from .conftest import database_setting


def assert_no_tenant():
    assert database_setting() == ""
    assert Branch._base_manager.count() == 0  # Not filtered by Django, only by PostgreSQL.
    with pytest.raises(TenantContextError):
        current_restaurant_id()


@pytest.mark.django_db(transaction=True)
class TestRealTransactions:
    """Real commits and rollbacks, as in production."""

    def test_cleared_after_commit_on_the_same_connection(self, a, b):
        pid = connection.connection.info.backend_pid
        for tenant in (a, b, a):
            with tenant_context(tenant.id):
                assert database_setting() == str(tenant.id)
                assert {x.restaurant_id for x in Branch._base_manager.all()} == {tenant.id}
            assert_no_tenant()
        assert connection.connection.info.backend_pid == pid

    def test_cleared_and_rolled_back_after_an_error(self, a):
        with pytest.raises(RuntimeError), tenant_context(a.id):
            Branch.objects.create(restaurant=a.restaurant, name="never saved")
            raise RuntimeError
        assert_no_tenant()
        with tenant_context(a.id):
            assert not Branch.objects.filter(name="never saved").exists()

    def test_cleared_after_a_database_error(self, a):
        with pytest.raises(DatabaseError), tenant_context(a.id), connection.cursor() as cursor:
            cursor.execute("SELECT 1/0")
        assert_no_tenant()

    def test_not_active_in_on_commit_hooks(self, a):
        seen = []
        with tenant_context(a.id):
            transaction.on_commit(lambda: seen.append(database_setting()))
        assert seen == [""]

    def test_gone_after_reconnecting(self, a):
        with tenant_context(a.id):
            pass
        connection.close()
        assert_no_tenant()

    def test_threads_working_at_once_stay_apart(self, a, b):
        barrier = threading.Barrier(2, timeout=10)
        seen = {}

        def work(tenant):
            try:
                for _ in range(20):
                    with tenant_context(tenant.id):
                        barrier.wait()  # Both contexts are now open at the same time.
                        ids = {x.restaurant_id for x in Branch._base_manager.all()}
                        seen.setdefault(tenant.id, set()).update(ids)
                        barrier.wait()
            finally:
                connection.close()

        threads = [threading.Thread(target=work, args=(t,)) for t in (a, b)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert seen == {a.id: {a.id}, b.id: {b.id}}


# The tests below run inside the test's own transaction, so each context is a savepoint.


def test_cleared_inside_a_longer_transaction(a, b):
    with transaction.atomic():
        with tenant_context(a.id):
            assert Branch._base_manager.count() == 2
        assert_no_tenant()
        with tenant_context(b.id):
            assert {x.restaurant_id for x in Branch._base_manager.all()} == {b.id}


def test_cleared_inside_a_longer_transaction_after_errors(a):
    with transaction.atomic():
        with pytest.raises(RuntimeError), tenant_context(a.id):
            raise RuntimeError
        assert_no_tenant()
        with tenant_context(a.id):
            transaction.set_rollback(True)  # What an API error does.
        assert_no_tenant()


def test_switching_restaurant_is_refused(a, b):
    with tenant_context(a.id):
        with pytest.raises(TenantContextError), tenant_context(b.id):
            pass
        assert database_setting() == str(a.id)


def test_same_restaurant_can_nest(a):
    with tenant_context(a.id):
        with tenant_context(a.id):
            pass
        assert Branch.objects.count() == 2
        with pytest.raises(RuntimeError), tenant_context(a.id):
            Branch.objects.create(restaurant=a.restaurant, name="undone")
            raise RuntimeError
        assert database_setting() == str(a.id)
        assert Branch.objects.count() == 2


def test_tenant_manager_raises_without_a_restaurant(db):
    with pytest.raises(TenantContextError):
        Branch.objects.all()


@pytest.mark.parametrize("value", [None, "", "not-a-uuid"])
def test_invalid_restaurant_is_refused(db, value):
    with pytest.raises(ValueError), tenant_context(value):
        pass
